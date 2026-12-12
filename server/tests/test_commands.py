"""Management commands a self-hoster runs: bootstrap and build_agent_wheel."""

from __future__ import annotations

import re
from io import StringIO

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import ApiToken, Brand

from .conftest import as_json, bearer


def _run(*args) -> str:
    out = StringIO()
    call_command("bootstrap", *args, stdout=out)
    return out.getvalue()


def test_bootstrap_prints_a_token_and_a_web_sign_in_code(db):
    out = _run("--email", "Founder@Startup.test", "--brand", "Startup", "--superuser")
    token = re.search(r"API token \(shown once\): (pfa_\w+)", out).group(1)
    code = re.search(r"with code (\d{6})", out).group(1)
    assert "Created founder@startup.test" in out and "brand 'Startup'" in out
    assert f"install.sh | PFA_TOKEN={token} bash" in out
    me = as_json(bearer(token).get("/api/v1/me"))
    assert me["email"] == "founder@startup.test" and me["role"] == "owner"
    # The code signs in to the web app, once.
    web = APIClient()
    assert web.post("/api/v1/auth/verify", {"email": "founder@startup.test", "code": code}, format="json").status_code == 200
    assert web.get("/admin/").status_code == 200  # --superuser
    assert web.post("/api/v1/auth/verify", {"email": "founder@startup.test", "code": code}, format="json").status_code == 400


def test_bootstrap_again_reuses_the_account_and_reads_the_website(db, monkeypatch):
    queued = []
    monkeypatch.setattr("integrations.queue.enqueue", lambda task, *args: queued.append((task.name, args)))
    _run("--email", "founder@startup.test")
    out = _run("--email", "founder@startup.test", "--website", "https://startup.test")
    assert out.startswith("Found founder@startup.test")
    brand = Brand.objects.get()
    assert brand.website == "https://startup.test"
    assert queued == [("integrations.tasks.read_brand", (brand.id,))]  # logo, colours and fonts read in the background
    assert ApiToken.objects.count() == 2


def test_bootstrap_quiet_prints_only_the_token(db):
    out = _run("--email", "ci@startup.test", "--quiet").strip()
    assert re.fullmatch(r"pfa_\w{40}", out)


@pytest.mark.e2e
def test_build_agent_wheel_serves_this_servers_agent(db, settings, tmp_path):
    settings.PFA_DIST_DIR = tmp_path
    out = StringIO()
    call_command("build_agent_wheel", stdout=out)
    wheel = next(tmp_path.glob("product_film_ai-*.whl"))
    assert f"product-film-ai[agent] @ http://testserver/dist/{wheel.name}" in out.getvalue()
    resp = APIClient().get(f"/dist/{wheel.name}")
    assert resp.status_code == 200 and b"".join(resp.streaming_content)[:2] == b"PK"
