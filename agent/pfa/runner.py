"""``pfa runner``: record films on request with this machine's coding agent, nobody at the keyboard.

The runner registers with the server and checks in every few seconds. When a Record request
is queued for it (from the web app, ``film_record_on_runner``, an out-of-date film's
auto-refresh or a merged pull request) it runs the coding agent unattended in the repo, with
the request's prompt and a capture token scoped to the brand. It streams the agent's output
(secrets redacted) so the team can follow along, stops the agent when someone presses Stop,
and reports how the job ended; the server decides whether that was a film, a skip or a failure.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import gitutil
from .api import Api, ApiError
from .config import Config, save_config
from .secrets import SecretScanner, redact

# {prompt} is replaced with the job's prompt. Claude also gets an MCP config with the job's token.
DEFAULT_AGENT_CMDS: dict[str, list[str]] = {
    "claude": ["claude", "-p", "{prompt}", "--allowedTools", "mcp__product-film-ai", "Bash", "Read", "Write", "Edit",
               "Glob", "Grep", "--output-format", "stream-json", "--verbose"],
    "codex": ["codex", "exec", "--full-auto", "{prompt}"],
    "copilot": ["copilot", "-p", "{prompt}", "--allow-all-tools"],
}

STEP_FOR_TOOL = {
    "film_guide": "Reading the guide",
    "film_app_notes": "Reading how to start the app",
    "film_check": "Running the safety check",
    "film_changes": "Checking what changed",
    "film_still_accurate": "Still accurate: no new take",
    "film_status": "Reporting to the team",
    "film_start": "Recording",
    "film_beat": "Recording",
    "film_view": "Recording",
    "film_review": "Reviewing the take",
    "film_upload": "Uploading and rendering",
    "film_finish": "Cleaning up",
    "film_app_note_save": "Saving how it started the app",
}
_TOOL = re.compile(r"\bfilm_[a-z_]+\b")
FLUSH_SECONDS = 3.0
BUSY_HEARTBEAT_SECONDS = 30.0


def format_agent_line(line: str) -> str | None:
    """A readable line from the agent's output; Claude's stream-json events become short summaries."""
    s = line.strip()
    if not s:
        return None
    if not s.startswith("{"):
        return line.rstrip("\n")
    try:
        ev = json.loads(s)
    except ValueError:
        return line.rstrip("\n")
    kind = ev.get("type")
    if kind == "assistant":
        out = []
        for c in (ev.get("message") or {}).get("content") or []:
            if c.get("type") == "text" and (c.get("text") or "").strip():
                out.append(c["text"].strip())
            elif c.get("type") == "tool_use":
                name = str(c.get("name", "")).replace("mcp__product-film-ai__", "")
                out.append(f"→ {name} {json.dumps(c.get('input') or {}, ensure_ascii=False)[:200]}")
        return "\n".join(out) or None
    if kind == "user":
        for c in (ev.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_result":
                body = c.get("content")
                if not isinstance(body, str):
                    body = " ".join(x.get("text", "") for x in body or [] if isinstance(x, dict))
                body = " ".join(body.split())[:300]
                return f"  ← {'error: ' if c.get('is_error') else ''}{body}" if body else None
        return None
    if kind == "result":
        return f"Result ({ev.get('subtype', 'done')}): {str(ev.get('result') or '')[:600]}"
    if kind == "system" and ev.get("subtype") == "init":
        return f"Agent started ({ev.get('model', 'default model')})"
    return None


def step_for(text: str, current: str) -> str:
    tools = _TOOL.findall(text)
    for name in reversed(tools):
        if name in STEP_FOR_TOOL:
            return STEP_FOR_TOOL[name]
    return current


def available_agents(agent_cmd: str | None) -> list[str]:
    agents = [n for n, cmd in DEFAULT_AGENT_CMDS.items() if shutil.which(cmd[0])]
    return (["custom"] + agents) if agent_cmd else agents


class JobRun:
    """One job: the agent's process, its output and the reports to the server."""

    def __init__(self, runner: Runner, job: dict, token: str | None):
        self.runner = runner
        self.api = runner.api
        self.job = job
        # The request's capture token (scoped to its brand); the runner's own login if the server sent none.
        self.token = token or runner.api.cfg.token
        self.lines: list[str] = []
        self.pending: list[str] = []
        self.lock = threading.Lock()
        self.step = "Starting the coding agent"
        self.proc: subprocess.Popen | None = None
        self.cancelled = False
        self.home: Path | None = None

    # ----------------------------------------------------------------- setup
    def repo(self) -> Path:
        want = (self.job.get("repo") or "").strip()
        if not want:
            return self.runner.repos[0]
        for r in self.runner.repos:
            if Path(want).expanduser().resolve() == r:
                return r
        raise RuntimeError(f"This runner does not have the repo {want}. Its repos: {', '.join(map(str, self.runner.repos))}")

    def argv(self, prompt: str) -> list[str]:
        """The agent's command line: the job's agent if installed, else the runner's --agent-cmd."""
        agent = self.job["agent"]
        builtin = agent in DEFAULT_AGENT_CMDS and shutil.which(DEFAULT_AGENT_CMDS[agent][0])
        if agent != "custom" and builtin:
            template = list(DEFAULT_AGENT_CMDS[agent])
        elif self.runner.agent_cmd:
            template = shlex.split(self.runner.agent_cmd)
        else:
            raise RuntimeError(f"No command for the agent {agent!r} on this runner: install it, or start the runner with --agent-cmd.")
        argv = [part.replace("{prompt}", prompt) for part in template]
        if not any("{prompt}" in p for p in template):
            argv.append(prompt)
        if template[0] == "claude" and template == DEFAULT_AGENT_CMDS["claude"]:
            argv += ["--mcp-config", str(self._claude_mcp_config()), "--strict-mcp-config"]
        return argv

    def _claude_mcp_config(self) -> Path:
        """The job's own MCP server entry, so Claude uses the job's token (kept out of argv and ps)."""
        assert self.home is not None
        path = self.home / "mcp.json"
        cfg = {"mcpServers": {"product-film-ai": {"command": sys.executable, "args": ["-m", "pfa", "serve"],
                                                  "env": self.env_for_tools()}}}
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(cfg, fh)
        return path

    def env_for_tools(self) -> dict[str, str]:
        """What the agent (and the tools it starts) runs with: the job's own pfa home, token and request."""
        assert self.home is not None
        bin_dir = str(Path(sys.executable).parent)  # where `pfa` lives, for the shell route
        env = {"PFA_HOME": str(self.home), "PFA_API_URL": self.api.cfg.api_url, "PFA_REQUEST_ID": self.job.get("request") or "",
               "PFA_RUNNER_JOB": self.job["id"], "PATH": bin_dir + os.pathsep + os.environ.get("PATH", "")}
        if self.token:
            env["PFA_TOKEN"] = self.token
        if self.api.cfg.web_base_url:
            env["PFA_WEB_URL"] = self.api.cfg.web_base_url
        return env

    def _stop_daemon(self) -> None:
        """Stop the job's shell-route daemon (it would otherwise idle on with the job's token)."""
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run([sys.executable, "-m", "pfa", "daemon", "stop"], env={**os.environ, **self.env_for_tools()},
                           capture_output=True, timeout=30, check=False)

    # ----------------------------------------------------------------- io
    def _reader(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        for raw in self.proc.stdout:
            text = format_agent_line(raw)
            if not text:
                continue
            print(text, flush=True)
            with self.lock:
                self.lines.append(text)
                self.pending.append(text)
                self.step = step_for(text, self.step)

    def _flush(self, scanner: SecretScanner) -> None:
        with self.lock:
            # The server refuses a NUL character (it cannot store one), which would lose the whole chunk.
            chunk, self.pending = "\n".join(self.pending).replace("\x00", ""), []
            step = self.step
        body: dict = {"step": step}
        if chunk:
            body["logAppend"] = redact(chunk, scanner) + "\n"
        try:
            self.api.patch(f"runner-jobs/{self.job['id']}", body)
        except ApiError as exc:
            if exc.status == 409:
                self.cancelled = True
            else:
                print(f"(could not report progress: {exc})", file=sys.stderr, flush=True)

    def _stop_agent(self) -> None:
        p = self.proc
        if not p or p.poll() is not None:
            return
        with contextlib.suppress(ProcessLookupError, PermissionError):
            if os.name != "nt":
                os.killpg(p.pid, signal.SIGTERM)
            else:
                p.terminate()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                if os.name != "nt":
                    os.killpg(p.pid, signal.SIGKILL)
                else:
                    p.kill()

    # ----------------------------------------------------------------- run
    def run(self) -> dict:
        job_id = self.job["id"]
        print(f"Job {job_id}: recording with {self.job['agent']}", flush=True)
        self.home = Path(tempfile.mkdtemp(prefix="pfa-job-"))
        try:
            repo = self.repo()
            save_config(Config(token=self.token, api_base_url=self.api.cfg.api_base_url, web_base_url=self.api.cfg.web_base_url),
                        home=self.home)
            argv = self.argv(self.job.get("prompt") or "")
        except (RuntimeError, OSError) as exc:
            shutil.rmtree(self.home, ignore_errors=True)
            return self._report(False, str(exc))
        scanner = SecretScanner.for_repo(repo)
        try:
            self.api.patch(f"runner-jobs/{job_id}", {"step": self.step})
        except ApiError as exc:
            shutil.rmtree(self.home, ignore_errors=True)
            if exc.status == 409:
                print(f"Job {job_id}: stopped from the web app before it started.", flush=True)
                return {"status": "cancelled"}
            raise
        kwargs: dict = {"start_new_session": True} if os.name != "nt" else {}
        error = ""
        try:
            self.proc = subprocess.Popen(argv, cwd=str(repo), env={**os.environ, **self.env_for_tools()},
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1, **kwargs)
        except OSError as exc:
            shutil.rmtree(self.home, ignore_errors=True)
            return self._report(False, f"Could not start {argv[0]}: {exc}")
        reader = threading.Thread(target=self._reader, daemon=True)
        reader.start()
        started = last_flush = last_beat = time.monotonic()
        try:
            while self.proc.poll() is None:
                time.sleep(0.5)
                now = time.monotonic()
                if now - last_flush >= FLUSH_SECONDS:
                    self._flush(scanner)
                    last_flush = now
                if self.cancelled:
                    print(f"Job {job_id}: stopped from the web app.", flush=True)
                    self._stop_agent()
                    break
                if now - last_beat >= BUSY_HEARTBEAT_SECONDS:
                    with contextlib.suppress(ApiError):
                        self.runner.heartbeat(busy=True)
                    last_beat = now
                if now - started > self.runner.timeout:
                    error = f"The agent did not finish within {self.runner.timeout}s."
                    self._stop_agent()
                    break
        except KeyboardInterrupt:
            self._stop_agent()
            reader.join(timeout=5)
            self._flush(scanner)
            self._report(False, "The runner was stopped while the agent was recording.")
            raise
        finally:
            self._stop_daemon()
            shutil.rmtree(self.home, ignore_errors=True)
        reader.join(timeout=10)
        self._flush(scanner)
        if self.cancelled:
            return {"status": "cancelled"}
        code = self.proc.returncode
        ok = code == 0 and not error
        if not ok and not error:
            tail = "\n".join(self.lines[-30:])
            error = redact(f"The agent exited with code {code}.\n{tail}", scanner)[-3000:]
        return self._report(ok, error)

    def _report(self, ok: bool, error: str = "") -> dict:
        try:
            out = self.api.patch(f"runner-jobs/{self.job['id']}", {"status": "succeeded" if ok else "failed", "error": error})
        except ApiError as exc:
            print(f"Job {self.job['id']}: could not report the outcome: {exc}", file=sys.stderr, flush=True)
            return {"status": "unknown"}
        detail = f" · {out.get('error')}" if out.get("status") in ("failed", "skipped") and out.get("error") else ""
        film = f" · {out.get('studio_url')}" if out.get("studio_url") else ""
        print(f"Job {self.job['id']}: {out.get('status')} ({out.get('step')}){film}{detail[:300]}", flush=True)
        return out


class Runner:
    def __init__(self, api: Api, repos: list[Path], name: str | None = None, agent_cmd: str | None = None,
                 interval: int = 10, timeout: int = 3600, once: bool = False):
        self.api = api
        self.repos = [r.expanduser().resolve() for r in repos] or [Path.cwd().resolve()]
        self.name = name or socket.gethostname().split(".")[0]
        self.agent_cmd = agent_cmd
        self.interval = max(2, interval)
        self.timeout = timeout
        self.once = once
        self.agents = available_agents(agent_cmd)
        self.remotes = [gitutil.remote_url(r) or "" for r in self.repos]
        self.id: str | None = None

    def _info(self) -> dict:
        return {"agents": self.agents, "repos": [str(r) for r in self.repos], "remotes": self.remotes}

    def register(self) -> dict:
        r = self.api.post("runners", {"name": self.name, **self._info()})
        self.id = r["id"]
        return r

    def heartbeat(self, busy: bool = False) -> dict:
        return self.api.post(f"runners/{self.id}/heartbeat", {**self._info(), "busy": busy})

    def run(self) -> int:
        for r in self.repos:
            if not r.is_dir():
                print(f"Not a folder: {r}", file=sys.stderr)
                return 2
        r = self.register()
        print(f"Runner {r['name']} [{r['id']}] online. Agents: {', '.join(self.agents) or 'none found'}. "
              f"Repos: {', '.join(map(str, self.repos))}", flush=True)
        if not self.agents:
            print("No coding agent found (claude, codex, copilot): install one, or pass --agent-cmd.", file=sys.stderr, flush=True)
        while True:
            try:
                hb = self.heartbeat()
            except ApiError as exc:
                print(f"Check-in failed: {exc}", file=sys.stderr, flush=True)
                if self.once:
                    return 1
                time.sleep(15)
                continue
            job = hb.get("job")
            if not job:
                if self.once:
                    return 0
                time.sleep(self.interval)
                continue
            out = JobRun(self, job, hb.get("token")).run()
            if self.once:
                return 0 if out.get("status") in ("succeeded", "skipped") else 1
