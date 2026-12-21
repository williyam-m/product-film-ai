from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from pfa.api import Api, ApiError, NotConfigured
from pfa.config import Config
from pfa.runner import JobRun, Runner, format_agent_line, step_for


def _resp(status: int, body) -> httpx.Response:
    req = httpx.Request("POST", "http://test/api/v1/x")
    if isinstance(body, str):
        return httpx.Response(status, text=body, request=req)
    return httpx.Response(status, json=body, request=req)


def test_api_errors_read_like_sentences():
    with pytest.raises(ApiError) as e:
        Api._raise(_resp(403, {"detail": "Use your own login.", "code": "permission_denied"}))
    assert str(e.value) == "403: Use your own login." and e.value.code == "permission_denied"
    with pytest.raises(ApiError) as e:
        Api._raise(_resp(400, {"manifest": ["Not a valid take manifest."], "code": "bad_confirmation"}))
    assert str(e.value) == "400: manifest: Not a valid take manifest." and e.value.code == "bad_confirmation"
    with pytest.raises(ApiError) as e:
        Api._raise(_resp(502, "<html>Bad gateway</html>"))
    assert e.value.status == 502 and "Bad gateway" in str(e.value)
    Api._raise(_resp(200, {"ok": True}))  # no error


def test_no_token_is_sent_to_a_local_server(monkeypatch):
    seen = {}

    def reply(req):
        seen["auth"] = req.headers.get("Authorization")
        return httpx.Response(200, json={"email": "local@localhost", "localMode": True})

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    assert Api(Config(token=None)).get("me")["localMode"] is True and seen["auth"] is None


def test_a_server_that_wants_a_token_says_how(monkeypatch):
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(
        lambda req: httpx.Response(401, json={"detail": "no"})), **kw))
    with pytest.raises(NotConfigured, match="scripts/local.sh"):
        Api(Config(token=None)).get("me")


def test_unreachable_server_is_a_clear_error():
    with pytest.raises(ApiError) as e:
        Api(Config(token="pfa_x", api_base_url="http://127.0.0.1:9"), timeout=2).get("me")
    assert e.value.code == "unreachable"


def test_claude_stream_json_becomes_short_log_lines():
    use = {"type": "assistant", "message": {"content": [
        {"type": "text", "text": "Recording the invoice flow."},
        {"type": "tool_use", "name": "mcp__product-film-ai__film_start", "input": {"kind": "web"}}]}}
    assert format_agent_line(json.dumps(use)) == 'Recording the invoice flow.\n→ film_start {"kind": "web"}'
    result = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "Kept b1", "is_error": False}]}}
    assert format_agent_line(json.dumps(result)) == "  ← Kept b1"
    assert format_agent_line(json.dumps({"type": "result", "subtype": "success", "result": "Done"})) == "Result (success): Done"
    assert format_agent_line("plain output\n") == "plain output"
    assert format_agent_line("   ") is None
    assert step_for("→ film_review {}", "Recording") == "Reviewing the take"
    assert step_for("no tool here", "Recording") == "Recording"


def _runner(tmp_path: Path, agent_cmd: str | None) -> Runner:
    return Runner(Api(Config(token="pfa_runner_login", api_base_url="http://films.test")), [tmp_path], name="test",
                  agent_cmd=agent_cmd)


def test_custom_agent_command_gets_the_prompt_as_one_argument(tmp_path: Path):
    run = JobRun(_runner(tmp_path, "python my_agent.py --prompt {prompt}"),
                 {"id": "job_1", "agent": "custom", "prompt": "Film it; don't stop. $HOME `x`", "request": "req_1"}, "pfa_capture")
    assert run.argv(run.job["prompt"]) == ["python", "my_agent.py", "--prompt", "Film it; don't stop. $HOME `x`"]
    appended = JobRun(_runner(tmp_path, "my-agent --yes"), {"id": "job_2", "agent": "custom"}, None)
    assert appended.argv("hello") == ["my-agent", "--yes", "hello"]


