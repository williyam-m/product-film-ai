"""Runners (`pfa runner`), the GitHub Action, the GitHub webhook and auto-refresh."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import ApiToken, Membership
from films import services
from films.models import Feature, Film, RecordRequest, Runner, RunnerJob

from .conftest import as_json, bearer, film_with_take, manifest, upload

REMOTE = "git@github.com:acme/app.git"


@pytest.fixture
def runner(owner) -> dict:
    """A runner registered with the owner's own login, with a checkout of acme/app."""
    c = owner.client()
    resp = c.post("/api/v1/runners", {"name": "build-box", "agents": ["claude", "codex"], "repos": ["/src/acme"],
                                      "remotes": [REMOTE]}, format="json")
    assert resp.status_code == 201, resp.content
    return {"client": c, **as_json(resp)}


def _heartbeat(runner: dict, **body) -> dict:
    resp = runner["client"].post(f"/api/v1/runners/{runner['id']}/heartbeat", body, format="json")
    assert resp.status_code == 200, resp.content
    return as_json(resp)


def _feature(owner, title="Send an invoice") -> str:
    return as_json(owner.client().post("/api/v1/features", {"title": title}, format="json"))["id"]


# ---------------------------------------------------------------------------- runners
def test_registering_again_updates_the_same_runner(owner, runner):
    again = as_json(runner["client"].post("/api/v1/runners", {"name": "build-box", "agents": ["copilot"]}, format="json"))
    assert again["id"] == runner["id"] and again["agents"] == ["copilot"]
    listed = as_json(owner.client().get("/api/v1/runners"))
    assert [r["id"] for r in listed] == [runner["id"]] and listed[0]["online"] is True


def test_who_may_run_a_runner(owner, viewer, runner):
    assert owner.client(ApiToken.CAPTURE).post("/api/v1/runners", {"name": "x"}, format="json").status_code == 403
    assert viewer.client().post("/api/v1/runners", {"name": "x"}, format="json").status_code == 403
    for c in (owner.client(ApiToken.CAPTURE), viewer.client()):
        assert c.post(f"/api/v1/runners/{runner['id']}/heartbeat", {}, format="json").status_code == 403


def test_a_job_needs_something_to_film_and_a_runner(owner):
    c = owner.client()
    assert c.post("/api/v1/runner-jobs", {}, format="json").status_code == 400
    resp = c.post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)]}, format="json")
    assert resp.status_code == 400 and "pfa runner" in as_json(resp)["runner"]


def test_an_agent_the_runner_lacks_is_refused_and_leaves_nothing_behind(owner, runner):
    resp = owner.client().post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)], "agent": "cursor"}, format="json")
    assert resp.status_code == 400 and "build-box has claude, codex" in as_json(resp)["agent"]
    assert not RecordRequest.objects.exists()


def test_a_runner_job_from_start_to_film(owner, runner, renders):
    fid = _feature(owner)
    queued = as_json(owner.client().post("/api/v1/runner-jobs", {"featureIds": [fid], "instructions": "Show the total."},
                                         format="json"))
    assert (queued["status"], queued["runner"], queued["agent"], queued["source"]) == ("queued", runner["id"], "claude", "runner")

    assert _heartbeat(runner, busy=True)["job"] is None  # a busy runner gets nothing
    hb = _heartbeat(runner)
    job, token = hb["job"], hb["token"]
    assert job["id"] == queued["id"] and job["status"] == "running"
    assert token.startswith("pfa_") and token not in job["prompt"]  # the token travels beside the prompt
    assert "Nobody is at this computer" in job["prompt"] and "You are running unattended" in job["prompt"]
    assert f'"featureIds": ["{fid}"]' in job["prompt"] and "Notes from the team: Show the total." in job["prompt"]
    assert _heartbeat(runner)["job"] is None  # claimed once

    # The runner reports progress; its coding agent records with the job's capture token.
    path = f"/api/v1/runner-jobs/{job['id']}"
    runner["client"].patch(path, {"step": "Recording", "logAppend": "→ film_start {}\n"}, format="json")
    m = manifest(request_id=job["request"], feature_ids=[fid])
    film_id = as_json(upload(bearer(token), m))["film"]
    out = as_json(runner["client"].patch(path, {"status": "succeeded"}, format="json"))
    assert (out["status"], out["step"], out["film"]) == ("succeeded", "Take uploaded", film_id)
    assert out["log"] == "→ film_start {}\n"
    # The job's token dies with the job.
    assert bearer(token).get("/api/v1/films").status_code == 401
    req = RecordRequest.objects.get(public_id=job["request"])
    assert req.state == RecordRequest.DONE and req.film.public_id == film_id


