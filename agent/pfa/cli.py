"""``pfa``: the product-film-ai command line.

    pfa serve                     run the MCP server on stdio (what coding agents launch)
    pfa install [--token T]       save the token and add the MCP server to your coding agents
    pfa install-browser           download Chromium for the web recorder (Playwright's build)
    pfa login                     sign this machine in with a code you approve in the browser
    pfa doctor                    check ffmpeg, Chromium, the token and the server
    pfa check                     the safety checklist for the current repo
    pfa tools [tool]              the film tools and their arguments (for agents without MCP)
    pfa call <tool> [json|-]      call one tool; the recording stays open between calls
    pfa daemon status|stop        the background process behind `pfa call`
    pfa run plan.json [--yes]     run a list of tool calls without an agent (CI, scripted re-records)
    pfa watch-comments <filmId>   print new team comments as they arrive (2 h max)
    pfa runner                    record films on request with this machine's coding agent
    pfa skill | version

The web app's pages (films, studio, docs, planner, runners, brand, settings) are commands too:
see ``webcli.py`` and docs/terminal.md.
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
from .api import Api, ApiError, NotConfigured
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
            raise SystemExit(f"{path} is not valid JSON; not touching it. Add the server by hand (see `pfa install --print`).") from None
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
        subprocess.run([exe, "mcp", "remove", SERVER_NAME, "--scope", "user"], capture_output=True, check=False)
        res = subprocess.run([exe, "mcp", "add", SERVER_NAME, "--scope", "user", "--", *cmd], capture_output=True, text=True,
                             check=False)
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
    print('Cursor, ~/.cursor/mcp.json:\n  {"mcpServers": {"product-film-ai": {"command": ' + json.dumps(cmd[0]) + ', "args": '
          + json.dumps(cmd[1:]) + "}}}")
    print(f"Codex, ~/.codex/config.toml:\n  [mcp_servers.product-film-ai]\n  command = {json.dumps(cmd[0])}\n  args = {json.dumps(cmd[1:])}")
    print("\nNo MCP? The same tools run from a shell: `pfa tools`, then `pfa call <tool> '<json>'`.")


def cmd_install(a) -> int:
    cfg = load_config()
    if a.token:
        cfg.token = a.token
    if a.api_url:
        cfg.api_base_url = a.api_url
    if a.brand:
        cfg.brand_id = a.brand
    try:
        try:
            me = Api(cfg).get("me")
        except NotConfigured:
            # Only a server with local mode off asks for a token.
            print("This server asks for a token. Signing in with a code you approve in the browser...")
            if cmd_login(a) != 0:
                return 1
            cfg = load_config()
            me = Api(cfg).get("me")
        print(f"Connected to {cfg.api_url} ({me['workspace']['name']}).")
        if not cfg.brand_id and me.get("brands"):
            cfg.brand_id = str(me["brands"][0]["id"])
        if not cfg.web_base_url and me.get("webUrl"):
            cfg.web_base_url = me["webUrl"]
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


def cmd_install_browser(a) -> int:
    """Chromium for the web recorder, installed with the Python that runs `pfa` (pipx venvs included)."""
    return subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=False).returncode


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
        except Exception:  # noqa: BLE001, S110 - no browser on this machine: the URL is printed above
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
    as_json = getattr(a, "json", False)
    rows: list[dict] = []

    def row(name: str, good: bool, detail: str, required: bool = True) -> None:
        nonlocal ok
        ok = ok and (good or not required)
        rows.append({"check": name, "ok": good, "required": required, "detail": detail})
        if not as_json:
            print(f"[{'ok' if good else 'FAIL' if required else 'info'}] {name}: {detail}")

    row("python", sys.version_info >= (3, 11), platform.python_version())
    row("ffmpeg", bool(shutil.which("ffmpeg")), shutil.which("ffmpeg") or "install ffmpeg")
    row("chromium", chromium_available(), "found" if chromium_available() else "run: pfa install-browser")
    cfg = load_config()
    row("config", True, f"{config_path()} {describe(cfg)}", required=False)
    try:
        me = Api(cfg).get("me")
        mode = "local mode, no token needed" if me.get("localMode") else f"as {me['email']}"
        row("server", True, f"{cfg.api_url} ({mode})")
    except ApiError as exc:
        row("server", False, str(exc))
    agents = [n for n in ("claude", "codex", "copilot") if shutil.which(n)]
    row("coding agents (runner)", bool(agents), ", ".join(agents) or "none on the PATH (only needed for `pfa runner`)", required=False)
    if as_json:
        print(json.dumps({"ok": ok, "checks": rows}, indent=2))
    return 0 if ok else 1


# ---------------------------------------------------------------------------- check / tools / call / run
def cmd_check(a) -> int:
    from .check import format_check, run_check

    res = run_check(Path(a.repo).resolve(), a.kind, Path(a.env_file) if a.env_file else None)
    print(format_check(res))
    return 0 if res["overall"] != "stop" else 2


def _schema(tool) -> dict:
    """A tool's JSON schema (``input_schema`` in MCP SDK 2, ``inputSchema`` before)."""
    return getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None) or {}