def test_job_runs_with_its_own_token_home_and_request(tmp_path: Path):
    run = JobRun(_runner(tmp_path, "agent {prompt}"), {"id": "job_1", "agent": "custom", "request": "req_9"}, "pfa_capture")
    run.home = tmp_path / "job-home"
    env = run.env_for_tools()
    assert env["PFA_TOKEN"] == "pfa_capture"  # the job's capture token, not the runner's login
    assert env["PFA_HOME"] == str(run.home)
    assert env["PFA_REQUEST_ID"] == "req_9" and env["PFA_RUNNER_JOB"] == "job_1"
    # Without a capture token from the server the runner's own login is used.
    assert JobRun(_runner(tmp_path, "agent"), {"id": "j", "agent": "custom"}, None).token == "pfa_runner_login"


def test_missing_agent_is_reported(tmp_path: Path):
    run = JobRun(_runner(tmp_path, None), {"id": "job_1", "agent": "no-such-agent"}, None)
    with pytest.raises(RuntimeError, match="No command for the agent"):
        run.argv("hello")


def test_job_refuses_a_repo_the_runner_does_not_have(tmp_path: Path):
    run = JobRun(_runner(tmp_path, "agent"), {"id": "job_1", "agent": "custom", "repo": "/somewhere/else"}, None)
    with pytest.raises(RuntimeError, match="does not have the repo"):
        run.repo()
    assert JobRun(_runner(tmp_path, "agent"), {"id": "j", "agent": "custom", "repo": str(tmp_path)}, None).repo() == tmp_path.resolve()


def test_local_status_follows_this_recording_only(tmp_path, monkeypatch):
    import asyncio

    from pfa.tools import Toolbox

    monkeypatch.delenv("PFA_REQUEST_ID", raising=False)
    api = Api(Config(token=None))
    bodies = []

    def status(path, body):
        bodies.append(body)
        return {"state": "continuing", "id": "req_abc"}

    monkeypatch.setattr(api, "post", status)
    box = Toolbox(api)
    for _ in range(2):
        asyncio.run(box.film_status("continuing", repo_dir=str(tmp_path)))
    assert [b["requestId"] for b in bodies] == [None, "req_abc"]
    assert box._request_id(str(tmp_path.parent)) is None
    monkeypatch.setenv("PFA_REQUEST_ID", "req_runner")
    assert box._request_id(str(tmp_path)) == "req_runner"


@pytest.mark.parametrize("problem", ["interrupt", "truncated", "html", "server_error", "empty", "wrong_type", None])
def test_download_replaces_existing_file_only_after_success(problem, monkeypatch, tmp_path):
    dest = tmp_path / "movie.mp4"
    dest.write_bytes(b"previous")

    def chunks():
        yield b"new"
        if problem == "interrupt":
            raise httpx.ReadError("connection interrupted")
        yield b" version"

    def reply(req):
        assert req.url.host == "server.test"
        if problem == "server_error":
            return httpx.Response(409, json={"detail": "Check this release.", "code": "release_changed"})
        if problem == "html":
            return httpx.Response(200, headers={"Content-Type": "text/html"}, text="Please log in")
        if problem == "empty":
            return httpx.Response(200, content=b"")
        if problem == "wrong_type":
            return httpx.Response(200, text="Service unavailable")
        size = "12" if problem == "truncated" else "11"
        return httpx.Response(200, headers={"Content-Length": size}, content=chunks())

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    client = Api(Config(api_base_url="http://server.test", token="pfa_test"))
    if problem:
        with pytest.raises(ApiError) as exc:
            client.download("/api/v1/paths/path_1/course.zip" if problem == "wrong_type" else "https://public.test/f/video.mp4", dest)
        if problem == "server_error":
            assert exc.value.code == "release_changed"
        assert dest.read_bytes() == b"previous"
    else:
        assert client.download("/f/video.mp4", dest) == 11
        assert dest.read_bytes() == b"new version"
    assert list(tmp_path.iterdir()) == [dest]
