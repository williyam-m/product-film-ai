"""Input PostgreSQL cannot store is a 400 on every endpoint, never a 500 (or a film that no longer loads).

PostgreSQL refuses a NUL character in text and JSON, a lone UTF-16 surrogate (``"\\ud800"``) cannot
be encoded as UTF-8, and JSON has no ``Infinity``. SQLite stores all three, so these slipped past
the suite and crashed production. Each check here asserts the 400 itself, so it fails without the
fix on either database (CI runs the suite on both).
"""

from __future__ import annotations

import json

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from films.models import Comment, Film, ViewEvent

from .conftest import as_json, film_with_take, manifest, poster_jpeg, take_files, upload
from .test_api_inputs import ENDPOINTS, SIGNED_OUT, _fill, ids  # noqa: F401

# Raw JSON bodies (a dict cannot carry a lone surrogate or 1e999 through the test client's encoder).
RAW = ['{"%s": "a\\u0000b"}', '{"%s": "a\\ud800b"}', '{"%s": ["x", "\\udfff"]}', '{"%s": {"k\\u0000": 1}}', '{"%s": 1e999}',
       '{"%s": -1e999}', '{"%s": NaN}', '{"%s": Infinity}']


def _sweep(client: APIClient, endpoints, ids: dict) -> list[str]:  # noqa: F811
    from django.core.cache import cache

    wrong = []
    for method, path, _, fields in endpoints:
        path = _fill(path, ids)
        for field in fields:
            for raw in RAW:
                cache.clear()  # throttles
                resp = getattr(client, method)(path, raw % field, content_type="application/json")
                if resp.status_code != 400 or as_json(resp).get("code") != "parse_error":
                    wrong.append(f"{method.upper()} {path} {raw % field}: {resp.status_code}")
    return wrong


def test_unstorable_json_is_a_400_on_every_endpoint(owner, ids):  # noqa: F811
    client = owner.client()
    client.raise_request_exception = False
    assert _sweep(client, ENDPOINTS, ids) == []


def test_unstorable_json_is_a_400_signed_out(db):
    client = APIClient()
    client.raise_request_exception = False
    assert _sweep(client, SIGNED_OUT, {}) == []


def test_the_message_says_what_to_fix(owner, ids):  # noqa: F811
    resp = owner.client().post(f"/api/v1/films/{ids['film']}/comments", '{"body": "a\\u0000b"}', content_type="application/json")
    assert "NUL character" in as_json(resp)["detail"]
    resp = owner.client().post(f"/api/v1/films/{ids['film']}/comments", '{"body": "a\\ud800"}', content_type="application/json")
    assert "surrogate" in as_json(resp)["detail"]
    resp = owner.client().post(f"/api/v1/films/{ids['film']}/comments", '{"body": "hi", "t": 1e999}', content_type="application/json")
    assert "out of range" in as_json(resp)["detail"]


@pytest.mark.parametrize("body", ["[" * 5000 + "]" * 5000, '{"a":' * 5000 + "1" + "}" * 5000])
def test_deeply_nested_json_is_a_400(owner, ids, body):  # noqa: F811
    """It used to reach Python's recursion limit inside the parser: a 500."""
    client = owner.client()
    client.raise_request_exception = False
    resp = client.patch(f"/api/v1/brands/{ids['brand']}", body, content_type="application/json")
    assert resp.status_code == 400 and as_json(resp)["code"] == "parse_error"


def test_nul_in_a_form_or_multipart_field_is_a_400(owner, ids):  # noqa: F811
    film = ids["film"]
    resp = owner.client().post(f"/api/v1/films/{film}/comments", {"body": "a\x00b"})  # form-encoded
    assert resp.status_code == 400 and as_json(resp)["code"] == "parse_error"
    resp = owner.client().post(f"/api/v1/films/{film}/booth", {"beat_id": "b\x00"}, format="multipart")
    assert resp.status_code == 400 and as_json(resp)["code"] == "parse_error"
    resp = owner.client().post("/api/v1/takes", {**take_files(), "brand": "1\x00"}, format="multipart")
    assert resp.status_code == 400
    assert not Comment.objects.filter(body__contains="b").exclude(body="hi").exists()