def _signature(tool) -> str:
    schema = _schema(tool)
    required = set(schema.get("required") or [])
    args = [p if p in required else f"{p}?" for p in schema.get("properties") or {}]
    return f"{tool.name}({', '.join(args)})"


def cmd_tools(a) -> int:
    from . import mcp_server

    tools = asyncio.run(mcp_server.server.list_tools())
    if a.tool:
        t = next((t for t in tools if t.name == a.tool), None)
        if not t:
            print(f"No tool {a.tool!r}. Tools: {', '.join(t.name for t in tools)}", file=sys.stderr)
            return 1
        if getattr(a, "json", False):
            print(json.dumps({"name": t.name, "description": t.description, "input_schema": _schema(t)}, indent=2))
            return 0
        print(f"{_signature(t)}\n\n{t.description}\n\nArguments (JSON schema):")
        print(json.dumps(_schema(t), indent=2))
        return 0
    if getattr(a, "json", False):
        print(json.dumps([{"name": t.name, "description": t.description, "input_schema": _schema(t)} for t in tools], indent=2))
        return 0
    print("product-film-ai tools. Call one with: pfa call <tool> '<json args>'  (pfa tools <tool> shows its arguments)\n")
    for t in tools:
        desc = (t.description or "").split(". ")[0].rstrip(".")
        print(f"{_signature(t)}\n    {desc}.")
    print("\nThe recording stays open between calls (a background daemon holds it); pictures are saved to files.")
    return 0


def _read_args(raw: str | None) -> dict:
    if not raw:
        return {}
    text = sys.stdin.read() if raw == "-" else raw
    try:
        args = json.loads(text)
    except ValueError as exc:
        raise SystemExit(f"The arguments are not valid JSON: {exc}") from None
    if not isinstance(args, dict):
        raise SystemExit("The arguments must be a JSON object, e.g. '{\"topic\": \"web\"}'.")
    return args


def _print_result(ok: bool, text: str, images: list[str]) -> int:
    print(text, file=sys.stdout if ok else sys.stderr)
    for p in images:
        print(f"Picture of the screen: {p}")
    return 0 if ok else 1


