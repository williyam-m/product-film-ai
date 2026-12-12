"""The shell route: ``pfa call`` for coding agents that have a shell but no MCP.

``pfa call <tool> '<json>'`` hands the call to a small local daemon that hosts the very same
tools as ``pfa serve`` (it calls the MCP server's own ``call_tool``, so arguments are checked
the same way). The recording stays open between calls exactly as it does over MCP, and the
pictures the tools answer with are saved to files the agent can open.

There is one daemon per identity (this machine's pfa home, token, server and Record request),
listening on 127.0.0.1 with a random token kept in a 0600 file. It starts on first use and
stops by itself after ``PFA_DAEMON_IDLE`` seconds (default 30 minutes) without a call, closing
any recording it still holds.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from .config import load_config, pfa_home

IDLE_SECONDS = int(os.environ.get("PFA_DAEMON_IDLE", "1800"))
MAX_LINE = 32 * 1024 * 1024
KEEP_SHOTS = 60
START_TIMEOUT_S = 30


class DaemonError(RuntimeError):
    pass


# ---------------------------------------------------------------------------- files
def identity() -> str:
    """Calls that share these settings share a daemon (and so a recording)."""
    cfg = load_config()
    raw = "|".join([str(pfa_home().resolve()), cfg.token or "", cfg.api_url, cfg.brand_id or "",
                    os.environ.get("PFA_REQUEST_ID", ""), __version__])
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o700)
    return path


def daemons_dir() -> Path:
    _private_dir(pfa_home())
    return _private_dir(pfa_home() / "daemons")


def shots_dir() -> Path:
    return _private_dir(pfa_home() / "shots")


def state_path(ident: str) -> Path:
    return daemons_dir() / f"{ident}.json"


def log_path(ident: str) -> Path:
    return daemons_dir() / f"{ident}.log"


def _write_state(ident: str, state: dict) -> None:
    path = state_path(ident)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def read_state(ident: str) -> dict | None:
    try:
        return json.loads(state_path(ident).read_text())
    except (OSError, ValueError):
        return None


def save_images(tool: str, images: list[bytes]) -> list[str]:
    """Write the pictures a tool answered with; keep the newest few dozen."""
    folder = shots_dir()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    paths = []
    for i, data in enumerate(images, 1):
        p = folder / f"{stamp}-{tool}-{i}.jpg"
        p.write_bytes(data)
        paths.append(str(p))
    shots = sorted(folder.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in shots[KEEP_SHOTS:]:
        old.unlink(missing_ok=True)
    return paths


# ---------------------------------------------------------------------------- server side
class Daemon:
    def __init__(self, ident: str):
        self.ident = ident
        self.token = secrets.token_urlsafe(24)
        self.lock = asyncio.Lock()
        self.last_call = time.monotonic()
        self.stopping = asyncio.Event()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            req = json.loads(await reader.readline() or b"{}")
            if not secrets.compare_digest(str(req.get("token", "")), self.token):
                resp = {"ok": False, "text": "Wrong daemon token."}
            else:
                resp = await self.dispatch(req)
        except Exception as exc:  # noqa: BLE001 - the client gets the error, the daemon keeps running
            resp = {"ok": False, "text": f"Daemon error ({type(exc).__name__}): {exc}"}
        with contextlib.suppress(Exception):
            writer.write(json.dumps(resp).encode() + b"\n")
            await writer.drain()
            writer.close()
            await writer.wait_closed()

    async def dispatch(self, req: dict) -> dict:
        from . import mcp_server

        op = req.get("op", "call")
        self.last_call = time.monotonic()
        if op == "ping":
            return {"ok": True, "text": "pong", "pid": os.getpid(), "version": __version__}
        if op == "status":
            sess = mcp_server.box.sm.session
            text = (f"Recording \"{sess.title}\" ({sess.kind}): {len(sess.beats)} beat(s), {sess.footage_seconds:.1f}s."
                    if sess else "No film is recording.")
            return {"ok": True, "text": text, "pid": os.getpid(), "recording": bool(sess)}
        if op == "stop":
            self.stopping.set()
            return {"ok": True, "text": "Stopping the daemon (an open recording is closed first)."}
        if op != "call":
            return {"ok": False, "text": f"Unknown op {op!r}."}
        name = str(req.get("tool") or "")
        args = req.get("args") or {}
        if not isinstance(args, dict):
            return {"ok": False, "text": "The arguments must be a JSON object."}
        async with self.lock:
            # Calls run one at a time, in the caller's folder and with its environment, so relative
            # paths, the default repoDir and $env:NAME mean what they mean in the agent's shell.
            cwd = req.get("cwd")
            if cwd and Path(cwd).is_dir():
                os.chdir(cwd)
            env = req.get("env")
            if isinstance(env, dict):
                os.environ.update({str(k): str(v) for k, v in env.items()})
            ok, text, images = await mcp_server.call(name, args)
            self.last_call = time.monotonic()
        return {"ok": ok, "text": text, "images": save_images(name, images)}

    async def idle_watch(self) -> None:
        while not self.stopping.is_set():
            await asyncio.sleep(10)
            if not self.lock.locked() and time.monotonic() - self.last_call > IDLE_SECONDS:
                self.stopping.set()

    async def shutdown(self) -> None:
        from . import mcp_server

        if mcp_server.box.sm.session:
            with contextlib.suppress(Exception):
                await mcp_server.box.film_finish()


async def serve(ident: str) -> None:
    d = Daemon(ident)
    server = await asyncio.start_server(d.handle, "127.0.0.1", 0, limit=MAX_LINE)
    port = server.sockets[0].getsockname()[1]
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(sig, d.stopping.set)
    _write_state(ident, {"port": port, "token": d.token, "pid": os.getpid(), "version": __version__,
                         "started": time.time()})
    watcher = asyncio.create_task(d.idle_watch())
    try:
        async with server:
            await d.stopping.wait()
    finally:
        watcher.cancel()
        await d.shutdown()
        st = read_state(ident)
        if st and st.get("pid") == os.getpid():
            state_path(ident).unlink(missing_ok=True)


# ---------------------------------------------------------------------------- client side
def send(state: dict, payload: dict, timeout: float | None = None) -> dict:
    """One request to the daemon. ``timeout=None`` waits as long as the tool takes."""
    with socket.create_connection(("127.0.0.1", int(state["port"])), timeout=5) as s:
        s.settimeout(timeout)
        s.sendall(json.dumps({**payload, "token": state["token"]}).encode() + b"\n")
        buf = bytearray()
        while not buf.endswith(b"\n"):
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            buf += chunk
    if not buf:
        raise DaemonError("The pfa daemon closed the connection without an answer.")
    return json.loads(bytes(buf))


def alive(state: dict | None) -> bool:
    if not state:
        return False
    try:
        return send(state, {"op": "ping"}, timeout=5).get("ok", False)
    except (OSError, ValueError, DaemonError):
        return False


def ensure(ident: str | None = None) -> dict:
    """The running daemon for this identity, started if needed."""
    ident = ident or identity()
    st = read_state(ident)
    if alive(st):
        return st
    log = log_path(ident)
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    with open(log, "ab") as fh:
        subprocess.Popen([sys.executable, "-m", "pfa", "daemon", "run", "--identity", ident],
                         stdin=subprocess.DEVNULL, stdout=fh, stderr=fh, cwd=os.getcwd(), **kwargs)
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        st = read_state(ident)
        if alive(st):
            return st
        time.sleep(0.15)
    raise DaemonError(f"The pfa daemon did not start within {START_TIMEOUT_S}s; see {log}.")


def call(tool: str, args: dict) -> dict:
    """Call a tool through the daemon: {"ok", "text", "images": [paths]}."""
    st = ensure()
    return send(st, {"op": "call", "tool": tool, "args": args, "cwd": os.getcwd(), "env": dict(os.environ)})


def stop(ident: str | None = None) -> bool:
    st = read_state(ident or identity())
    if not alive(st):
        return False
    send(st, {"op": "stop"}, timeout=10)
    return True


def stop_all() -> int:
    n = 0
    for p in daemons_dir().glob("*.json"):
        with contextlib.suppress(OSError, ValueError, DaemonError):
            st = json.loads(p.read_text())
            if alive(st):
                send(st, {"op": "stop"}, timeout=10)
                n += 1
    return n


def status(ident: str | None = None) -> str:
    st = read_state(ident or identity())
    if not alive(st):
        return "No pfa daemon is running for these settings."
    out = send(st, {"op": "status"}, timeout=10)
    return f"pfa daemon (pid {out.get('pid')}): {out.get('text')}"