@pytest.mark.parametrize("t", ["inf", "-inf", "nan", "1" + "0" * 400])
def test_a_comment_time_must_be_a_finite_number(owner, ids, t):  # noqa: F811
    """A form field "inf" was stored, and then the film's comment list could not be written as JSON."""
    film = ids["film"]
    resp = owner.client().post(f"/api/v1/films/{film}/comments", {"body": "here", "t": t})
    assert resp.status_code == 400 and "t" in as_json(resp)
    assert owner.client().get(f"/api/v1/films/{film}/comments").status_code == 200


@pytest.mark.parametrize("path", ["/api/v1/films/x%00y", "/api/v1/films?search=a%00b", "/api/v1/runner-jobs?status=a%00",
                                  "/api/v1/agent/sign-up/a%00b"])
def test_nul_in_an_api_address_is_a_json_400(owner, path):
    for client in (owner.client(), APIClient()):
        resp = client.get(path)
        assert resp.status_code == 400 and resp["Content-Type"] == "application/json", path
        assert as_json(resp)["code"] == "invalid"


@pytest.mark.parametrize("path", ["/f/a%00b", "/embed/a%00b", "/f/a%00b/poster.jpg"])
def test_nul_in_a_page_address_is_a_400(db, path):
    resp = APIClient().get(path)
    assert resp.status_code == 400 and b"NUL" in resp.content


def test_an_odd_referrer_is_not_logged_and_not_a_crash(owner):
    film = film_with_take(owner)
    for ref in ("http://a\x00b/", "http://[", "http://" + "h" * 300 + ".test/"):
        assert APIClient().get(f"/f/{film.slug}", HTTP_REFERER=ref).status_code == 200
    hosts = list(ViewEvent.objects.filter(film=film).values_list("referrer_host", flat=True))
    assert hosts[:2] == ["", ""] and all(len(h) <= 200 for h in hosts)


def test_embed_placements_take_any_page_address(owner):
    resp = APIClient().get(f"/embed/placements?key={owner.brand.embed_key}&url=http://%5B")
    assert resp.status_code == 200 and as_json(resp) == {"placements": []}


