"""Shared fixtures: an account with a brand, tokens of each kind, API clients and takes to upload."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import ApiToken, Brand, Membership
from accounts.services import get_or_create_account, mint_capture_token
from pfa.manifest import Manifest


def fake(prefix: str, body: str) -> str:
    """A secret-shaped test string, built at runtime so secret scanners do not flag this repo."""
    return prefix + body


@pytest.fixture(autouse=True)
def _fresh_cache():
    """Throttles and upload counts live in the cache: every test starts from zero."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def renders(monkeypatch) -> list[int]:
    """The version ids whose render was queued. Nothing actually renders."""
    queued: list[int] = []
    monkeypatch.setattr("films.services.start_render", queued.append)
    return queued


@dataclass
class Account:
    user: object
    workspace: object
    brand: Brand

    def token(self, kind: str = ApiToken.PERSONAL, brand: Brand | None = None) -> str:
        if kind == ApiToken.CAPTURE:
            _, raw = mint_capture_token(self.user, self.workspace, brand or self.brand)
        else:
            _, raw = ApiToken.mint(self.user, self.workspace, kind=kind, brand=brand)
        return raw

    def client(self, kind: str = ApiToken.PERSONAL, brand: Brand | None = None) -> APIClient:
        return bearer(self.token(kind, brand))


def bearer(raw: str) -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return c


@pytest.fixture
def owner(db) -> Account:
    user, ws, _ = get_or_create_account("founder@acme.test", "Founder")
    brand = Brand.objects.get(workspace=ws)
    brand.name = "Acme"
    brand.save()
    return Account(user, ws, brand)


@pytest.fixture
def stranger(db) -> Account:
    """Someone with their own workspace, who must never see the owner's films."""
    user, ws, _ = get_or_create_account("someone@globex.test", "Someone")
    return Account(user, ws, Brand.objects.get(workspace=ws))


@pytest.fixture
def initech(owner) -> Brand:
    """A second brand in the owner's workspace, mapped to its own repo."""
    return Brand.objects.create(workspace=owner.workspace, name="Initech", repo_remotes=["https://github.com/initech/app"])


@pytest.fixture
def editor(owner) -> Account:
    user, _, _ = get_or_create_account("editor@acme.test", "Editor")
    Membership.objects.filter(user=user).delete()
    Membership.objects.create(user=user, workspace=owner.workspace, role=Membership.EDITOR)
    return Account(user, owner.workspace, owner.brand)


@pytest.fixture
def viewer(owner) -> Account:
    user, _, _ = get_or_create_account("viewer@acme.test", "Viewer")
    Membership.objects.filter(user=user).delete()
    Membership.objects.create(user=user, workspace=owner.workspace, role=Membership.VIEWER)
    return Account(user, owner.workspace, owner.brand)


def poster_jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (320, 200), (245, 245, 238)).save(out, "JPEG")
    return out.getvalue()


def manifest(**over) -> Manifest:
    data = {
        "kind": "web",
        "title": "Send your first invoice",
        "kicker": "Acme Invoices",
        "app_name": "Acme",
        "display_host": "app.acme.test",
        "viewport": {"width": 640, "height": 400},
        "beats": [
            {"id": "b1", "say": "Every invoice you send lives here.", "chapter": "Invoices",
             "footage_start": 0, "footage_end": 1.5, "screen_text": "Invoices INV-0001 Northwind"},
            {"id": "b2", "say": "Send it, and Northwind gets a payment link.", "payoff": True,
             "footage_start": 1.5, "footage_end": 3.0, "screen_text": "Sent to Northwind",
             "steps": [{"index": 0, "action": "click", "t_start": 0.1, "t_end": 0.6, "t_act": 0.4,
                        "box": {"x": 300, "y": 180, "w": 80, "h": 30}}]},
        ],
        "git": {"remote": "git@github.com:acme/app.git", "commit": "a" * 40},
    }
    data.update(over)
    return Manifest.model_validate(data)


def take_files(m: Manifest | None = None, footage: bytes = b"not-really-an-mp4", sign: bool = True) -> dict:
    """The three files of a take upload, with a valid confirmation code unless ``sign`` is off."""
    m = m or manifest()
    if sign:
        m.confirmation_code = m.compute_confirmation_code()
    return {
        "manifest": SimpleUploadedFile("manifest.json", m.model_dump_json().encode(), "application/json"),
        "footage": SimpleUploadedFile("footage.mp4", footage, "video/mp4"),
        "poster": SimpleUploadedFile("poster.jpg", poster_jpeg(), "image/jpeg"),
    }


def upload(client: APIClient, m: Manifest | None = None, **kw):
    return client.post("/api/v1/takes", take_files(m, **kw), format="multipart")


def as_json(resp) -> dict:
    return json.loads(resp.content or b"{}")


TIMELINE = {
    "duration": 13.1,
    "segments": [
        {"kind": "title", "out_start": 0.0, "out_end": 3.0},
        {"kind": "beat", "beat_id": "b1", "say": "Every invoice you send lives here.", "out_start": 3.0, "out_end": 6.5,
         "docs_section": None, "chapter": "Invoices"},
        {"kind": "beat", "beat_id": "b2", "say": "Send it, and Northwind gets a payment link.", "out_start": 6.5,
         "out_end": 9.5, "docs_section": None, "chapter": "Invoices"},
        {"kind": "end", "out_start": 9.5, "out_end": 13.1},
    ],
    "captions": [],
    "chapters": [{"start": 3.0, "end": 9.5, "title": "Invoices"}],
}


def film_with_take(acct: Account, *, ready: bool = True, timeline: dict | None = None, **manifest_over):
    """A film uploaded through the API; ``ready`` marks its render done and published (no ffmpeg needed)."""
    from films.models import Film, Version

    resp = upload(acct.client(), manifest(**manifest_over))
    assert resp.status_code == 201, resp.content
    film = Film.objects.get(public_id=as_json(resp)["film"])
    if ready:
        v = film.latest_version
        v.status, v.progress, v.stage, v.duration = Version.READY, 1.0, "Ready", 13.1
        v.timeline = timeline or TIMELINE
        v.save()
        film.published_version = v
        film.save()
    return film
