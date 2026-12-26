"""Local mode: the open-source, single-machine default. No token, no sign-in."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from accounts.models import ApiToken

from .conftest import as_json


@pytest.fixture
def local(settings):
    settings.PFA_LOCAL_MODE = True


def test_local_mode_needs_no_token_and_makes_a_local_account(db, local):
    me = as_json(APIClient().get("/api/v1/me"))
    assert me["localMode"] is True and me["role"] == "owner" and me["brands"]
    assert me["token"] is None and not ApiToken.objects.exists()


def test_team_sessions_never_include_the_host_name(owner):
    client = APIClient()
    client.force_login(owner.user)
    assert "deviceName" not in as_json(client.get("/api/v1/me"))


def test_local_mode_acts_as_the_existing_owner(owner, local, monkeypatch):
    monkeypatch.setattr("accounts.views.socket.gethostname", lambda: "Editing-Mac.local")
    me = as_json(APIClient().get("/api/v1/me"))
    assert me["deviceName"] == "Editing-Mac"
    assert "deviceName" not in as_json(owner.client().get("/api/v1/me"))
    assert me["email"] == "founder@acme.test" and me["brands"][0]["name"] == "Acme"


def test_local_mode_writes_and_prompts_carry_no_token(owner, local):
    c = APIClient()
    assert c.post("/api/v1/features", {"title": "Send an invoice", "brand": owner.brand.id}, format="json").status_code == 201
    out = as_json(c.post("/api/v1/record/prompt", {"brand": owner.brand.id}, format="json"))
    assert out["token"] is None and "PFA_TOKEN" not in out["prompt"]


def test_local_mode_refuses_writes_from_other_websites(owner, local):
    resp = APIClient().post("/api/v1/features", {"title": "x", "brand": owner.brand.id}, format="json",
                            HTTP_ORIGIN="https://evil.test")
    assert resp.status_code == 403


def test_without_local_mode_a_token_is_still_required(db):
    assert APIClient().get("/api/v1/me").status_code in (401, 403)



def test_local_mode_serves_studio_media_without_a_login(owner, renders, settings):
    from films.models import Film

    from .conftest import film_with_take

    film = film_with_take(owner)
    files = [p for p in (settings.MEDIA_ROOT / "films" / film.public_id).rglob("*") if p.is_file()]
    assert files
    rel = files[0].relative_to(settings.MEDIA_ROOT).as_posix()
    assert APIClient().get(f"/media/{rel}").status_code == 404  # local mode off: a login is needed
    settings.PFA_LOCAL_MODE = True
    assert APIClient().get(f"/media/{rel}").status_code == 200
    assert Film.objects.filter(pk=film.pk).exists()
