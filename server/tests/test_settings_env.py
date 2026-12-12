"""Deploy settings read from the environment: the secret key, allowed hosts and HTTPS hardening."""

from __future__ import annotations

import stat

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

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
