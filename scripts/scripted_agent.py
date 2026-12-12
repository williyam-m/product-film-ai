"""A stand-in coding agent for end-to-end tests of `pfa runner`: it follows a runner's prompt
with fixed steps, through the shell route (`pfa call`) an agent without MCP would use.

    pfa runner --once --agent-cmd "python scripts/scripted_agent.py {prompt}"

It films the Acme Invoices example (examples/acme-invoices): starts a demo instance on a free
port, records three beats, reviews, uploads with the confirmation code, finishes, and stops the
demo instance. A real runner uses Claude Code, Codex or the Copilot CLI instead.

It makes the two calls the prompt leaves to the agent's judgement with a fixed rule: the film
shows the app's screens, so only a change to its front end (UI_FILES) changes what it shows.
- A merged pull request: the files of the merge commit (`git show`); no front-end file means
  film_status(blocked, nothing_to_show) and no film (the job ends as skipped).
- An auto-refresh: film_changes; no changed front-end file means film_still_accurate and no take.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PASSWORD_VAR = "ACME_DEMO_PASSWORD"
UI_FILES = {f"examples/acme-invoices/{name}" for name in ("index.html", "app.js", "app.css")}


def pfa(tool: str, args: dict | None = None) -> str:
    """One tool call through the shell route; exits on a failed call, like an agent giving up."""
    res = subprocess.run(["pfa", "call", tool, json.dumps(args or {})], capture_output=True, text=True, check=False)
    print(f"$ pfa call {tool}\n{(res.stdout or res.stderr).strip()[:1200]}\n", flush=True)
    if res.returncode != 0:
        pfa_status("blocked", "other", f"{tool} failed: {res.stderr.strip()[:300]}")
        sys.exit(1)
    return res.stdout


def pfa_status(state: str, reason: str, note: str) -> None:
    subprocess.run(["pfa", "call", "film_status", json.dumps({"state": state, "reason": reason, "note": note,
                                                               "agent": "scripted-agent"})], check=False)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pr_touches_app(prompt: str) -> tuple[bool, str] | None:
    """For a merged pull request's prompt: (does the merge commit change the app, why). None: not a PR film."""
    m = re.search(r"merge commit ([0-9a-f]{4,64})\b", prompt)
    if not m:
        return None
    sha = m.group(1)
    res = subprocess.run(["git", "show", "--first-parent", "--name-only", "--format=", sha], cwd=ROOT,
                         capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return False, f"Merge commit {sha[:12]} is not in this checkout, so there is no change to film."
    files = [f for f in res.stdout.split() if f.strip()]
    if UI_FILES & set(files):
        return True, ""
    return False, f"Merge commit {sha[:12]} changes {len(files)} file(s), none of the app's screens."


def refresh_needed(film_id: str) -> tuple[bool, str]:
    """For an auto-refresh: does anything the film shows change (per film_changes)?"""
    out = json.loads(pfa("film_changes", {"filmId": film_id}))
    paths = sorted({c.get("path", "") for c in out.get("codeChanges") or []})
    if out.get("docsChanges") or UI_FILES & set(paths):
        return True, ""
    return False, f"Only {', '.join(paths) or 'nothing'} changed, and the film shows none of it."


def main() -> int:
    prompt = sys.argv[1] if len(sys.argv) > 1 else ""
    m = re.search(r"Request id: (req_[a-z0-9]+)", prompt)
    print(f"Prompt received ({len(prompt)} chars), request {m.group(1) if m else 'none'}; "
          f"unattended={'unattended' in prompt}.", flush=True)
    if "pfa_" in prompt:
        print("The prompt carries a token: a runner's prompt must not.", file=sys.stderr)
        return 1
    feature_ids = re.findall(r'"featureIds": \[([^\]]*)\]', prompt)
    film_id = re.search(r'"filmId": "(film_[a-z0-9]+)"', prompt)

    pfa("film_guide")
    pr = pr_touches_app(prompt)
    if pr is not None and not pr[0]:
        pfa_status("blocked", "nothing_to_show", pr[1])
        print(f"Nothing to film: {pr[1]}", flush=True)
        return 0
    if film_id and "may be out of date" in prompt:
        needed, why = refresh_needed(film_id.group(1))
        if not needed:
            pfa("film_still_accurate", {"filmId": film_id.group(1), "reason": why})
            return 0
    check = pfa("film_check", {"repoDir": str(ROOT), "kind": "web"})
    if "[STOP " in check:
        pfa_status("blocked", "needs_ok_on_check", "film_check reported a STOP row.")
        return 0

    env = {**os.environ, PASSWORD_VAR: os.environ.get(PASSWORD_VAR) or "demo-" + os.urandom(6).hex()}
    os.environ[PASSWORD_VAR] = env[PASSWORD_VAR]
    port = free_port()
    app = subprocess.Popen([sys.executable, str(ROOT / "examples/acme-invoices/serve.py"), "--port", str(port)], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(url, timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        start = {
            "kind": "web", "title": "Send your first invoice", "kicker": "Acme Invoices", "appName": "Acme",
            "repoDir": str(ROOT), "watchPaths": ["examples/acme-invoices"],
            "web": {"appUrl": url, "displayHost": "app.acme.test", "signIn": [
                {"action": "type", "target": {"label": "Password"}, "value": f"$env:{PASSWORD_VAR}"},
                {"action": "click", "target": {"role": "button", "name": "Sign in"}},
                {"action": "wait", "target": {"role": "heading", "name": "Invoices"}},
            ]},
        }
        if feature_ids and feature_ids[0].strip():
            start["featureIds"] = json.loads(f"[{feature_ids[0]}]")
        if film_id:
            start["filmId"] = film_id.group(1)
        pfa("film_start", start)
        pfa("film_beat", {"say": "Every invoice you send lives here, with its status at a glance.", "focus": {"role": "table"}})
        pfa("film_beat", {"say": "Open a new invoice and pick Northwind as the customer.", "do": [
            {"action": "click", "target": {"role": "button", "name": "New invoice"}},
            {"action": "select", "target": {"label": "Customer"}, "value": "Northwind Traders"}]})
        pfa("film_beat", {"say": "Send it, and Northwind gets a payment link right away.", "payoff": True, "do": [
            {"action": "type", "target": {"label": "Item 1"}, "value": "Design sprint"},
            {"action": "type", "target": {"label": "Price 1"}, "value": "2400"},
            {"action": "click", "target": {"role": "button", "name": "Send invoice"}}], "focus": {"role": "status"}})
        review = pfa("film_review")
        code = re.search(r"Confirmation code ([0-9a-f]{12})", review)
        if not code:
            pfa_status("blocked", "other", "film_review blocked the upload.")
            return 1
        out = pfa("film_upload", {"confirm": code.group(1), "waitSeconds": 300})
        pfa("film_finish")
        return 0 if "ready" in out or "Still" in out else 1
    finally:
        app.terminate()
        app.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
