"""Odd input is a 400, never a 500.

Coding agents build these requests from their own reasoning, so a list where a string goes, a
number for a repo, or a JSON array for a body all happen. Each must get an error the agent can
read and act on, not an Internal Server Error.
"""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from films.models import DocsSection, DocsSource

from .conftest import as_json, film_with_take

# Values of the wrong type for a field: a list, an object, null, a boolean, a number too big for any id.
ODD = [["x"], {"a": 1}, None, True, "9" * 30]

# (method, path, a valid body, the fields to try odd values in). {placeholders} are filled from the fixture.
ENDPOINTS = [
    ("post", "/api/v1/tokens", {"name": "t"}, ["brand", "kind", "name", "client"]),
    ("post", "/api/v1/brands", {"name": "B"}, ["name", "website", "colors", "style", "repo_remotes", "auto_refresh"]),
    ("patch", "/api/v1/brands/{brand}", {}, ["name", "website", "colors", "fonts", "style", "repo_remotes", "pr_films"]),
    ("post", "/api/v1/members", {"email": "x@acme.test"}, ["email", "role"]),
    ("patch", "/api/v1/members/{member}", {"role": "editor"}, ["role"]),
    ("post", "/api/v1/features", {"title": "F"}, ["brand", "repoRemote", "title", "routes", "source"]),
    ("patch", "/api/v1/features/{feature}", {}, ["title", "description", "routes"]),
    ("patch", "/api/v1/films/{film}", {}, ["visibility", "title", "watch_paths", "features"]),
    ("post", "/api/v1/films/{film}/versions", {}, ["edits"]),
    ("post", "/api/v1/films/{film}/share", {}, ["publish", "visibility"]),
    ("post", "/api/v1/films/{film}/still-accurate", {"reason": "ok"}, ["reason", "checkedAt"]),
    ("post", "/api/v1/films/{film}/comments", {"body": "hi"}, ["body", "t", "x", "y", "send_to_agent"]),
    ("post", "/api/v1/films/{film}/comments/{comment}", {"body": "re"}, ["body", "resolve", "agent"]),
    ("patch", "/api/v1/films/{film}/comments/{comment}", {}, ["resolved", "sent_to_agent"]),
    ("delete", "/api/v1/films/{film}/booth", {"beat_id": "b1"}, ["beat_id"]),
    ("post", "/api/v1/docs/sources", {"url": "https://docs.acme.test/"}, ["brand", "url", "platform"]),
    ("patch", "/api/v1/docs/sections/{section}", {"shows_action": True}, ["shows_action"]),
    ("post", "/api/v1/record/prompt", {}, ["brand", "film", "featureIds", "docsSectionIds", "instructions", "mode"]),
    ("post", "/api/v1/agent/status", {"state": "continuing"}, ["state", "reason", "note", "requestId", "brandId",
                                                               "repoRemote", "agent", "check"]),
    ("post", "/api/v1/runners", {"name": "box2"}, ["name", "agents", "repos", "remotes"]),
    ("patch", "/api/v1/runners/{runner}", {}, ["enabled"]),
    ("post", "/api/v1/runners/{runner}/heartbeat", {"busy": True}, ["agents", "repos", "remotes", "busy"]),
    ("post", "/api/v1/runner-jobs", {"featureIds": ["{feature}"]}, ["featureIds", "docsSectionIds", "film", "brand",
                                                                    "runner", "agent", "repo", "instructions"]),
    ("patch", "/api/v1/runner-jobs/{job}", {}, ["logAppend", "step", "error"]),
    ("post", "/api/v1/ci/keys", {}, ["brand", "name"]),
    ("post", "/api/v1/ci/pull-request", {"number": 1, "repo": "acme/app"}, ["number", "repo", "title", "url", "mergeCommit",
                                                                            "body", "brandId", "runner", "agent"]),
    ("post", "/api/v1/posts", {"posts": [{"film": "{film}", "platform": "x", "text": "hi"}]}, ["posts", "schedule", "agent"]),
    ("patch", "/api/v1/posts/{post}", {}, ["text", "scheduled_at", "status", "platform"]),
]

SIGNED_OUT = [
    ("post", "/api/v1/agent/sign-up", {"email": "a@startup.test"}, ["email", "name", "client", "approval"]),
    ("post", "/api/v1/agent/verify", {"email": "a@startup.test", "code": "123456"}, ["email", "code"]),
    ("post", "/api/v1/agent/approve", {"r": "x", "t": "y", "decision": "approve"}, ["r", "t", "decision"]),
    ("post", "/api/v1/device/start", {}, ["client"]),
    ("post", "/api/v1/device/poll", {"deviceCode": "x"}, ["deviceCode"]),
    ("post", "/api/v1/auth/login", {"email": "a@startup.test"}, ["email"]),
    ("post", "/api/v1/auth/verify", {"email": "a@startup.test", "code": "123456"}, ["email", "code", "name"]),
]


