"""Deploy settings read from the environment: the secret key, allowed hosts and HTTPS hardening."""

from __future__ import annotations

import runpy
import stat

import pytest
from django.core.checks import Tags, run_checks
from django.test import override_settings
from rest_framework.test import APIClient

from pfa_server import settings as server_settings
from pfa_server.settings import _origin, _secret_key


def test_an_explicit_secret_key_wins(monkeypatch, tmp_path):
    monkeypatch.setenv("DJANGO_SECRET_KEY", "from-the-environment")
    monkeypatch.setenv("DJANGO_SECRET_KEY_FILE", str(tmp_path / "secret_key"))
    assert _secret_key(debug=False) == "from-the-environment"
    assert not (tmp_path / "secret_key").exists()


def test_a_key_file_is_made_once_and_kept_private(monkeypatch, tmp_path):
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    path = tmp_path / "data" / "secret_key"
    monkeypatch.setenv("DJANGO_SECRET_KEY_FILE", str(path))
    first = _secret_key(debug=False)
    assert len(first) >= 50 and path.read_text() == first
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert _secret_key(debug=False) == first  # every later start (and every container) reads the same key
    assert [p.name for p in path.parent.iterdir()] == ["secret_key"]  # no temp files left behind


def test_production_refuses_to_start_without_a_key(monkeypatch):
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)
    monkeypatch.delenv("DJANGO_SECRET_KEY_FILE", raising=False)
    with pytest.raises(RuntimeError, match="DJANGO_SECRET_KEY"):
        _secret_key(debug=False)
    assert _secret_key(debug=True) == "dev-insecure-key-change-me"


@pytest.mark.parametrize("url,origin", [
    ("https://films.acme.com", "https://films.acme.com"),
    ("http://localhost:8010/", "http://localhost:8010"),
    ("films.acme.com", ""),
])
def test_origins_come_from_the_public_address(url, origin):
    assert _origin(url) == origin


@override_settings(SECURE_SSL_REDIRECT=True, ALLOWED_HOSTS=["films.acme.com"])
def test_https_redirects_spare_the_health_check(db):
    c = APIClient(HTTP_HOST="films.acme.com")
    resp = c.get("/films")
    assert resp.status_code == 301 and resp["Location"] == "https://films.acme.com/films"
    assert c.get("/api/v1/health").status_code == 200


@pytest.mark.parametrize("bind,public,web,proxy,mode,debug,expected", [
    (None, "localhost", "127.0.0.1", "", "", True, True),
    (None, "localhost", "localhost", "", "true", False, False),
    ("127.0.0.1", "localhost", "localhost", "false", "true", False, True),
    ("[::1]", "[::1]", "localhost", "", "on", False, True),
    ("127.0.0.1", "localhost", "localhost", "", "false", True, False),
    ("0.0.0.0", "localhost", "localhost", "", "true", False, False),
    ("192.168.1.10", "localhost", "localhost", "", "", True, False),
    ("::", "[::1]", "localhost", "", "true", False, False),
    ("127.0.0.1", "films.example.com", "localhost", "", "true", False, False),
    ("127.0.0.1", "localhost", "studio.example.com", "", "true", False, False),
    ("127.0.0.1", "localhost", "localhost", "true", "true", False, False),
])
def test_local_owner_requires_a_single_machine(monkeypatch, bind, public, web, proxy, mode, debug, expected):
    monkeypatch.setenv("DJANGO_DEBUG", str(debug))
    monkeypatch.setenv("PFA_PUBLIC_URL", f"http://{public}:8010")
    monkeypatch.setenv("PFA_WEB_URL", f"http://{web}:5273")
    monkeypatch.setenv("PFA_LOCAL_MODE", mode)
    monkeypatch.setenv("DJANGO_BEHIND_PROXY", proxy)
    if bind is None:
        monkeypatch.delenv("PFA_BIND", raising=False)
    else:
        monkeypatch.setenv("PFA_BIND", bind)
    loaded = runpy.run_path(server_settings.__file__)
    assert loaded["PFA_LOCAL_MODE"] is expected


def test_only_deployment_checks_reject_local_mode(settings):
    def errors(deploy):
        return {c.id for c in run_checks(tags=[Tags.security], include_deployment_checks=deploy)}

    settings.PFA_LOCAL_MODE = True
    assert "accounts.E001" not in errors(False)
    assert "accounts.E001" in errors(True)
    settings.PFA_LOCAL_MODE = False
    assert "accounts.E001" not in errors(True)


@pytest.mark.parametrize("subdomains,preload,suffix", [
    (False, False, ""),
    (True, False, "; includeSubDomains"),
    (True, True, "; includeSubDomains; preload"),
])
def test_hsts_directives_only_on_https(db, settings, subdomains, preload, suffix):
    settings.SECURE_HSTS_SECONDS = 300
    settings.SECURE_HSTS_INCLUDE_SUBDOMAINS = subdomains
    settings.SECURE_HSTS_PRELOAD = preload
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    client = APIClient()
    assert "Strict-Transport-Security" not in client.get("/api/v1/health")
    secure = client.get("/api/v1/health", HTTP_X_FORWARDED_PROTO="https")
    assert secure["Strict-Transport-Security"] == f"max-age=300{suffix}"
