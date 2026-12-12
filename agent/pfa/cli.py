"""``pfa``: the product-film-ai command line.

    pfa serve                     run the MCP server on stdio (what coding agents launch)
    pfa install [--token T]       save the token and add the MCP server to your coding agents
    pfa login                     sign this machine in with a code you approve in the browser
    pfa doctor                    check ffmpeg, Chromium, the token and the server
    pfa check                     the safety checklist for the current repo
    pfa run plan.json [--yes]     run a list of tool calls without an agent (CI, scripted re-records)
    pfa watch-comments <filmId>   print new team comments as they arrive (2 h max)
    pfa runner                    record films on request with this machine's coding agent
    pfa call <tool> [json]        call one tool once and print the answer
    pfa skill | version
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import shlex
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from .api import Api, ApiError
from .config import config_path, describe, load_config, save_config

SERVER_NAME = "product-film-ai"


def serve_command() -> list[str]:
    return [sys.executable, "-m", "pfa", "serve"]


# ---------------------------------------------------------------------------- install
def _merge_json(path: Path, key: str, entry: dict) -> None:
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text() or "{}")
        except ValueError:
            raise SystemExit(f"{path} is not valid JSON; not touching it. Add the server by hand (see `pfa install --print`).")
    data.setdefault(key, {})[SERVER_NAME] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def _vscode_user_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Code/User"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", "")) / "Code/User"
    return Path.home() / ".config/Code/User"


def add_to_client(client: str, project: Path | None) -> str:
    cmd = serve_command()
    stdio = {"command": cmd[0], "args": cmd[1:]}
    if client == "claude":
        exe = shutil.which("claude")
        if not exe:
            return "claude: not found (skipped)"
        subprocess.run([exe, "mcp", "remove", SERVER_NAME, "--scope", "user"], capture_output=True)
        res = subprocess.run([exe, "mcp", "add", SERVER_NAME, "--scope", "user", "--", *cmd], capture_output=True, text=True)
        return "claude: added" if res.returncode == 0 else f"claude: failed ({res.stderr.strip()[:200]})"
    if client == "vscode":
        path = (project / ".vscode" / "mcp.json") if project else (_vscode_user_dir() / "mcp.json")
        _merge_json(path, "servers", {"type": "stdio", **stdio})
        return f"vscode (GitHub Copilot): added to {path}"
    if client == "cursor":
        path = (project / ".cursor" / "mcp.json") if project else (Path.home() / ".cursor" / "mcp.json")
        _merge_json(path, "mcpServers", stdio)
        return f"cursor: added to {path}"
    if client == "codex":
        path = Path.home() / ".codex" / "config.toml"
        block = f'\n[mcp_servers.{SERVER_NAME}]\ncommand = {json.dumps(cmd[0])}\nargs = {json.dumps(cmd[1:])}\n'
        text = path.read_text() if path.exists() else ""
        if f"[mcp_servers.{SERVER_NAME}]" in text:
            return f"codex: already in {path}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + block)
        return f"codex: added to {path}"
    return f"{client}: unknown client"


def detect_clients() -> list[str]:
    found = []
    if shutil.which("claude"):
        found.append("claude")
    if _vscode_user_dir().exists():
        found.append("vscode")
    if (Path.home() / ".cursor").exists():
        found.append("cursor")
    if shutil.which("codex") or (Path.home() / ".codex").exists():
        found.append("codex")
    return found


def print_setup() -> None:
    cmd = serve_command()
    print("Add a stdio MCP server named product-film-ai that runs:\n  " + shlex.join(cmd))
    print("\nClaude Code:  claude mcp add product-film-ai --scope user -- " + shlex.join(cmd))
    print('VS Code (GitHub Copilot), .vscode/mcp.json:\n  {"servers": {"product-film-ai": {"type": "stdio", "command": '
          + json.dumps(cmd[0]) + ', "args": ' + json.dumps(cmd[1:]) + "}}}")
    print('Cursor, ~/.cursor/mcp.json:\n  {"mcpServers": {"product-film-ai": {"command": ' + json.dumps(cmd[0]) + ', "args": ' + json.dumps(cmd[1:]) + "}}}")
    print(f"Codex, ~/.codex/config.toml:\n  [mcp_servers.product-film-ai]\n  command = {json.dumps(cmd[0])}\n  args = {json.dumps(cmd[1:])}")


def cmd_install(a) -> int:
    cfg = load_config()
    if a.token:
        cfg.token = a.token
    if a.api_url:
        cfg.api_base_url = a.api_url
    if a.brand:
        cfg.brand_id = a.brand
    if not cfg.token:
        print("No token yet. Signing in with a code you approve in the browser...")
        if cmd_login(a) != 0:
            return 1
        cfg = load_config()
    try:
        me = Api(cfg).get("me")
        print(f"Signed in as {me['email']} ({me['workspace']['name']}).")
        if not cfg.brand_id and me.get("brands"):
            cfg.brand_id = str(me["brands"][0]["id"])
    except ApiError as exc:
        print(f"Warning: {exc}")
    path = save_config(cfg)
    print(f"Saved {path} (mode 600).")
    if a.print:
        print_setup()
        return 0
    clients = a.client or detect_clients()
    if clients == ["none"]:
        clients = []
    project = Path(a.project).resolve() if a.project else None
    for c in clients:
        print(add_to_client(c, project))
    if not clients:
        print_setup()
    print("\nReload your coding agent's MCP servers, then ask it: \"Use product-film-ai to record a film of <a feature>\".")
    return 0


# ---------------------------------------------------------------------------- login
def cmd_login(a) -> int:
    cfg = load_config()
    if getattr(a, "api_url", None):
        cfg.api_base_url = a.api_url
    api = Api(cfg)
    try:
        start = api.post("device/start", {"client": f"pfa-cli@{socket.gethostname().split('.')[0]}"}, auth=False)
    except ApiError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Open {start['verificationUrl']}\nand confirm the code {start['userCode']}.")
    if not getattr(a, "no_browser", False):
        try:
            import webbrowser

            webbrowser.open(start["verificationUrl"])
        except Exception:
            pass
    deadline = time.time() + start["expiresIn"]
    while time.time() < deadline:
        time.sleep(start.get("interval", 2))
        out = api.post("device/poll", {"deviceCode": start["deviceCode"]}, auth=False)
        if out["status"] == "approved":
            cfg.token = out["token"]
            cfg.web_base_url = out["setup"]["config"].get("webBaseUrl")
            cfg.brand_id = out["setup"]["config"].get("brandId")
            print(f"Approved. Saved {save_config(cfg)}.")
            return 0
        if out["status"] in ("denied", "expired", "collected"):
            print(f"Sign-in {out['status']}.", file=sys.stderr)
            return 1
    print("Timed out.", file=sys.stderr)
    return 1


# ---------------------------------------------------------------------------- doctor
def cmd_doctor(a) -> int:
    from .check import chromium_available

    ok = True

    def row(name: str, good: bool, detail: str) -> None:
        nonlocal ok
        ok = ok and good
        print(f"[{'ok' if good else 'FAIL'}] {name}: {detail}")

    row("python", sys.version_info >= (3, 11), platform.python_version())
    row("ffmpeg", bool(shutil.which("ffmpeg")), shutil.which("ffmpeg") or "install ffmpeg")
    row("chromium", chromium_available(), "found" if chromium_available() else "run: python -m playwright install chromium")
    cfg = load_config()
    row("config", bool(cfg.token), f"{config_path()} {describe(cfg)}")
    if cfg.token:
        try:
            me = Api(cfg).get("me")
            row("server", True, f"{cfg.api_url} as {me['email']}")
        except ApiError as exc:
            row("server", False, str(exc))
    return 0 if ok else 1


# ---------------------------------------------------------------------------- check / call / run
def cmd_check(a) -> int:
    from .check import format_check, run_check

    res = run_check(Path(a.repo).resolve(), a.kind, Path(a.env_file) if a.env_file else None)
    print(format_check(res))
    return 0 if res["overall"] != "stop" else 2


def _tool_dispatch():
    from .tools import Toolbox

    box = Toolbox()

    async def call(name: str, args: dict):
        snake = {
            "film_guide": lambda: box.film_guide(args.get("topic"), args.get("repoDir")),
            "film_app_notes": lambda: box.film_app_notes(args.get("appKey"), args.get("repoDir")),
            "film_app_note_save": lambda: box.film_app_note_save(args["appKey"], args["body"], args.get("keep", "repo"), args.get("repoDir")),
            "film_check": lambda: box.film_check(args.get("repoDir"), args.get("kind", "web"), args.get("envFile"), args.get("offline", False)),
            "film_status": lambda: box.film_status(args["state"], args.get("reason"), args.get("note"), args.get("requestId"), args.get("agent"), args.get("repoDir")),
            "film_features": lambda: box.film_features(args.get("without"), args.get("search"), args.get("limit", 10), args.get("brandId"), args.get("repoDir")),
            "film_add_feature": lambda: box.film_add_feature(args["title"], args.get("description", ""), args.get("routes"), args.get("brandId")),
            "film_docs": lambda: box.film_docs(args.get("sourceId"), args.get("brandId")),
            "film_embed_docs": lambda: box.film_embed_docs(args.get("format"), args.get("sourceId"), args.get("brandId")),
            "film_changes": lambda: box.film_changes(args["filmId"]),
            "film_still_accurate": lambda: box.film_still_accurate(args["filmId"], args["reason"], args.get("checkedAt")),
            "film_comments": lambda: box.film_comments(args["filmId"], args.get("includeResolved", False)),
            "film_comments_watch": lambda: box.film_comments_watch(args["filmId"], args.get("cursor"), args.get("waitSeconds", 25), args.get("agent")),
            "film_comment_reply": lambda: box.film_comment_reply(args["filmId"], args["commentId"], args["body"], args.get("resolve", False), args.get("agent")),
            "film_share": lambda: box.film_share(args["filmId"], args.get("publish", False)),
            "film_start": lambda: box.film_start(args),
            "film_beat": lambda: box.film_beat(args),
            "film_fill": lambda: box.film_fill(args["replacements"], args.get("wholeWords", True)),
            "film_view": lambda: box.film_view(args.get("do")),
            "film_discard_beat": lambda: box.film_discard_beat(args.get("beat")),
            "film_worktree": lambda: box.film_worktree(args["ref"], args.get("repoDir")),
            "film_temp_file": lambda: box.film_temp_file(args["path"]),
            "film_review": lambda: box.film_review(),
            "film_upload": lambda: box.film_upload(args["confirm"], args.get("waitSeconds", 240)),
            "film_finish": lambda: box.film_finish(),
            "film_postable": lambda: box.film_postable(args.get("brandId")),
            "film_plan_posts": lambda: box.film_plan_posts(args["posts"], args.get("schedule", False), args.get("agent")),
            "film_runners": lambda: box.film_runners(),
            "film_record_on_runner": lambda: box.film_record_on_runner(
                args.get("featureIds"), args.get("docsSectionIds"), args.get("filmId"), args.get("runnerId"),
                args.get("agent"), args.get("repo"), args.get("instructions")),
            "film_runner_job": lambda: box.film_runner_job(args.get("jobId")),
            "film_stop_runner_job": lambda: box.film_stop_runner_job(args["jobId"]),
            "film_whoami": lambda: box.film_whoami(),
        }
        if name not in snake:
            raise SystemExit(f"Unknown tool {name}. Tools: {', '.join(snake)}")
        return await snake[name]()

    return box, call


def cmd_call(a) -> int:
    from .tools import ToolFailure

    args = json.loads(a.json) if a.json else {}
    _, call = _tool_dispatch()
    try:
        text, _ = asyncio.run(call(a.tool, args))
    except ToolFailure as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(text)
    return 0


def cmd_run(a) -> int:
    """Run a plan: {"calls": [{"tool": "film_start", "args": {...}}, ...]}. Review and upload are added if missing."""
    from .tools import ToolFailure

    plan = json.loads(Path(a.plan).read_text())
    calls = plan["calls"] if isinstance(plan, dict) else plan
    box, call = _tool_dispatch()

    async def go() -> int:
        try:
            for i, c in enumerate(calls, 1):
                name, args = c["tool"], c.get("args") or {}
                if name in ("film_upload", "film_finish"):
                    continue
                text, _ = await call(name, args)
                print(f"[{i}/{len(calls)}] {name}\n{text}\n")
            names = [c["tool"] for c in calls]
            if "film_review" not in names:
                text, _ = await call("film_review", {})
                print(f"film_review\n{text}\n")
            r = box.sm.last_review
            if not r or r["blocking"]:
                print("The review blocked the upload.", file=sys.stderr)
                return 2
            if a.no_upload:
                print(f"Review page: {r['page']} (not uploaded: --no-upload)")
                return 0
            if not a.yes:
                typed = input(f"Type the confirmation code {r['code']} to upload: ").strip()
                if typed != r["code"]:
                    print("Not uploaded.")
                    return 1
            text, _ = await call("film_upload", {"confirm": r["code"], "waitSeconds": a.wait})
            print(f"film_upload\n{text}\n")
            return 0
        except ToolFailure as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        finally:
            text, _ = await call("film_finish", {})
            print(f"film_finish\n{text}")

    return asyncio.run(go())


# ---------------------------------------------------------------------------- comments
def cmd_watch_comments(a) -> int:
    api = Api()
    cursor = None
    deadline = time.time() + a.hours * 3600
    print(f"Watching comments on {a.film_id} (Ctrl+C to stop).", flush=True)
    while time.time() < deadline:
        try:
            params = {"waitSeconds": 25, "agent": a.agent}
            if cursor:
                params["cursor"] = cursor
            out = api.get(f"films/{a.film_id}/comments/watch", params=params, timeout=40)
        except ApiError as exc:
            print(f"error: {exc}", file=sys.stderr, flush=True)
            time.sleep(10)
            continue
        if cursor is not None:
            for c in out["comments"]:
                print(json.dumps({"id": c["id"], "t": c["t"], "line": c["line"], "author": c["author"], "body": c["body"]}), flush=True)
        cursor = out["cursor"]
    return 0


# ---------------------------------------------------------------------------- runner
DEFAULT_AGENT_CMDS = {
    "claude": ["claude", "-p", "{prompt}", "--allowedTools", "mcp__product-film-ai", "Bash", "Read", "Write", "Edit"],
    "codex": ["codex", "exec", "{prompt}"],
    "copilot": ["copilot", "-p", "{prompt}", "--allow-all-tools"],
}


def cmd_runner(a) -> int:
    api = Api()
    agents = [n for n in DEFAULT_AGENT_CMDS if shutil.which(DEFAULT_AGENT_CMDS[n][0])]
    if a.agent_cmd:
        agents = ["custom"] + agents
    repo = str(Path(a.repo).resolve())
    r = api.post("runners", {"name": a.name or socket.gethostname().split(".")[0], "agents": agents, "repos": [repo]})
    print(f"Runner {r['name']} [{r['id']}] online. Agents: {agents or 'none found'}. Repo: {repo}", flush=True)
    while True:
        try:
            hb = api.post(f"runners/{r['id']}/heartbeat", {"agents": agents, "repos": [repo]})
        except ApiError as exc:
            print(f"heartbeat failed: {exc}", file=sys.stderr, flush=True)
            time.sleep(15)
            continue
        job = hb.get("job")
        if not job:
            if a.once:
                return 0
            time.sleep(a.interval)
            continue
        print(f"Job {job['id']}: recording with {job['agent']}", flush=True)
        template = shlex.split(a.agent_cmd) if a.agent_cmd else DEFAULT_AGENT_CMDS.get(job["agent"])
        if not template:
            api.patch(f"runner-jobs/{job['id']}", {"status": "failed", "error": f"No command for agent {job['agent']}"})
            continue
        argv = [part.replace("{prompt}", job["prompt"]) for part in template]
        env = {**os.environ, "PFA_TOKEN": hb.get("token") or api.cfg.token or "", "PFA_API_URL": api.cfg.api_base_url}
        api.patch(f"runner-jobs/{job['id']}", {"status": "running", "step": f"{job['agent']} is recording"})
        try:
            proc = subprocess.run(argv, cwd=job.get("repo") or repo, env=env, capture_output=True, text=True, timeout=a.timeout)
            ok = proc.returncode == 0
            err = "" if ok else (proc.stderr or proc.stdout)[-3000:]
        except subprocess.TimeoutExpired:
            ok, err = False, f"The agent did not finish within {a.timeout}s."
        except OSError as exc:
            ok, err = False, str(exc)
        api.patch(f"runner-jobs/{job['id']}", {"status": "succeeded" if ok else "failed", "step": "done" if ok else "failed", "error": err})
        print(f"Job {job['id']}: {'succeeded' if ok else 'failed'}", flush=True)
        if a.once:
            return 0 if ok else 1


# ---------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pfa", description="product-film-ai: product films your coding agent records.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="Run the MCP server on stdio.")
    s = sub.add_parser("install", help="Save a token and add the MCP server to your coding agents.")
    s.add_argument("--token")
    s.add_argument("--api-url")
    s.add_argument("--brand")
    s.add_argument("--client", action="append", choices=["claude", "vscode", "cursor", "codex", "none"])
    s.add_argument("--project", help="Write project-level config (.vscode/mcp.json, .cursor/mcp.json) in this folder.")
    s.add_argument("--print", action="store_true", help="Only print the setup for each client.")
    s.add_argument("--no-browser", action="store_true")
    s = sub.add_parser("login", help="Sign this machine in with a code you approve.")
    s.add_argument("--api-url")
    s.add_argument("--no-browser", action="store_true")
    sub.add_parser("doctor", help="Check tools, token and server.")
    s = sub.add_parser("check", help="Safety checklist for a repo.")
    s.add_argument("--repo", default=".")
    s.add_argument("--kind", default="web", choices=["web", "terminal"])
    s.add_argument("--env-file")
    s = sub.add_parser("run", help="Run a plan of tool calls without an agent.")
    s.add_argument("plan")
    s.add_argument("--yes", action="store_true", help="Upload a clean take without asking.")
    s.add_argument("--no-upload", action="store_true")
    s.add_argument("--wait", type=int, default=300)
    s = sub.add_parser("call", help="Call one tool and print the answer.")
    s.add_argument("tool")
    s.add_argument("json", nargs="?")
    s = sub.add_parser("watch-comments", help="Print new team comments on a film.")
    s.add_argument("film_id")
    s.add_argument("--hours", type=float, default=2.0)
    s.add_argument("--agent", default="coding agent")
    s = sub.add_parser("runner", help="Record films on request with this machine's coding agent.")
    s.add_argument("--repo", default=".")
    s.add_argument("--name")
    s.add_argument("--agent-cmd", help="Command template, e.g. 'claude -p {prompt}'.")
    s.add_argument("--interval", type=int, default=10)
    s.add_argument("--timeout", type=int, default=3600)
    s.add_argument("--once", action="store_true")
    sub.add_parser("skill", help="Print the agent instructions.")
    sub.add_parser("version")
    a = p.parse_args(argv)

    if a.cmd == "serve":
        from .mcp_server import main as serve

        serve()
        return 0
    if a.cmd == "skill":
        from .guide import TOPICS

        print("\n".join(TOPICS.values()))
        return 0
    if a.cmd == "version":
        print(__version__)
        return 0
    return {
        "install": cmd_install, "login": cmd_login, "doctor": cmd_doctor, "check": cmd_check, "run": cmd_run,
        "call": cmd_call, "watch-comments": cmd_watch_comments, "runner": cmd_runner,
    }[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
