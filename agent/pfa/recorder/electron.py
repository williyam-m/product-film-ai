"""Electron recorder: films a desktop app's window over the Chrome DevTools Protocol.

product-film-ai launches the app with its own Electron (``node_modules/electron``) or a built
binary, with ``--remote-debugging-port`` and a scratch profile, attaches Playwright to the
window and records it the way the web recorder records a page: screencast footage at the
window's pixel ratio, the drawn cursor, the outbound guard on the window's requests and the
persona swap in its DOM. ``attach`` films an app you started yourself instead.

What the guard cannot see: requests the app's main (Node) process makes. Use test keys.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from ..check import electron_apps, electron_binary
from .base import BeatResult, EnvResolver, Step, StepError, Target
from .web import LOCAL, SWAP_SCRIPT, WebRecorder

LAUNCH_TIMEOUT_S = 40
WINDOW_TIMEOUT_S = 30
# Keep painting when the window is behind others (macOS occlusion, background throttling).
KEEP_PAINTING = ["--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"]
# Set by VS Code (itself an Electron app) for its helper processes: it would start Electron as plain Node.
NODE_MODE_VARS = ("ELECTRON_RUN_AS_NODE", "ELECTRON_NO_ATTACH_CONSOLE")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ElectronRecorder(WebRecorder):
    kind = "electron"

    def __init__(self, env: EnvResolver | None = None):
        super().__init__(env)
        self.proc: subprocess.Popen | None = None
        self.attached = False
        self.window_title: str | None = None
        self._work: Path | None = None  # scratch profile and the app's log; removed at close
        self._log_path: Path | None = None

    # ---------------------------------------------------------------- lifecycle
    async def start(self, options: dict[str, Any]) -> None:
        from playwright.async_api import async_playwright

        el = options.get("electron") or {}
        repo = Path(options.get("repoDir") or os.getcwd())
        # File pages have no host; the app's own local servers are allowed like the web recorder's.
        self.allow_hosts = {"", *LOCAL, *(el.get("allowHosts") or [])}
        attach = el.get("attach") or {}
        if attach.get("port") or attach.get("cdpUrl"):
            endpoint = attach.get("cdpUrl") or f"http://127.0.0.1:{int(attach['port'])}"
            if (urlparse(endpoint).hostname or "") not in LOCAL:
                raise StepError("electron.attach must point at this machine (127.0.0.1).")
            self.attached = True
        else:
            endpoint = await self._launch(el, repo)

        self._pw = await async_playwright().start()
        try:
            self._browser = await self._pw.chromium.connect_over_cdp(endpoint, timeout=LAUNCH_TIMEOUT_S * 1000)
        except Exception as exc:
            raise StepError(f"Could not attach to the app at {endpoint}: {exc}{self._log_tail()}") from exc
        self.page = await self._find_window(el.get("window"))
        self._context = self.page.context
        self.app_url = self.page.url
        await self._context.route("**/*", self._guard)
        await self._context.add_init_script(SWAP_SCRIPT)
        await self.page.evaluate(SWAP_SCRIPT)  # the window is already loaded: install the swaps now too

        if el.get("waitFor"):
            await self._resolve(Target.model_validate(el["waitFor"]), timeout=20000)
        sign_in = [Step.model_validate(s) for s in (el.get("signIn") or [])]
        if sign_in:
            await self.run_off_camera(sign_in)
        await self._settle()
        w, h, dpr = await self.page.evaluate("[window.innerWidth, window.innerHeight, window.devicePixelRatio || 1]")
        self._viewport = (int(w), int(h))
        self.scale = max(1.0, min(2.0, float(dpr)))
        self._mouse = (w / 2, h / 2)
        self.window_title = (await self.page.title()) or None
        await self._start_screencast()

    async def _launch(self, el: dict, repo: Path) -> str:
        app_dir: Path | None = None
        exe = el.get("executablePath")
        if exe:
            exe = str(Path(exe).expanduser())
            if not Path(exe).exists():
                raise StepError(f"electron.executablePath not found: {exe}")
        else:
            app_dir = self._app_dir(el, repo)
            exe = electron_binary(app_dir)
            if not exe:
                raise StepError(f"No Electron binary for {app_dir}: run `npm install` there, or pass electron.executablePath.")
        port = _free_port()
        self._work = Path(tempfile.mkdtemp(prefix="pfa-electron-"))
        args = [exe, f"--remote-debugging-port={port}", *KEEP_PAINTING]
        if el.get("scratchProfile", True):
            # A throwaway profile: no real sessions, cookies or settings show in the film.
            args.append(f"--user-data-dir={self._work / 'profile'}")
        args += [self.env.resolve(str(a)) for a in (el.get("args") or [])]
        if app_dir:
            args.append(str(app_dir))
        env = {k: v for k, v in os.environ.items() if k not in NODE_MODE_VARS}
        for k, v in (el.get("env") or {}).items():
            env[str(k)] = self.env.resolve(str(v))

        self._log_path = self._work / "app.log"
        with open(self._log_path, "wb") as log:
            self.proc = subprocess.Popen(
                args, cwd=str(app_dir or repo), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt",
            )
        endpoint = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + LAUNCH_TIMEOUT_S
        async with httpx.AsyncClient(timeout=1.0) as client:
            while True:
                if self.proc.poll() is not None:
                    raise StepError(f"The app exited (code {self.proc.returncode}) before it opened a window.{self._log_tail()}")
                with contextlib.suppress(httpx.HTTPError):
                    if (await client.get(endpoint + "/json/version")).status_code == 200:
                        return endpoint
                if time.monotonic() > deadline:
                    raise StepError(f"The app did not open its DevTools port within {LAUNCH_TIMEOUT_S}s.{self._log_tail()}")
                await asyncio.sleep(0.25)

    @staticmethod
    def _app_dir(el: dict, repo: Path) -> Path:
        if el.get("appDir"):
            p = Path(el["appDir"]).expanduser()
            p = (p if p.is_absolute() else repo / p).resolve()
            if not (p / "package.json").exists():
                raise StepError(f"electron.appDir has no package.json: {p}")
            return p
        apps = electron_apps(repo)
        if len(apps) == 1:
            return apps[0]
        if not apps:
            raise StepError("No Electron app in the repo (no node_modules/electron): run `npm install` in the app, "
                            "or pass electron.appDir or electron.executablePath.")
        names = ", ".join(str(a.relative_to(repo)) or "." for a in apps[:6])
        raise StepError(f"Several Electron apps in the repo: pass electron.appDir (one of {names}).")

    async def _find_window(self, want: str | None):
        """The window to film: the first app window, or the one whose title or URL contains ``want``."""
        deadline = time.monotonic() + WINDOW_TIMEOUT_S
        while True:
            pages = [p for ctx in self._browser.contexts for p in ctx.pages
                     if not p.url.startswith(("devtools://", "chrome-extension://"))]
            for p in pages:
                if p.url in ("", "about:blank"):
                    continue  # still loading its first page
                title = await self._title(p)
                if not want or want.lower() in title.lower() or want.lower() in p.url.lower():
                    with contextlib.suppress(Exception):
                        await p.wait_for_load_state("domcontentloaded", timeout=10000)
                    return p
            if time.monotonic() > deadline:
                seen = "; ".join([f"{await self._title(p)!r} ({p.url})" for p in pages]) or "none"
                raise StepError(f"No app window{f' matching {want!r}' if want else ''} within {WINDOW_TIMEOUT_S}s. "
                                f"Windows: {seen}.{self._log_tail()}")
            await asyncio.sleep(0.3)

    @staticmethod
    async def _title(page) -> str:
        try:
            return await page.title()
        except Exception:  # noqa: BLE001 - a window closing while we look
            return ""

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            if self._cdp:
                await self._cdp.send("Page.stopScreencast")
        with contextlib.suppress(Exception):
            if self._context and self.attached:
                await self._context.unroute("**/*")  # an app you started keeps running, without our guard
        with contextlib.suppress(Exception):
            if self._browser:
                await self._browser.close()  # over CDP this disconnects; the app is stopped below
        with contextlib.suppress(Exception):
            if self._pw:
                await self._pw.stop()
        self._pw = self._browser = self._context = self.page = self._cdp = None
        if self.proc and self.proc.poll() is None:
            await asyncio.to_thread(self._terminate)
        self.proc = None
        if self._work:
            shutil.rmtree(self._work, ignore_errors=True)
            self._work = None

    def _terminate(self) -> None:
        """Stop the app and its helper processes (it runs in its own process group)."""
        p = self.proc
        if not p:
            return
        try:
            if os.name != "nt":
                os.killpg(p.pid, signal.SIGTERM)
            else:
                p.terminate()
            p.wait(timeout=6)
        except (ProcessLookupError, PermissionError):
            return
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                if os.name != "nt":
                    os.killpg(p.pid, signal.SIGKILL)
                else:
                    p.kill()

    def _log_tail(self) -> str:
        if not self._log_path or not self._log_path.exists():
            return ""
        tail = self._log_path.read_text(errors="ignore")[-700:].strip()
        return f"\nThe app's output:\n{tail}" if tail else ""

    # ---------------------------------------------------------------- web recorder hooks
    async def run_beat(self, steps: list[Step], focus: Target | None) -> BeatResult:
        result = await super().run_beat(steps, focus)
        self.window_title = (await self._title(self.page)) or self.window_title
        return result

    def _url_path(self) -> str | None:
        return None  # the window frame shows the app's title, not an address

    def _open_url(self, value: str) -> str:
        if value.startswith("#"):
            return urljoin(self.page.url, value)
        if "://" in value:
            return value
        if urlparse(self.app_url).scheme in ("http", "https"):
            return urljoin(self.app_url, value)
        raise StepError("In a desktop app, open takes a full URL or a #route. Click through the app's own navigation instead.")