def test_a_job_that_ends_without_a_take_has_failed(owner, runner):
    owner.client().post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)]}, format="json")
    job = _heartbeat(runner)["job"]
    out = as_json(runner["client"].patch(f"/api/v1/runner-jobs/{job['id']}", {"status": "succeeded"}, format="json"))
    assert out["status"] == "failed" and "without uploading a take" in out["error"]


def test_nothing_to_show_skips_the_job(owner, runner):
    owner.client().post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)]}, format="json")
    hb = _heartbeat(runner)
    agent = bearer(hb["token"])
    agent.post("/api/v1/agent/status", {"state": "blocked", "reason": "nothing_to_show", "note": "A CI-only change.",
                                        "requestId": hb["job"]["request"]}, format="json")
    out = as_json(runner["client"].patch(f"/api/v1/runner-jobs/{hb['job']['id']}", {"status": "succeeded"}, format="json"))
    assert (out["status"], out["error"]) == ("skipped", "A CI-only change.")


def test_stopping_a_job(owner, runner):
    owner.client().post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)]}, format="json")
    hb = _heartbeat(runner)
    path = f"/api/v1/runner-jobs/{hb['job']['id']}"
    assert bearer(hb["token"]).post(path).status_code == 403  # the agent cannot stop (or report on) its own job
    assert as_json(owner.client().post(path))["status"] == "cancelled"
    resp = runner["client"].patch(path, {"status": "succeeded"}, format="json")
    assert resp.status_code == 409 and as_json(resp)["cancelled"] is True
    assert bearer(hb["token"]).get("/api/v1/films").status_code == 401


def test_a_paused_runner_gets_no_jobs(owner, runner):
    owner.client().post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)]}, format="json")
    owner.client().patch(f"/api/v1/runners/{runner['id']}", {"enabled": False}, format="json")
    assert _heartbeat(runner) == {"job": None, "enabled": False}


def test_a_jobs_token_acts_for_someone_who_can_still_publish(owner, editor, runner):
    editor.client().post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)]}, format="json")
    Membership.objects.filter(user=editor.user).update(role=Membership.VIEWER)  # demoted before the job ran
    hb = _heartbeat(runner)
    tok = ApiToken.objects.get(prefix=hb["token"][:12])
    assert tok.user == owner.user and tok.kind == ApiToken.CAPTURE and tok.brand == owner.brand


def test_jobs_nobody_picks_up_and_runners_that_go_quiet_expire(owner, runner):
    c = owner.client()
    stuck = as_json(c.post("/api/v1/runner-jobs", {"featureIds": [_feature(owner)]}, format="json"))
    RunnerJob.objects.filter(public_id=stuck["id"]).update(created_at=timezone.now() - timedelta(minutes=31))
    assert services.expire_jobs() == 1
    assert RunnerJob.objects.get(public_id=stuck["id"]).step == "Not picked up"

    c.post("/api/v1/runner-jobs", {"featureIds": [_feature(owner, "Another")]}, format="json")
    hb = _heartbeat(runner)
    Runner.objects.filter(public_id=runner["id"]).update(last_seen=timezone.now() - timedelta(minutes=11))
    assert services.expire_jobs() == 1
    job = RunnerJob.objects.get(public_id=hb["job"]["id"])
    assert (job.status, job.step) == ("failed", "Runner offline")
    assert bearer(hb["token"]).get("/api/v1/films").status_code == 401