def cmd_call(a) -> int:
    args = _read_args(a.args_json)
    if a.no_daemon:
        from . import daemon, mcp_server

        ok, text, images = asyncio.run(mcp_server.call(a.tool, args))
        return _print_result(ok, text, daemon.save_images(a.tool, images))
    from .daemon import DaemonError
    from .daemon import call as daemon_call

    try:
        out = daemon_call(a.tool, args)
    except (DaemonError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return _print_result(bool(out.get("ok")), out.get("text", ""), out.get("images") or [])


def cmd_daemon(a) -> int:
    from . import daemon

    if a.action == "run":
        asyncio.run(daemon.serve(a.identity or daemon.identity()))
        return 0
    if a.action == "stop":
        n = daemon.stop_all() if a.all else int(daemon.stop())
        print(f"Stopped {n} daemon(s)." if n else "No pfa daemon was running.")
        return 0
    print(daemon.status())
    return 0


def cmd_run(a) -> int:
    """Run a plan: {"calls": [{"tool": "film_start", "args": {...}}, ...]}. Review and upload are added if missing."""
    from . import mcp_server

    plan = json.loads(Path(a.plan).read_text())
    calls = plan["calls"] if isinstance(plan, dict) else plan

    async def call(name: str, args: dict) -> str:
        ok, text, _ = await mcp_server.call(name, args)
        if not ok:
            raise RuntimeError(f"{name}: {text}")
        return text

    async def go() -> int:
        try:
            for i, c in enumerate(calls, 1):
                name, args = c["tool"], c.get("args") or {}
                if name in ("film_upload", "film_finish"):
                    continue
                print(f"[{i}/{len(calls)}] {name}\n{await call(name, args)}\n")
            if "film_review" not in [c["tool"] for c in calls]:
                print(f"film_review\n{await call('film_review', {})}\n")
            r = mcp_server.box.sm.last_review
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
            print(f"film_upload\n{await call('film_upload', {'confirm': r['code'], 'waitSeconds': a.wait})}\n")
            return 0
        except RuntimeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        finally:
            _, text, _ = await mcp_server.call("film_finish", {})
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
def cmd_runner(a) -> int:
    from .runner import Runner

    runner = Runner(Api(), [Path(r) for r in (a.repo or ["."])], name=a.name, agent_cmd=a.agent_cmd,
                    interval=a.interval, timeout=a.timeout, once=a.once)
    try:
        return runner.run()
    except ApiError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nRunner stopped.")
        return 130


# ---------------------------------------------------------------------------- main
EPILOG = """\
the web app, from the terminal:
  whoami · open · styles · films · comments · booth · record · activity · prompts · prompt
  features · docs · posts · runners · jobs · brand · team · tokens · ci

  pfa films                          every film;  pfa films show <film>  the studio view
  pfa films edit <film> --say b2="…" --style voice=en-GB-SoniaNeural --watch
  pfa record --feature <id> --run claude    make the Record prompt and start Claude Code with it

Every web command takes --json (the API's answer) and --plain (no colour). Output is in Super mode
(the web app's colours) on a terminal; PFA_STYLE=super|plain|json sets it for every command.
`pfa <command> -h` shows a command's options."""


def main(argv: list[str] | None = None) -> int:
    from . import webcli

    common = webcli.common_options()
    p = argparse.ArgumentParser(prog="pfa", description="product-film-ai: product films your coding agent records.",
                                parents=[common], epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"pfa {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="<command>")
    flags = webcli.output_options()  # --json/--plain after any command (install keeps its own --brand)
    sub.add_parser("serve", parents=[flags], help="Run the MCP server on stdio.")
    s = sub.add_parser("install", parents=[flags], help="Save a token and add the MCP server to your coding agents.")
    s.add_argument("--token")
    s.add_argument("--api-url")
    s.add_argument("--brand")
    s.add_argument("--client", action="append", choices=["claude", "vscode", "cursor", "codex", "none"])
    s.add_argument("--project", help="Write project-level config (.vscode/mcp.json, .cursor/mcp.json) in this folder.")
    s.add_argument("--print", action="store_true", help="Only print the setup for each client.")
    s.add_argument("--no-browser", action="store_true")
    sub.add_parser("install-browser", parents=[flags], help="Download Chromium for the web recorder.")
    s = sub.add_parser("login", parents=[flags], help="Sign this machine in with a code you approve.")
    s.add_argument("--api-url")
    s.add_argument("--no-browser", action="store_true")
    sub.add_parser("doctor", parents=[flags], help="Check tools, token and server.")
    s = sub.add_parser("check", parents=[flags], help="Safety checklist for a repo.")
    s.add_argument("--repo", default=".")
    s.add_argument("--kind", default="web", choices=["web", "electron", "terminal"])
    s.add_argument("--env-file")
    s = sub.add_parser("tools", parents=[flags], help="List the film tools (or one tool's arguments).")
    s.add_argument("tool", nargs="?")
    s = sub.add_parser("call", parents=[flags], help="Call one tool and print the answer (the recording stays open between calls).")
    s.add_argument("tool")
    s.add_argument("args_json", metavar="json", nargs="?", help="The arguments as a JSON object, or - to read them from stdin.")
    s.add_argument("--no-daemon", action="store_true", help="Run in this process (nothing stays open afterwards).")
    s = sub.add_parser("daemon", parents=[flags], help="The background process behind `pfa call`.")
    s.add_argument("action", choices=["status", "stop", "run"])
    s.add_argument("--all", action="store_true", help="stop: every pfa daemon on this machine.")
    s.add_argument("--identity", help=argparse.SUPPRESS)
    s = sub.add_parser("run", parents=[flags], help="Run a plan of tool calls without an agent.")
    s.add_argument("plan")
    s.add_argument("--yes", action="store_true", help="Upload a clean take without asking.")
    s.add_argument("--no-upload", action="store_true")
    s.add_argument("--wait", type=int, default=300)
    s = sub.add_parser("watch-comments", parents=[flags], help="Print new team comments on a film.")
    s.add_argument("film_id")
    s.add_argument("--hours", type=float, default=2.0)
    s.add_argument("--agent", default="coding agent")
    s = sub.add_parser("runner", parents=[flags], help="Record films on request with this machine's coding agent.")
    s.add_argument("--repo", action="append", help="A checkout to record in (repeat for several). Default: this folder.")
    s.add_argument("--name")
    s.add_argument("--agent-cmd", help="Command template, e.g. 'claude -p {prompt}'.")
    s.add_argument("--interval", type=int, default=10)
    s.add_argument("--timeout", type=int, default=3600)
    s.add_argument("--once", action="store_true", help="Check in once, run at most one job, then exit.")
    sub.add_parser("skill", parents=[flags], help="Print the agent instructions.")
    sub.add_parser("version", parents=[flags], help="Print the version.")
    webcli.register(sub, common)
    a = p.parse_args(webcli.normalize_argv(list(sys.argv[1:] if argv is None else argv)))

    if getattr(a, "func", None):
        return webcli.run(a)
    from . import term

    term.configure(json_out=getattr(a, "json", False), plain=getattr(a, "plain", False))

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
        "install": cmd_install, "install-browser": cmd_install_browser, "login": cmd_login, "doctor": cmd_doctor,
        "check": cmd_check, "tools": cmd_tools,
        "call": cmd_call, "daemon": cmd_daemon, "run": cmd_run, "watch-comments": cmd_watch_comments, "runner": cmd_runner,
    }[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