@pytest.fixture
def ids(owner, editor, renders, monkeypatch) -> dict:
    """One of everything the endpoints act on, by the name used in their paths."""
    monkeypatch.setattr("integrations.queue.enqueue", lambda *a, **k: None)  # no website reads or crawls
    film = film_with_take(owner)
    c = owner.client()
    feature = as_json(c.post("/api/v1/features", {"title": "Send"}, format="json"))["id"]
    comment = as_json(c.post(f"/api/v1/films/{film.public_id}/comments", {"body": "hi", "t": 4}, format="json"))["id"]
    runner = as_json(c.post("/api/v1/runners", {"name": "box", "agents": ["claude"], "repos": ["/src"],
                                                "remotes": ["git@github.com:acme/app.git"]}, format="json"))["id"]
    job = as_json(c.post("/api/v1/runner-jobs", {"featureIds": [feature]}, format="json"))["id"]
    post = as_json(c.post("/api/v1/posts", {"posts": [{"film": film.public_id, "platform": "x", "text": "hello"}]},
                          format="json"))["posts"][0]["id"]
    source = DocsSource.objects.create(brand=owner.brand, url="https://docs.acme.test/")
    section = DocsSection.objects.create(source=source, page_url="https://docs.acme.test/q", page_title="Q", heading="Send",
                                         text_hash="x")
    member = as_json(c.get("/api/v1/members"))[-1]["id"]  # the editor's row
    return {"film": film.public_id, "feature": feature, "comment": comment, "runner": runner, "job": job, "post": post,
            "section": section.public_id, "brand": owner.brand.id, "member": member}


def _fill(value, ids: dict):
    if isinstance(value, str):
        return value.format(**ids)
    if isinstance(value, list):
        return [_fill(x, ids) for x in value]
    if isinstance(value, dict):
        return {k: _fill(x, ids) for k, x in value.items()}
    return value


def _sweep(client: APIClient, endpoints, ids: dict) -> list[str]:
    from django.core.cache import cache

    errors = []
    for method, path, body, fields in endpoints:
        path, body = _fill(path, ids), _fill(body, ids)
        for field in fields:
            for odd in ODD:
                cache.clear()  # throttles
                resp = getattr(client, method)(path, {**body, field: odd}, format="json")
                if resp.status_code >= 500:
                    errors.append(f"{method.upper()} {path} {field}={odd!r}: {resp.status_code}")
    return errors


def test_odd_field_values_get_an_error_not_a_crash(owner, ids):
    client = owner.client()
    client.raise_request_exception = False
    assert _sweep(client, ENDPOINTS, ids) == []


def test_odd_field_values_signed_out(db):
    client = APIClient()
    client.raise_request_exception = False
    assert _sweep(client, SIGNED_OUT, {}) == []


@pytest.mark.parametrize("path", ["/api/v1/no-such-endpoint", "/api/v1/films/", "/api/v2/films", "/api/"])
def test_unknown_api_paths_are_a_json_404(owner, path):
    """They used to get Django's HTML page, which an agent cannot read as an error."""
    for client in (owner.client(), APIClient()):
        for method in ("get", "post", "patch", "delete"):
            resp = getattr(client, method)(path)
            assert resp.status_code == 404, (method, path)
            assert resp["Content-Type"] == "application/json"
            assert as_json(resp)["code"] == "not_found"


def test_a_crash_is_json_for_the_api_in_production(owner, settings, monkeypatch):
    settings.DEBUG = False
    monkeypatch.setattr("films.services.docs_plan", lambda *a, **k: 1 / 0)
    client = owner.client()
    client.raise_request_exception = False
    resp = client.get("/api/v1/docs/todo")
    assert resp.status_code == 500 and as_json(resp)["code"] == "server_error"
    assert "ZeroDivisionError" not in resp.content.decode()  # nothing about the code leaks


@pytest.mark.parametrize("body", ["[]", "[1]", '"x"', "5", "null", "true"])
def test_a_body_must_be_a_json_object(owner, ids, body):
    client = owner.client()
    for method, path, _, _ in ENDPOINTS:
        resp = getattr(client, method)(_fill(path, ids), body, content_type="application/json")
        assert resp.status_code == 400, (method, path, resp.content)
        assert as_json(resp) == {"detail": "The request body must be a JSON object.", "code": "parse_error"}
    resp = APIClient().post("/api/v1/agent/verify", body, content_type="application/json")
    assert resp.status_code == 400