def test_jobs_go_to_a_runner_with_the_repo(owner):
    ws = owner.workspace
    Runner.objects.create(workspace=ws, name="other", agents=["claude"], repos=["/x"], remotes=["git@github.com:globex/x.git"])
    mine = Runner.objects.create(workspace=ws, name="mine", agents=["claude"], repos=["/a", "/b"],
                                 remotes=["git@github.com:other/y.git", "https://github.com/acme/app"])
    picked = services.runner_for(ws, repo_remote=REMOTE)
    assert picked == mine
    assert services.repo_on_runner(mine, REMOTE) == "/b"


# ---------------------------------------------------------------------------- GitHub Action
def _ci_key(owner) -> str:
    resp = owner.client().post("/api/v1/ci/keys", {"name": "acme/app"}, format="json")
    assert resp.status_code == 201
    return as_json(resp)["token"]


def test_github_action_keys_are_for_publishers(owner, viewer):
    assert viewer.client().post("/api/v1/ci/keys", {}, format="json").status_code == 403
    assert owner.client(ApiToken.CAPTURE).post("/api/v1/ci/keys", {}, format="json").status_code == 403
    key = _ci_key(owner)
    assert bearer(key).get("/api/v1/ci/keys").status_code == 403  # a key cannot make keys
    assert [k["name"] for k in as_json(owner.client().get("/api/v1/ci/keys"))] == ["acme/app"]


def test_the_action_queues_one_film_per_merged_pull_request(owner, runner):
    key = bearer(_ci_key(owner))
    pr = {"number": 42, "repo": "acme/app", "title": "Send invoices by email", "url": "https://github.com/acme/app/pull/42",
          "mergeCommit": "d" * 40, "body": "Adds a Send button.", "author": "octocat"}
    resp = key.post("/api/v1/ci/pull-request", pr, format="json")
    assert resp.status_code == 201, resp.content
    out = as_json(resp)
    assert out["created"] is True and out["runner"] == "build-box"
    assert out["statusUrl"] == f"http://testserver/api/v1/ci/jobs/{out['job']}"
    again = key.post("/api/v1/ci/pull-request", {**pr, "repo": "https://github.com/acme/app.git"}, format="json")
    assert again.status_code == 200 and as_json(again)["job"] == out["job"]  # one film per pull request
    status = as_json(key.get(f"/api/v1/ci/jobs/{out['job']}"))
    assert status["status"] == "queued" and status["film"] is None
    feature = Feature.objects.get(external_ref=pr["url"])
    assert feature.source == Feature.GITHUB and feature.title == "Send invoices by email"
    prompt = _heartbeat(runner)["job"]["prompt"]
    assert f"git show --first-parent {'d' * 40}" in prompt and 'reason=\\"nothing_to_show\\"' not in prompt
    assert 'reason="nothing_to_show"' in prompt


def test_the_action_needs_a_runner_and_a_pull_request(owner):
    key = bearer(_ci_key(owner))
    assert key.post("/api/v1/ci/pull-request", {"repo": "acme/app"}, format="json").status_code == 400
    for bad in ({"number": -1}, {"number": True}, {"number": "9" * 30}, {"repo": ["acme/app"]}, {"repo": 5}):
        resp = key.post("/api/v1/ci/pull-request", {"number": 1, "repo": "acme/app", **bad}, format="json")
        assert resp.status_code == 400, (bad, resp.content)
    resp = key.post("/api/v1/ci/pull-request", {"number": 1, "repo": "acme/app"}, format="json")
    assert resp.status_code == 400 and as_json(resp)["code"] == "no_runner"


