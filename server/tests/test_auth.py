"""Signing in (people, coding agents, machines) and what each kind of token may do."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AgentSignupRequest, ApiToken, Membership

from .conftest import as_json, bearer


def _code(mail) -> str:
    return re.search(r"\b(\d{6})\b", mail.body).group(1)


# ---------------------------------------------------------------------------- bearer tokens
def test_requests_without_a_token_are_turned_away(db):
    resp = APIClient().get("/api/v1/films")
    assert resp.status_code == 401
    assert as_json(resp)["code"] == "not_authenticated"


@pytest.mark.parametrize("header,why", [
    ("Bearer nope", "Malformed token."),
    ("Bearer pfa_" + "x" * 40, "Unknown token."),
])
def test_bad_tokens_are_refused(db, header, why):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=header)
    resp = c.get("/api/v1/films")
    assert resp.status_code == 401
    assert as_json(resp) == {"detail": why, "code": "authentication_failed"}


def test_revoked_and_expired_tokens_stop_working(owner):
    tok, raw = ApiToken.mint(owner.user, owner.workspace)
    assert bearer(raw).get("/api/v1/films").status_code == 200
    ApiToken.objects.filter(pk=tok.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert bearer(raw).get("/api/v1/films").status_code == 401
    tok2, raw2 = ApiToken.mint(owner.user, owner.workspace)
    assert bearer(raw).delete(f"/api/v1/tokens/{tok2.pk}").status_code == 401  # the expired one cannot revoke
    assert bearer(raw2).delete(f"/api/v1/tokens/{tok2.pk}").status_code == 204
    assert bearer(raw2).get("/api/v1/films").status_code == 401


def test_a_person_removed_from_the_workspace_loses_their_tokens(owner, editor):
    raw = editor.token()
    assert bearer(raw).get("/api/v1/films").status_code == 200
    Membership.objects.filter(user=editor.user, workspace=owner.workspace).delete()
    resp = bearer(raw).get("/api/v1/films")
    assert resp.status_code == 401
    assert "no longer a member" in as_json(resp)["detail"]


def test_a_github_action_key_only_reaches_the_ci_endpoints(owner):
    raw = owner.token(ApiToken.CI, owner.brand)
    resp = bearer(raw).get("/api/v1/films")
    assert resp.status_code == 403
    assert as_json(resp)["code"] == "permission_denied"
    assert bearer(raw).get("/api/v1/me").status_code == 403


def test_me_describes_the_token_and_the_server(owner):
    data = as_json(owner.client(ApiToken.CAPTURE).get("/api/v1/me"))
    assert data["email"] == "founder@acme.test"
    assert data["token"]["kind"] == "capture" and data["token"]["brand"] == owner.brand.id
    assert [b["name"] for b in data["brands"]] == ["Acme"]
    assert data["publicUrl"] == "http://testserver"


# ---------------------------------------------------------------------------- capture tokens
@pytest.mark.parametrize("method,path", [
    ("get", "/api/v1/tokens"),
    ("post", "/api/v1/tokens"),
    ("get", "/api/v1/members"),
    ("post", "/api/v1/members"),
    ("post", "/api/v1/device/approve"),
    ("post", "/api/v1/record/prompt"),
    ("post", "/api/v1/runners"),
    ("get", "/api/v1/ci/keys"),
    ("post", "/api/v1/docs/sources"),
])
def test_a_prompts_capture_token_cannot_manage_the_account(owner, method, path):
    resp = getattr(owner.client(ApiToken.CAPTURE), method)(path, {}, format="json")
    assert resp.status_code == 403, (path, resp.content)
    assert as_json(resp)["code"] == "permission_denied"


def test_a_capture_token_cannot_revoke_its_persons_logins(owner):
    tok, raw = ApiToken.mint(owner.user, owner.workspace)
    resp = owner.client(ApiToken.CAPTURE).delete(f"/api/v1/tokens/{tok.pk}")
    assert resp.status_code == 403
    assert bearer(raw).get("/api/v1/films").status_code == 200


def test_a_capture_token_sees_its_own_brand_only(owner, initech):
    c = owner.client(ApiToken.CAPTURE, brand=initech)
    assert [b["name"] for b in as_json(c.get("/api/v1/brands"))] == ["Initech"]
    assert c.get(f"/api/v1/brands/{owner.brand.id}").status_code == 404
    assert "github_webhook_secret" not in as_json(c.get(f"/api/v1/brands/{initech.id}"))


# ---------------------------------------------------------------------------- roles
def test_viewers_watch_but_do_not_publish(owner, viewer):
    c = viewer.client()
    assert c.get("/api/v1/films").status_code == 200
    for method, path in [("post", "/api/v1/record/prompt"), ("post", "/api/v1/runners"), ("post", "/api/v1/features"),
                         ("post", "/api/v1/brands")]:
        resp = getattr(c, method)(path, {"title": "x", "name": "x"}, format="json")
        assert resp.status_code == 403, path
        assert "owner or editor" in as_json(resp)["detail"]
    assert c.post("/api/v1/tokens", {"kind": "capture"}, format="json").status_code == 403
    assert c.post("/api/v1/tokens", {"name": "laptop"}, format="json").status_code == 201  # their own login is fine


def test_only_publishers_see_the_github_webhook_secret(owner, viewer, editor):
    path = f"/api/v1/brands/{owner.brand.id}"
    assert as_json(owner.client().get(path))["github_webhook_secret"] == owner.brand.github_secret
    assert "github_webhook_secret" in as_json(editor.client().get(path))
    assert "github_webhook_secret" not in as_json(viewer.client().get(path))


def test_tokens_name_a_real_brand(owner, stranger):
    c = owner.client()
    assert c.post("/api/v1/tokens", {"kind": "capture"}, format="json").status_code == 400  # a capture token is for one brand
    for brand in (stranger.brand.id, "abc", ["1"], {"a": 1}, True, "9" * 30):
        resp = c.post("/api/v1/tokens", {"name": "x", "brand": brand}, format="json")
        assert resp.status_code == 400, (brand, resp.content)
    resp = c.post("/api/v1/tokens", {"kind": "capture", "brand": owner.brand.id}, format="json")
    assert resp.status_code == 201 and as_json(resp)["brand"] == owner.brand.id


def test_only_owners_invite_and_roles_are_checked(owner, editor, mailoutbox):
    assert editor.client().post("/api/v1/members", {"email": "x@acme.test"}, format="json").status_code == 403
    c = owner.client()
    assert c.post("/api/v1/members", {"email": "x@acme.test", "role": "admin"}, format="json").status_code == 400
    resp = c.post("/api/v1/members", {"email": "new@acme.test", "role": "viewer"}, format="json")
    assert resp.status_code == 201 and as_json(resp)["role"] == "viewer"
    assert "added you to" in mailoutbox[-1].body
    assert {m["email"] for m in as_json(c.get("/api/v1/members"))} == {"founder@acme.test", "editor@acme.test", "new@acme.test"}


# ---------------------------------------------------------------------------- web sign-in
def test_web_sign_in_with_an_emailed_code(db, mailoutbox):
    c = APIClient()
    assert c.post("/api/v1/auth/login", {"email": "Person@Acme.test"}, format="json").status_code == 200
    code = _code(mailoutbox[-1])
    bad = c.post("/api/v1/auth/verify", {"email": "person@acme.test", "code": "000000" if code != "000000" else "111111"},
                 format="json")
    assert bad.status_code == 400 and as_json(bad)["code"] == "invalid_code"
    resp = c.post("/api/v1/auth/verify", {"email": "person@acme.test", "code": code, "name": "Pat"}, format="json")
    assert resp.status_code == 200 and as_json(resp)["role"] == "owner"
    assert as_json(c.get("/api/v1/me"))["email"] == "person@acme.test"
    # A code works once.
    assert c.post("/api/v1/auth/verify", {"email": "person@acme.test", "code": code}, format="json").status_code == 400


def test_new_codes_retire_earlier_codes_even_after_success(db, monkeypatch):
    from accounts import services

    codes = iter(["010203", "040506"])
    monkeypatch.setattr(services, "six_digit_code", lambda: next(codes))
    email = "owner@acme.test"
    first = services.send_login_code(email)
    second = services.send_login_code(email)
    assert not services.check_login_code(email, first)
    assert services.check_login_code(email, second)
    assert not services.check_login_code(email, first)


def test_code_is_refused_after_five_wrong_attempts(db):
    from accounts.services import check_login_code, send_login_code

    email = "owner@acme.test"
    code = send_login_code(email)
    for _ in range(5):
        assert not check_login_code(email, "wrong")
    assert not check_login_code(email, code)


@pytest.mark.parametrize("debug,loopback,visible", [(True, False, False), (False, True, False), (True, True, True)])
def test_dev_code_requires_local_debug_server(db, settings, debug, loopback, visible):
    settings.DEBUG = debug
    settings.PFA_LOOPBACK_ONLY = loopback
    data = as_json(APIClient().post("/api/v1/auth/login", {"email": "owner@acme.test"}, format="json"))
    assert ("devCode" in data) is visible


def test_throwaway_inboxes_are_refused(db):
    resp = APIClient().post("/api/v1/auth/login", {"email": "x@mailinator.com"}, format="json")
    assert resp.status_code == 400 and as_json(resp)["code"] == "disposable_email"


# ---------------------------------------------------------------------------- agent sign-up
def test_an_agent_signs_its_person_up_with_the_emailed_code(db, mailoutbox):
    c = APIClient()
    resp = c.post("/api/v1/agent/sign-up", {"email": "dev@startup.test", "name": "Dev", "client": "claude-code"}, format="json")
    assert resp.status_code == 201
    assert as_json(resp)["status"] == "code_sent"
    mail = mailoutbox[-1]
    assert "claude-code asked to sign you up" in mail.body and "/agent/approve?r=" in mail.body
    out = as_json(c.post("/api/v1/agent/verify", {"email": "dev@startup.test", "code": _code(mail)}, format="json"))
    assert out["status"] == "signed_up" and out["token"].startswith("pfa_")
    assert out["setup"]["mcp"]["claude"] == "claude mcp add product-film-ai --scope user -- pfa serve"
    assert out["setup"]["config"]["apiBaseUrl"] == "http://testserver"
    assert as_json(bearer(out["token"]).get("/api/v1/me"))["email"] == "dev@startup.test"


def test_agent_sign_up_codes_lock_after_five_wrong_tries(db, mailoutbox):
    c = APIClient()
    c.post("/api/v1/agent/sign-up", {"email": "dev@startup.test"}, format="json")
    code = _code(mailoutbox[-1])
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert c.post("/api/v1/agent/verify", {"email": "dev@startup.test", "code": wrong}, format="json").status_code == 400
    assert c.post("/api/v1/agent/verify", {"email": "dev@startup.test", "code": code}, format="json").status_code == 400


def test_an_agent_signs_its_person_up_with_the_approve_link(db, mailoutbox):
    c = APIClient()
    started = as_json(c.post("/api/v1/agent/sign-up", {"email": "dev@startup.test", "client": "codex"}, format="json"))
    status_path = started["statusUrl"].replace("http://testserver", "")
    assert as_json(c.get(status_path)) == {"status": "pending"}
    r, t = re.search(r"r=([a-z0-9]+)&t=([\w-]+)", mailoutbox[-1].body).groups()
    assert as_json(c.get(f"/api/v1/agent/approve?r={r}&t={t}"))["client"] == "codex"
    assert c.get(f"/api/v1/agent/approve?r={r}&t=wrong").status_code == 404
    assert as_json(c.post("/api/v1/agent/approve", {"r": r, "t": t, "decision": "approve"}, format="json"))["status"] == "approved"
    first = as_json(c.get(status_path))
    assert first["status"] == "approved" and first["token"].startswith("pfa_")
    assert as_json(c.get(status_path)) == {"status": "approved", "token": None}  # the token is handed over once
    assert c.post("/api/v1/agent/approve", {"r": r, "t": t, "decision": "deny"}, format="json").status_code == 409


def test_a_denied_or_expired_sign_up_gives_no_token(db, mailoutbox):
    c = APIClient()
    started = as_json(c.post("/api/v1/agent/sign-up", {"email": "dev@startup.test"}, format="json"))
    AgentSignupRequest.objects.filter(public_id=started["requestId"]).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert as_json(c.get(started["statusUrl"].replace("http://testserver", ""))) == {"status": "expired"}


# ---------------------------------------------------------------------------- pfa login (device code)
def test_pfa_login_with_a_device_code(owner):
    anon = APIClient()
    start = as_json(anon.post("/api/v1/device/start", {"client": "pfa-cli@laptop"}, format="json"))
    assert re.fullmatch(r"[A-Z]{4}-[A-Z]{4}", start["userCode"])
    assert as_json(anon.post("/api/v1/device/poll", {"deviceCode": start["deviceCode"]}, format="json")) == {"status": "pending"}
    # A token (even the person's own) cannot approve a sign-in: only the person, in the browser.
    assert owner.client().post("/api/v1/device/approve", {"userCode": start["userCode"]}, format="json").status_code == 403
    browser = APIClient()
    browser.force_login(owner.user)
    assert as_json(browser.post("/api/v1/device/approve", {"userCode": start["userCode"]}, format="json")) == {"status": "approved"}
    out = as_json(anon.post("/api/v1/device/poll", {"deviceCode": start["deviceCode"]}, format="json"))
    assert out["status"] == "approved" and out["setup"]["config"]["brandId"] == str(owner.brand.id)
    assert as_json(bearer(out["token"]).get("/api/v1/me"))["email"] == "founder@acme.test"
    # Collected once.
    assert as_json(anon.post("/api/v1/device/poll", {"deviceCode": start["deviceCode"]}, format="json")) == {"status": "collected"}
