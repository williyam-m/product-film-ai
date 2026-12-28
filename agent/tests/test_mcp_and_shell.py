"""The MCP surface coding agents see, and the shell route (`pfa call`) for agents without MCP."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from pfa import mcp_server


async def test_tools_are_annotated_for_agents():
    tools = await mcp_server.server.list_tools()
    names = {t.name for t in tools}
    assert len(tools) == 39
    assert {"film_guide", "film_check", "film_start", "film_beat", "film_review", "film_upload", "film_finish",
            "film_docs", "film_record_on_runner", "film_list"} <= names
    for t in tools:
        assert t.description, t.name
        assert t.annotations is not None, t.name
    read_only = {t.name for t in tools if t.annotations.read_only_hint}
    assert {"film_guide", "film_check", "film_features", "film_list"} <= read_only
    assert "film_translation" in read_only and "film_save_translation" in names - read_only
    assert "film_impact" in read_only
    assert {"film_read_path", "film_paths"} <= read_only and "film_save_path" in names - read_only
    assert "film_upload" not in read_only and "film_start" not in read_only


async def test_prompts_become_slash_commands():
    prompts = {p.name: p for p in await mcp_server.server.list_prompts()}
    assert set(prompts) == {"record_film", "films_needed", "docs_films", "launch_posts", "translate_film", "learning_path"}
    out = await mcp_server.server.get_prompt("record_film", {"feature": "Recurring invoices"})
    text = " ".join(m.content.text for m in out.messages)
    assert "Recurring invoices" in text and "film_check" in text


async def test_recording_tools_explain_what_to_do_first():
    ok, text, images = await mcp_server.call("film_beat", {"say": "Too early."})
    assert not ok and "Call film_start first" in text and images == []
    ok, text, _ = await mcp_server.call("film_upload", {"confirm": "000000000000"})
    assert not ok and "film_review" in text


async def test_arguments_are_checked_like_mcp_does():
    ok, text, _ = await mcp_server.call("film_start", {"kind": "mobile", "title": "x"})
    assert not ok and "kind" in text


async def test_learning_path_tools_can_only_save_a_draft(monkeypatch):
    key = "path_" + "a" * 20
    writes = []

    def save(endpoint, body):
        writes.append((endpoint, body))
        return {"id": key, "revision": 2}

    monkeypatch.setattr(mcp_server.box.api, "post", save)
    args = {"filmIds": ["film_a", "film_b"], "title": "Onboarding", "brandId": "5"}
    ok, text, _ = await mcp_server.call("film_save_path", {**args, "pathId": key})
    assert not ok and "revision" in text and not writes
    ok, text, _ = await mcp_server.call("film_save_path", {**args, "pathId": key, "revision": 1, "task": {"inputs": "Customer"}})
    assert ok and "revision 2" in text
    endpoint, body = writes[0]
    assert body["task"]["inputs"] == "Customer"
    assert endpoint == "paths/" + key and body["action"] == "save" and body["films"] == args["filmIds"] and body["brand"] == "5"
    ok, _, _ = await mcp_server.call("film_paths", {"pathId": "../films"})
    assert not ok
    prompt = await mcp_server.server.get_prompt("learning_path", {"goal": "Send invoices"})
    assert "film_save_path" in prompt.messages[0].content.text and "Send invoices" in prompt.messages[0].content.text


async def test_read_published_path_and_bound_long_results(monkeypatch):
    calls = []

    def guide(path_id, **params):
        calls.append((path_id, params))
        return {"lessons": [{"slug": "abc", "steps": [{"text": "x" * 50000}]}]}

    monkeypatch.setattr(mcp_server.box.api, "path_guide", guide)
    key = "path_" + "a" * 20
    for invalid in ({"pathId": "../films"}, {"pathId": key, "query": "a" * 121}, {"pathId": key, "film": "a/b"}):
        assert not (await mcp_server.call("film_read_path", invalid))[0]
    assert not calls
    ok, text, _ = await mcp_server.call("film_read_path", {"pathId": key})
    assert ok and json.loads(text)["outline"] and "steps" not in json.loads(text)["lessons"][0]
    ok, text, _ = await mcp_server.call("film_read_path", {"pathId": key, "film": "abc", "query": "X", "language": "es"})
    assert ok and json.loads(text)["lessons"][0]["steps"]
    assert calls[-1] == (key, {"film": "abc", "language": "es", "query": "X", "outline": False})


async def test_guide_works_offline_and_says_the_server_is_down():
    ok, text, _ = await mcp_server.call("film_guide", {})
    assert ok and "film_check" in text and "Could not reach the server" in text
    ok, text, _ = await mcp_server.call("film_guide", {"topic": "electron"})
    assert ok and "Desktop apps (Electron)" in text
    ok, text, _ = await mcp_server.call("film_guide", {"topic": "nope"})
    assert ok and "No topic" in text


def _pfa(*args: str, home: Path, cwd: Path) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PFA_")}
    env.update({"PFA_HOME": str(home), "PFA_DAEMON_IDLE": "60"})
    return subprocess.run([sys.executable, "-m", "pfa", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          timeout=120, check=False)


def test_shell_route_runs_the_same_tools_through_a_daemon(tmp_path: Path, repo: Path):
    home = tmp_path / "pfa-home"
    listed = _pfa("tools", home=home, cwd=repo)
    assert listed.returncode == 0 and "film_start(kind, title" in listed.stdout
    one = _pfa("tools", "film_beat", home=home, cwd=repo)
    assert one.returncode == 0 and json.loads(one.stdout.split("Arguments (JSON schema):", 1)[1])["required"] == ["say"]
    try:
        res = _pfa("call", "film_guide", '{"topic": "limits"}', home=home, cwd=repo)
        assert res.returncode == 0, res.stderr
        assert "Limits of one take" in res.stdout
        # The daemon keeps state between calls, exactly like an MCP session.
        status = _pfa("daemon", "status", home=home, cwd=repo)
        assert "No film is recording" in status.stdout
        bad = _pfa("call", "film_beat", '{"say": "Too early."}', home=home, cwd=repo)
        assert bad.returncode == 1 and "Call film_start first" in bad.stderr
        notjson = _pfa("call", "film_guide", "{oops", home=home, cwd=repo)
        assert notjson.returncode != 0 and "not valid JSON" in notjson.stderr
    finally:
        stopped = _pfa("daemon", "stop", home=home, cwd=repo)
    assert "Stopped 1 daemon" in stopped.stdout


async def test_film_impact_is_read_only(monkeypatch):
    calls = []

    def get(url):
        calls.append(url)
        return {"lost_languages": ["es"], "path_count": 2}

    monkeypatch.setattr(mcp_server.box.api, "get", get)
    ok, text, _ = await mcp_server.call("film_impact", {"versionId": 23})
    assert ok and json.loads(text)["lost_languages"] == ["es"] and calls == ["versions/23/impact"]
    ok, _, _ = await mcp_server.call("film_impact", {"versionId": -1})
    assert not ok and len(calls) == 1


async def test_agent_can_only_request_a_private_dub(monkeypatch):
    calls = []

    def post(path, data):
        calls.append((path, data))
        return {"film": "film_abc", "number": 1, "revision": 5}

    monkeypatch.setattr(mcp_server.box.api, "post", post)
    args = {"versionId": 10, "language": "es", "revision": 4, "title": "Hola", "lines": {"b1": "Hola"}, "chapters": {}}
    ok, text, _ = await mcp_server.call("film_save_translation", {**args, "voice": "say:Mónica"})
    assert ok and "private dub" in text
    path, body = calls[-1]
    assert path == "versions/10/languages/es" and body == {
        "revision": 4, "action": "dub", "voice": "say:Mónica",
        "content": {"title": "Hola", "lines": {"b1": "Hola"}, "chapters": {}},
    }
    ok, _, _ = await mcp_server.call("film_save_translation", args)
    assert ok and calls[-1][1]["action"] == "save" and "voice" not in calls[-1][1]
