"""The team: inviting people, roles, removing people, leaving, and working in more than one workspace."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from accounts.models import ApiToken, Brand, Membership, Workspace

from .conftest import as_json, bearer

User = get_user_model()


def browser(acct) -> APIClient:
    """The web app: a session, as a person signed in to the browser."""
    c = APIClient()
    c.force_login(acct.user)
    return c


def _member_id(acct) -> int:
    return Membership.objects.get(user=acct.user, workspace=acct.workspace).pk


# ---------------------------------------------------------------------------- inviting
def test_someone_invited_lands_in_the_team_workspace(owner, mailoutbox):
    resp = owner.client().post("/api/v1/members", {"email": "New@Acme.test", "role": "editor"}, format="json")
    assert resp.status_code == 201
    assert as_json(resp)["email"] == "new@acme.test"
    assert "as editor" in mailoutbox[-1].body
    invitee = User.objects.get(email="new@acme.test")
    # No empty workspace of their own: the team's is their only one, so it is where they sign in.
    assert list(Membership.objects.filter(user=invitee).values_list("workspace_id", "role")) == [(owner.workspace.id, "editor")]
    me = as_json(browser(type(owner)(invitee, owner.workspace, owner.brand)).get("/api/v1/me"))
    assert me["workspace"]["id"] == owner.workspace.id and me["role"] == "editor"


def test_inviting_someone_again_does_not_change_their_role(owner, editor):
    resp = owner.client().post("/api/v1/members", {"email": "editor@acme.test", "role": "viewer"}, format="json")
    assert resp.status_code == 409 and as_json(resp)["code"] == "already_member"
    assert Membership.objects.get(user=editor.user, workspace=owner.workspace).role == "editor"
    # Not even the owner's own row: "inviting" yourself as a viewer used to leave the workspace without an owner.
    resp = owner.client().post("/api/v1/members", {"email": "founder@acme.test", "role": "viewer"}, format="json")
    assert resp.status_code == 409
    assert Membership.objects.get(user=owner.user, workspace=owner.workspace).role == "owner"


def test_bad_invites_are_refused_without_a_500(owner):
    c = owner.client()
    for body in ({"email": "not-an-email"}, {"email": ["x@acme.test"]}, {"email": "x@acme.test", "role": ["owner"]},
                 {"email": "x@acme.test", "role": {"a": 1}}, {"email": "x@acme.test", "role": "admin"}):
        resp = c.post("/api/v1/members", body, format="json")
        assert resp.status_code == 400, (body, resp.content)
    assert as_json(c.post("/api/v1/members", {"email": "nope"}, format="json"))["email"]


# ---------------------------------------------------------------------------- roles
def test_owners_change_roles(owner, editor, viewer):
    path = f"/api/v1/members/{_member_id(viewer)}"
    assert editor.client().patch(path, {"role": "editor"}, format="json").status_code == 403
    assert owner.client(ApiToken.CAPTURE).patch(path, {"role": "editor"}, format="json").status_code == 403
    assert owner.client().patch(path, {"role": "admin"}, format="json").status_code == 400
    resp = owner.client().patch(path, {"role": "editor"}, format="json")
    assert resp.status_code == 200 and as_json(resp)["role"] == "editor"
    # The promotion takes effect at once: the viewer can now make a prompt.
    assert viewer.client().post("/api/v1/record/prompt", {}, format="json").status_code == 201


def test_a_workspace_keeps_an_owner(owner, editor):
    mine = f"/api/v1/members/{_member_id(owner)}"
    resp = owner.client().patch(mine, {"role": "editor"}, format="json")
    assert resp.status_code == 400 and as_json(resp)["code"] == "last_owner"
    assert browser(owner).delete(mine).status_code == 400  # nor leave it ownerless
    # With a second owner, the first can step down.
    owner.client().patch(f"/api/v1/members/{_member_id(editor)}", {"role": "owner"}, format="json")
    assert owner.client().patch(mine, {"role": "editor"}, format="json").status_code == 200
    assert Membership.objects.get(user=owner.user, workspace=owner.workspace).role == "editor"


def test_members_of_another_workspace_are_out_of_reach(owner, stranger):
    theirs = f"/api/v1/members/{_member_id(stranger)}"
    assert owner.client().patch(theirs, {"role": "viewer"}, format="json").status_code == 404
    assert owner.client().delete(theirs).status_code == 404
    assert Membership.objects.get(user=stranger.user).role == "owner"


# ---------------------------------------------------------------------------- removing and leaving
def test_removing_someone_revokes_their_tokens_for_good(owner, editor):
    laptop = editor.token()
    _, key = ApiToken.mint(editor.user, owner.workspace, kind=ApiToken.CI, brand=owner.brand)
    assert editor.client().delete(f"/api/v1/members/{_member_id(owner)}").status_code == 403  # editors remove nobody
    assert browser(owner).delete(f"/api/v1/members/{_member_id(editor)}").status_code == 204
    assert bearer(laptop).get("/api/v1/films").status_code == 401
    # Invited back, their old laptop token and GitHub Action key stay dead.
    owner.client().post("/api/v1/members", {"email": "editor@acme.test", "role": "editor"}, format="json")
    assert bearer(laptop).get("/api/v1/films").status_code == 401
    assert bearer(key).post("/api/v1/ci/pull-request", {"number": 1, "repo": "acme/app"}, format="json").status_code == 401


def test_anyone_can_leave(owner, viewer):
    resp = browser(viewer).delete(f"/api/v1/members/{_member_id(viewer)}")
    assert resp.status_code == 204
    assert not Membership.objects.filter(user=viewer.user, workspace=owner.workspace).exists()


def test_any_publisher_revokes_the_teams_github_action_keys(owner, editor, viewer):
    """A key belongs to the repo, not to whoever made it: Settings lists them all, and every Revoke works."""
    tok, raw = ApiToken.mint(editor.user, owner.workspace, kind=ApiToken.CI, brand=owner.brand)
    assert viewer.client().delete(f"/api/v1/tokens/{tok.pk}").status_code == 403
    assert owner.client().delete(f"/api/v1/tokens/{tok.pk}").status_code == 204
    assert bearer(raw).post("/api/v1/ci/pull-request", {"number": 1, "repo": "acme/app"}, format="json").status_code == 401
    # Someone else's own login is still theirs alone.
    own, _ = ApiToken.mint(editor.user, owner.workspace)
    assert owner.client().delete(f"/api/v1/tokens/{own.pk}").status_code == 404


def test_github_action_keys_of_people_who_left_are_not_listed(owner, editor):
    ApiToken.mint(editor.user, owner.workspace, kind=ApiToken.CI, brand=owner.brand, name="editor's key")
    ApiToken.mint(owner.user, owner.workspace, kind=ApiToken.CI, brand=owner.brand, name="owner's key")
    Membership.objects.filter(user=editor.user, workspace=owner.workspace).delete()  # gone, but not through the API
    assert [k["name"] for k in as_json(owner.client().get("/api/v1/ci/keys"))] == ["owner's key"]


def test_a_prompts_capture_token_cannot_touch_the_team(owner, editor):
    c = owner.client(ApiToken.CAPTURE)
    assert c.delete(f"/api/v1/members/{_member_id(editor)}").status_code == 403
    assert c.patch(f"/api/v1/members/{_member_id(owner)}", {"role": "viewer"}, format="json").status_code == 403


# ---------------------------------------------------------------------------- more than one workspace
def test_the_web_app_switches_workspaces(owner, stranger):
    Membership.objects.create(user=owner.user, workspace=stranger.workspace, role=Membership.VIEWER)
    c = browser(owner)
    me = as_json(c.get("/api/v1/me"))
    assert me["workspace"]["id"] == owner.workspace.id and me["role"] == "owner"
    assert [(w["id"], w["role"]) for w in me["workspaces"]] == [(owner.workspace.id, "owner"), (stranger.workspace.id, "viewer")]
    there = as_json(c.get("/api/v1/me", HTTP_X_WORKSPACE=str(stranger.workspace.id)))
    assert there["workspace"]["id"] == stranger.workspace.id and there["role"] == "viewer"
    assert [b["id"] for b in there["brands"]] == [stranger.brand.id]
    # A workspace you are not in, or a header that is not an id, falls back to your first (never a 500).
    other = Workspace.objects.create(name="Elsewhere")
    Brand.objects.create(workspace=other, name="Hidden")
    for header in (str(other.id), "abc", "1.5", "9" * 30, "[1]", "-1", "١"):
        resp = c.get("/api/v1/me", HTTP_X_WORKSPACE=header)
        assert resp.status_code == 200, header
        assert as_json(resp)["workspace"]["id"] == owner.workspace.id
    # A token is tied to its own workspace: the header does not move it.
    assert as_json(owner.client().get("/api/v1/me", HTTP_X_WORKSPACE=str(stranger.workspace.id)))["workspace"]["id"] == owner.workspace.id


def test_roles_are_per_workspace(owner, stranger):
    """An owner of one workspace who is a viewer in another publishes nothing there."""
    Membership.objects.create(user=owner.user, workspace=stranger.workspace, role=Membership.VIEWER)
    c = browser(owner)
    there = {"HTTP_X_WORKSPACE": str(stranger.workspace.id)}
    resp = c.post("/api/v1/record/prompt", {}, format="json", **there)
    assert resp.status_code == 403 and "owner or editor" in as_json(resp)["detail"]
    assert c.post("/api/v1/members", {"email": "x@acme.test"}, format="json", **there).status_code == 403
    assert c.post("/api/v1/record/prompt", {}, format="json").status_code == 201  # at home it still can