def test_pull_requests_without_a_url_are_not_filed_under_other_features(owner, runner):
    """Matching features on an empty URL put every such PR under one manual feature, or made a 500 once two had none."""
    manual = Feature.objects.create(brand=owner.brand, title="Hand-made")
    Feature.objects.create(brand=owner.brand, title="Another hand-made")
    key = bearer(_ci_key(owner))
    for n in (7, 8):
        resp = key.post("/api/v1/ci/pull-request", {"number": n, "repo": "acme/app", "title": f"PR {n}"}, format="json")
        assert resp.status_code == 201, resp.content
        job = RunnerJob.objects.get(public_id=as_json(resp)["job"])
        feature = job.request.features.get()
        assert feature != manual and feature.title == f"PR {n}"
        assert feature.external_ref == f"https://github.com/acme/app/pull/{n}"
    assert not manual.films.exists() and Feature.objects.filter(brand=owner.brand).count() == 4


def test_a_key_stops_working_when_its_maker_can_no_longer_publish(owner, editor, runner):
    key = bearer(_ci_key(editor))
    Membership.objects.filter(user=editor.user).update(role=Membership.VIEWER)
    assert key.post("/api/v1/ci/pull-request", {"number": 1, "repo": "acme/app"}, format="json").status_code == 403


# ---------------------------------------------------------------------------- GitHub webhook
def _hook(brand, event: str, payload: dict, secret: str | None = None):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new((secret or brand.github_secret).encode(), body, hashlib.sha256).hexdigest()
    return APIClient().post(f"/api/v1/integrations/github/{brand.id}", data=body, content_type="application/json",
                            HTTP_X_HUB_SIGNATURE_256=sig, HTTP_X_GITHUB_EVENT=event)


def test_the_webhook_checks_its_signature(owner):
    assert _hook(owner.brand, "ping", {}, secret="wrong").status_code == 401
    assert as_json(_hook(owner.brand, "ping", {})) == {"ok": True}


@pytest.mark.parametrize("event,payload", [
    ("push", []),
    ("push", {"commits": "abc"}),
    ("push", {"commits": [1, None, "x"]}),
    ("pull_request", {"action": "closed", "pull_request": "x"}),
    ("pull_request", {"action": "closed", "pull_request": {"merged": True, "html_url": ["x"], "title": 5, "user": "octocat"},
                      "repository": []}),
])
def test_odd_webhook_payloads_are_not_server_errors(owner, event, payload):
    owner.brand.pr_films = True
    owner.brand.save()
    assert _hook(owner.brand, event, payload).status_code < 500


def test_a_push_flags_the_films_it_changes(owner):
    film = film_with_take(owner, watch_paths=["src/invoices/"])
    other = film_with_take(owner, title="Reports", watch_paths=["src/reports/"])
    out = as_json(_hook(owner.brand, "push", {"commits": [
        {"id": "e" * 40, "message": "Rename Send to Send now", "timestamp": "2026-12-12T10:00:00Z",
         "modified": ["src/invoices/send.js"], "added": [], "removed": []}]}))
    assert out == {"stale": [film.public_id]}
    film.refresh_from_db()
    other.refresh_from_db()
    assert film.stale and film.stale_reasons[0]["path"] == "src/invoices/send.js" and not other.stale


def test_auto_refresh_asks_a_runner_for_a_new_take(owner, runner, renders):
    owner.brand.auto_refresh = "all"
    owner.brand.save()
    film = film_with_take(owner, watch_paths=["src/invoices/"], git={"remote": REMOTE, "commit": "a" * 40})
    _hook(owner.brand, "push", {"commits": [{"id": "e" * 40, "modified": ["src/invoices/send.js"]}]})
    job = RunnerJob.objects.get()
    assert (job.request.source, job.request.film, job.request.auto_publish, job.repo) == ("auto", film, True, "/src/acme")
    hb = _heartbeat(runner)
    assert f'film_changes(filmId="{film.public_id}")' in hb["job"]["prompt"]
    # A second push while the refresh runs does not queue another.
    _hook(owner.brand, "push", {"commits": [{"id": "f" * 40, "modified": ["src/invoices/total.js"]}]})
    assert RunnerJob.objects.count() == 1
    # The new take goes live by itself (auto-publish), and the job succeeds.
    m = manifest(film_id=film.public_id, request_id=hb["job"]["request"], git={"remote": REMOTE, "commit": "e" * 40})
    assert as_json(upload(bearer(hb["token"]), m))["awaitingPublish"] is False
    out = as_json(runner["client"].patch(f"/api/v1/runner-jobs/{hb['job']['id']}", {"status": "succeeded"}, format="json"))
    assert out["status"] == "succeeded"