@pytest.mark.parametrize("checked", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00", "1200-01-01T00:00:00Z"])
def test_still_accurate_refuses_a_time_no_change_has(owner, checked):
    """Year 1 at +01:00 is 1 BC in UTC, which PostgreSQL refuses; 9999 at -01:00 overflowed Python."""
    film = film_with_take(owner)
    resp = owner.client().post(f"/api/v1/films/{film.public_id}/still-accurate", {"reason": "ok", "checkedAt": checked},
                               format="json")
    assert resp.status_code == 400 and "checkedAt" in as_json(resp)


def test_an_email_longer_than_its_column_is_a_400(owner, db):
    long_email = "a" * 64 + "@" + ".".join(["b" * 61] * 4) + ".test"  # valid, 313 characters
    for path in ("/api/v1/auth/login", "/api/v1/agent/sign-up"):
        resp = APIClient().post(path, {"email": long_email}, format="json")
        assert resp.status_code == 400 and "email" in as_json(resp), path
    resp = owner.client().post("/api/v1/members", {"email": long_email}, format="json")
    assert resp.status_code == 400 and "email" in as_json(resp)


def test_a_long_docs_address_and_agent_name_are_a_400(owner, ids, monkeypatch):  # noqa: F811
    monkeypatch.setattr("integrations.queue.enqueue", lambda *a, **k: None)
    resp = owner.client().post("/api/v1/docs/sources", {"url": "https://docs.acme.test/" + "p" * 600}, format="json")
    assert resp.status_code == 400 and "url" in as_json(resp)
    resp = owner.client().post("/api/v1/runner-jobs", {"featureIds": [ids["feature"]], "agent": "a" * 50}, format="json")
    assert resp.status_code == 400 and "agent" in as_json(resp)


def test_a_huge_style_number_is_a_400(owner):
    resp = owner.client().patch(f"/api/v1/brands/{owner.brand.id}", '{"style": {"music_volume": 1%s}}' % ("0" * 400),
                                content_type="application/json")
    assert resp.status_code == 400 and "style" in as_json(resp)


# ---------------------------------------------------------------------------------------------- takes
def _raw_take(client: APIClient, text: str):
    files = {"manifest": SimpleUploadedFile("manifest.json", text.encode(), "application/json"),
             "footage": SimpleUploadedFile("footage.mp4", b"x", "video/mp4"),
             "poster": SimpleUploadedFile("poster.jpg", poster_jpeg(), "image/jpeg")}
    return client.post("/api/v1/takes", files, format="multipart")


@pytest.mark.parametrize("over", [{"title": "Send\x00"}, {"app_name": "A\x00"}, {"git": {"remote": "git@github.com:a/b.git\x00"}},
                                  {"feature_ids": ["feat_\x00"]}, {"watch_paths": ["src/\x00"]}, {"film_id": "film_\x00"},
                                  {"request_id": "req_\x00"}])
def test_a_take_with_a_nul_character_is_refused(owner, renders, over):
    resp = upload(owner.client(), manifest(**over))
    assert resp.status_code == 400 and "NUL character" in as_json(resp)["manifest"]
    assert not Film.objects.exists() and not renders


@pytest.mark.parametrize("value", ["NaN", "Infinity", "1e999"])
def test_a_take_with_an_infinite_time_is_refused(owner, renders, value):
    body = manifest().model_dump(mode="json")
    text = json.dumps(body).replace('"footage_end": 1.5', f'"footage_end": {value}', 1)
    assert value in text
    resp = _raw_take(owner.client(), text)
    assert resp.status_code == 400 and "manifest" in as_json(resp)
    assert not Film.objects.exists()


@pytest.mark.parametrize("beat_id", ["b" * 11, "../../x", "b 1", ""])
def test_a_beat_id_is_a_short_path_safe_name(owner, renders, beat_id):
    """The server stores 10 characters and names the beat's voice file after it."""
    body = manifest().model_dump(mode="json")
    body["beats"][0]["id"] = beat_id
    resp = _raw_take(owner.client(), json.dumps(body))
    assert resp.status_code == 400 and "beats.0.id" in as_json(resp)["manifest"]


# ---------------------------------------------------------------------------------------------- others' text
def test_the_github_webhook_drops_a_nul_rather_than_the_push(owner):
    from .test_runners import _hook

    film = film_with_take(owner, watch_paths=["src/invoices"])
    resp = _hook(owner.brand, "push", {"commits": [{"id": "e" * 40, "message": "Fix\x00 send", "modified": ["src/invoices/send.js"]}]})
    assert resp.status_code == 200 and as_json(resp)["stale"] == [film.public_id]
    film.refresh_from_db()
    assert film.stale_reasons[-1]["message"] == "Fix send"


def test_crawled_pages_and_brand_sites_lose_their_nul_characters():
    from integrations.docs_crawler import split_sections

    secs = split_sections("https://docs.acme.test/", "<title>Docs\x00</title><main><h2>Send\x00</h2><p>Click\x00 Send.</p></main>")
    assert [(s.page_title, s.heading, s.text) for s in secs] == [("Docs", "Send", "Click Send.")]


# ---------------------------------------------------------------------------------------------- the check itself
def test_unstorable_and_scrub():
    from pfa_server.parsers import loads, scrub, unstorable

    assert unstorable({"a": ["ok", 1.5, {"b": None}]}) is None
    assert "NUL" in unstorable({"a": ["x\x00"]})
    assert "NUL" in unstorable({"k\x00": 1})
    assert "surrogate" in unstorable(["\ud800"])
    assert "infinite" in unstorable({"t": float("inf")})
    assert "nested" in unstorable(json.loads("[" * 40 + "]" * 40))
    assert scrub({"m\x00": ["a\x00b", "\udfff", float("nan")]}) == {"m": ["ab", "?", None]}
    with pytest.raises(ValueError, match="out of range"):
        loads('{"t": 1e999}')
    with pytest.raises(ValueError, match="NaN is not valid JSON"):
        loads('{"t": NaN}')