def test_an_auto_refresh_that_finds_the_film_still_accurate_is_skipped(owner, runner):
    owner.brand.auto_refresh = "all"
    owner.brand.save()
    film = film_with_take(owner, watch_paths=["src/"], git={"remote": REMOTE})
    _hook(owner.brand, "push", {"commits": [{"id": "e" * 40, "modified": ["src/readme.md"]}]})
    hb = _heartbeat(runner)
    bearer(hb["token"]).post(f"/api/v1/films/{film.public_id}/still-accurate", {"reason": "Docs only."}, format="json")
    out = as_json(runner["client"].patch(f"/api/v1/runner-jobs/{hb['job']['id']}", {"status": "succeeded"}, format="json"))
    assert (out["status"], out["step"]) == ("skipped", "Still accurate: no new take")


def _merged(number=7):
    return {"action": "closed", "repository": {"clone_url": "https://github.com/acme/app.git"},
            "pull_request": {"number": number, "merged": True, "title": "Invoice reminders", "body": "Sends reminders.",
                             "html_url": f"https://github.com/acme/app/pull/{number}", "merge_commit_sha": "c" * 40,
                             "user": {"login": "octocat"}}}


def test_a_merged_pull_request_becomes_a_feature(owner):
    out = as_json(_hook(owner.brand, "pull_request", _merged()))
    assert out["created"] is True and Feature.objects.get(public_id=out["feature"]).title == "Invoice reminders"
    assert as_json(_hook(owner.brand, "pull_request", {**_merged(), "action": "opened"})) == {"ignored": "opened"}


def test_pr_films_queue_a_runner_job_from_the_webhook(owner, runner):
    owner.brand.pr_films = True
    owner.brand.save()
    out = as_json(_hook(owner.brand, "pull_request", _merged()))
    assert out["queued"] is True
    job = RunnerJob.objects.get(public_id=out["job"])
    assert job.request.pull_request["repo"] == "github.com/acme/app" and job.request.source == RecordRequest.GITHUB
    # The Action for the same pull request finds the webhook's job.
    again = bearer(_ci_key(owner)).post("/api/v1/ci/pull-request", {"number": 7, "repo": "acme/app"}, format="json")
    assert as_json(again)["job"] == job.public_id


def test_pr_films_without_a_runner_explain_why(owner):
    owner.brand.pr_films = True
    owner.brand.save()
    out = as_json(_hook(owner.brand, "pull_request", _merged()))
    assert out["job"] is None and "pfa runner" in out["note"]
    assert not RecordRequest.objects.exists()


def test_agent_status_tells_the_person_where_the_agent_is(owner):
    c = owner.client(ApiToken.CAPTURE)
    assert c.post("/api/v1/agent/status", {"state": "lost"}, format="json").status_code == 400
    assert c.post("/api/v1/agent/status", {"state": "blocked", "reason": "bored"}, format="json").status_code == 400
    out = as_json(c.post("/api/v1/agent/status", {"state": "waiting", "reason": "needs_ok_on_check", "agent": "claude-code",
                                                  "note": "Port 5432 is a real database.", "check": {"data": "stop", "x": "?"}},
                         format="json"))
    assert (out["state"], out["reason"], out["agent"]) == ("waiting", "needs_ok_on_check", "claude-code")
    assert out["check_summary"] == {"data": "stop"}
    leak = as_json(c.post("/api/v1/agent/status", {"state": "continuing", "note": "key " + "sk-" + "a" * 40}, format="json"))
    assert "withheld" in leak["note"]
    assert RecordRequest.objects.count() == 1  # one running request per token and agent
    assert Film.objects.count() == 0
