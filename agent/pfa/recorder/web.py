"""Web recorder: drives a demo instance in headless Chromium and films it over CDP.

* Footage comes from ``Page.startScreencast`` at device scale (HiDPI), timestamped.
* The real cursor is never filmed; each step records where it acted so the server can
  draw a smooth cursor, clicks and zoom.
* An outbound guard blocks requests from the window that would change something off this
  machine (non-GET to a non-local host). Reads, fonts and images still load.
* A persona swap replaces the developer's name, email and handle in the DOM, live.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from PIL import Image

from ..manifest import Box, StepEvent
from .base import ENV_REF, BeatResult, EnvResolver, Recorder, Step, StepError, Target

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOCAL = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

KEY_SYMBOLS = {
    "Meta": "⌘", "Control": "⌃", "Alt": "⌥", "Shift": "⇧", "Enter": "↵", "Escape": "esc",
    "Backspace": "⌫", "Tab": "⇥", "ArrowUp": "↑", "ArrowDown": "↓", "ArrowLeft": "←", "ArrowRight": "→",
    "Space": "space", "Delete": "⌦",
}

# Persona swaps: rewrite text nodes and a few attributes, now and on every DOM change.
SWAP_SCRIPT = r"""
(() => {
  if (window.__pfaSwapInstalled) return; window.__pfaSwapInstalled = true;
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function build() {
    const swaps = window.__pfaSwaps || [];
    return swaps.map(s => ({ re: new RegExp(s.whole ? '(?<![\\w@.])' + esc(s.from) + '(?![\\w@])' : esc(s.from), 'g'), to: s.to }));
  }
  let rules = [];
  function sw(t) { if (!t) return t; let out = t; for (const r of rules) out = out.replace(r.re, r.to); return out; }
  function walk(root) {
    if (!rules.length || !root) return;
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n; while ((n = tw.nextNode())) { const v = sw(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
    const els = root.querySelectorAll ? root.querySelectorAll('*') : [];
    for (const el of els) {
      for (const a of ATTRS) { const v = el.getAttribute && el.getAttribute(a); if (v) { const w = sw(v); if (w !== v) el.setAttribute(a, w); } }
      if ((el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') && el !== document.activeElement && el.value) {
        const w = sw(el.value); if (w !== el.value) el.value = w;
      }
    }
    if (document.title) { const t = sw(document.title); if (t !== document.title) document.title = t; }
  }
  window.__pfaApplySwaps = () => { rules = build(); walk(document.body); };
  const start = () => {
    window.__pfaApplySwaps();
    new MutationObserver(muts => { for (const m of muts) { if (m.type === 'characterData') { const v = sw(m.target.nodeValue); if (v !== m.target.nodeValue) m.target.nodeValue = v; } else { m.addedNodes.forEach(nd => nd.nodeType === 3 ? (nd.nodeValue = sw(nd.nodeValue)) : walk(nd)); } } })
      .observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
"""


# Reads the look the app actually renders: computed styles, not the stylesheet's source, so CSS
# variables, Tailwind classes and CSS-in-JS all resolve to the colours and fonts on screen.
LOOK_SCRIPT = r"""
() => {
  const SYSTEM = new Set(['sans-serif','serif','monospace','system-ui','ui-sans-serif','ui-serif','ui-monospace',
    'ui-rounded','cursive','fantasy','emoji','math','fangsong','inherit','initial','-apple-system','blinkmacsystemfont',
    'segoe ui','helvetica','helvetica neue','arial','apple color emoji','segoe ui emoji','segoe ui symbol',
    'noto color emoji','roboto','sf pro text','sf pro display']);
  const hex = (c) => {
    const m = /rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?/.exec(c || '');
    if (!m) return null;
    let a = m[4] === undefined ? 1 : (m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]));
    if (a < 0.6) return null;
    return '#' + [m[1], m[2], m[3]].map(v => Math.round(+v).toString(16).padStart(2, '0')).join('');
  };
  const hsl = (h) => {
    const r = parseInt(h.slice(1, 3), 16) / 255, g = parseInt(h.slice(3, 5), 16) / 255, b = parseInt(h.slice(5, 7), 16) / 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
    const s = mx === mn ? 0 : (l > 0.5 ? (mx - mn) / (2 - mx - mn) : (mx - mn) / (mx + mn));
    return { s, l };
  };
  const vivid = (h) => { const { s, l } = hsl(h); return s > 0.35 && l > 0.2 && l < 0.75; };
  const visible = (el) => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 4 && r.height > 4 && cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0.3; };
  const family = (stack) => {
    const fams = (stack || '').split(',').map(f => f.trim().replace(/^['"]|['"]$/g, '')).filter(Boolean);
    const loaded = new Set();
    try { document.fonts.forEach(f => { if (f.status === 'loaded') loaded.add(f.family.replace(/^['"]|['"]$/g, '').toLowerCase()); }); } catch (e) {}
    return fams.find(f => loaded.has(f.toLowerCase())) || fams.find(f => !SYSTEM.has(f.toLowerCase()) && !f.startsWith('var(')) || null;
  };
  const surface = (el) => { for (let e = el; e; e = e.parentElement) { const c = hex(getComputedStyle(e).backgroundColor); if (c) return c; } return '#ffffff'; };

  // Primary: the vivid fill that covers the most area on buttons and button-like links.
  const fills = new Map(), neutrals = new Map(); const radii = [];
  const actions = [...document.querySelectorAll('button, [role=button], a[class*=btn], a[class*=button], input[type=submit], [class*=primary]')].slice(0, 400);
  // A primary call to action can also be a plain link with a custom class.
  // Give real buttons their own budget so a long navigation menu cannot hide them.
  const links = [...document.querySelectorAll('a[href]')].slice(0, 200);
  for (const el of new Set([...actions, ...links])) {
    if (!visible(el)) continue;
    const cs = getComputedStyle(el); const c = hex(cs.backgroundColor);
    const r = el.getBoundingClientRect();
    if (c && vivid(c)) fills.set(c, (fills.get(c) || 0) + r.width * r.height);
    // Inverted buttons are often the primary action in a black-and-white product.
    const ink = hex(cs.color);
    if (c && ink && hsl(c).s < 0.1 && Math.abs(hsl(c).l - hsl(ink).l) > 0.65 &&
        Math.abs(hsl(c).l - hsl(surface(el.parentElement)).l) > 0.5) {
      neutrals.set(c, (neutrals.get(c) || 0) + r.width * r.height);
    }
    const rad = parseFloat(cs.borderTopLeftRadius);
    if (!isNaN(rad) && c) radii.push(Math.min(rad, r.height / 2));
  }
  // Accent: vivid text colours (links, active nav items), and vivid fills anywhere else.
  const inks = new Map();
  for (const el of [...document.querySelectorAll('a, [aria-current], [class*=active], h1, h2, svg')].slice(0, 400)) {
    if (!visible(el)) continue;
    const c = hex(getComputedStyle(el).color);
    // The browser's unstyled blue links carry no evidence about a product palette.
    if (el.tagName === "A" && c === "#0000ee") continue;
    if (c && vivid(c)) inks.set(c, (inks.get(c) || 0) + 1);
  }
  const rank = (m) => [...m.entries()].sort((a, b) => b[1] - a[1]).map(e => e[0]);
  const fillRank = rank(fills), inkRank = rank(inks);
  const primary = fillRank[0] || rank(neutrals)[0] || inkRank[0] || null;
  const accent = [...fillRank, ...inkRank].find(c => c !== primary) || null;

  const body = document.body || document.documentElement;
  const main = document.querySelector('main, [role=main], #root > *, #app > *') || body;
  const background = surface(main);
  const text = hex(getComputedStyle(main).color) || hex(getComputedStyle(body).color);
  const heading = [...document.querySelectorAll('h1, h2, [class*=title], [class*=heading]')].find(visible) || null;
  radii.sort((a, b) => a - b);
  return {
    primary, accent, background, text,
    heading_font: family(getComputedStyle(heading || body).fontFamily),
    body_font: family(getComputedStyle(main).fontFamily),
    heading_weight: heading ? parseInt(getComputedStyle(heading).fontWeight, 10) : null,
    radius: radii.length ? radii[Math.floor(radii.length / 2)] : null,
  };
}
"""


class WebRecorder(Recorder):
    kind = "web"

    def __init__(self, env: EnvResolver | None = None):
        super().__init__()
        self.env = env or EnvResolver()
        self._pw = None
        self._browser = None
        self._context = None
        self.page = None
        self._cdp = None
        self.app_url = ""
        self.allow_hosts: set[str] = set()
        self.blocked = 0
        self.blocked_hosts: set[str] = set()
        self.swaps: list[dict] = []
        self._viewport = (1280, 800)
        self.scale = 1.5
        self._mouse = (640.0, 400.0)

    # ---------------------------------------------------------------- lifecycle
    async def start(self, options: dict[str, Any]) -> None:
        from playwright.async_api import async_playwright

        web = options.get("web") or {}
        self.app_url = web.get("appUrl") or web.get("app_url") or ""
        if not self.app_url:
            raise StepError("web.appUrl is required: the URL of the demo instance, e.g. http://localhost:5199")
        vw = int(web.get("width") or 1280)
        vh = int(web.get("height") or 800)
        self._viewport = (vw, vh)
        self.scale = float(web.get("scale") or 1.5)
        self._mouse = (vw / 2, vh / 2)
        app_host = urlparse(self.app_url).hostname or "localhost"
        self.allow_hosts = {app_host, *LOCAL, *(web.get("allowHosts") or [])}

        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=not options.get("headed"),
            args=[f"--force-device-scale-factor={self.scale}", "--hide-scrollbars", "--disable-features=Translate"],
        )
        ctx_kwargs: dict[str, Any] = {
            "viewport": {"width": vw, "height": vh},
            "device_scale_factor": self.scale,
            "color_scheme": web.get("colorScheme") or "light",
            "reduced_motion": "no-preference",
            "locale": web.get("locale") or "en-US",
        }
        storage = web.get("storageState")
        if storage:
            if not Path(storage).exists():
                raise StepError(f"storageState file not found: {storage}")
            ctx_kwargs["storage_state"] = storage
        self._context = await self._browser.new_context(**ctx_kwargs)
        await self._context.route("**/*", self._guard)
        await self._context.add_init_script(SWAP_SCRIPT)
        self.page = await self._context.new_page()
        self._context.on("page", self._on_popup)

        sign_in = [Step.model_validate(s) for s in (web.get("signIn") or [])]
        await self.page.goto(self.app_url, wait_until="domcontentloaded")
        if sign_in:
            await self.run_off_camera(sign_in)
        path = web.get("path")
        if path:
            await self.page.goto(urljoin(self.app_url, path), wait_until="domcontentloaded")
        await self._settle()
        await self._start_screencast()

    async def close(self) -> None:
        try:
            if self._cdp:
                await self._cdp.send("Page.stopScreencast")
        except Exception:
            pass
        for obj in (self._context, self._browser):
            try:
                if obj:
                    await obj.close()
            except Exception:
                pass
        if self._pw:
            await self._pw.stop()
        self._pw = self._browser = self._context = self.page = self._cdp = None

    @property
    def viewport(self) -> tuple[int, int]:
        return self._viewport

    @property
    def guard_stats(self) -> tuple[int, list[str]]:
        return self.blocked, sorted(self.blocked_hosts)

    # ---------------------------------------------------------------- capture
    async def _start_screencast(self) -> None:
        if self._cdp is None:
            self._cdp = await self._context.new_cdp_session(self.page)

        def on_frame(ev: dict) -> None:
            ts = ev.get("metadata", {}).get("timestamp") or time.time()
            self.buffer.push(base64.b64decode(ev["data"]), float(ts))
            asyncio.ensure_future(self._ack(ev["sessionId"]))

        self._cdp.on("Page.screencastFrame", on_frame)
        await self._cdp.send(
            "Page.startScreencast",
            {
                "format": "jpeg",
                "quality": 88,
                "maxWidth": int(self._viewport[0] * self.scale),
                "maxHeight": int(self._viewport[1] * self.scale),
                "everyNthFrame": 1,
            },
        )
        # Make sure there is a first frame even for a static page.
        shot = await self._cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 88})
        self.buffer.push(base64.b64decode(shot["data"]))

    async def _ack(self, session_id: int) -> None:
        try:
            await self._cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
        except Exception:
            pass

    async def _guard(self, route, request) -> None:
        host = urlparse(request.url).hostname or ""
        if request.method.upper() not in SAFE_METHODS and host not in self.allow_hosts and not host.endswith(".localhost"):
            self.blocked += 1
            self.blocked_hosts.add(host)
            await route.abort("blockedbyclient")
            return
        await route.continue_()

    async def _on_popup(self, popup) -> None:
        # Keep the film in one window: open the popup's address in the main page instead.
        try:
            await popup.wait_for_load_state("domcontentloaded", timeout=5000)
            url = popup.url
            await popup.close()
            if url and url != "about:blank" and self.page:
                await self.page.goto(url, wait_until="domcontentloaded")
        except Exception:
            pass

    async def _settle(self, ms: int = 250) -> None:
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
            await self.page.wait_for_load_state("networkidle", timeout=1500)
        except Exception:
            pass
        await asyncio.sleep(ms / 1000)

    # ---------------------------------------------------------------- targets
    def _locator(self, t: Target):
        p = self.page
        if t.selector and t.selector.startswith("@"):
            return None
        if t.role:
            loc = p.get_by_role(t.role, name=t.name, exact=bool(t.exact)) if t.name else p.get_by_role(t.role)
        elif t.label:
            loc = p.get_by_label(t.label, exact=bool(t.exact))
        elif t.placeholder:
            loc = p.get_by_placeholder(t.placeholder, exact=bool(t.exact))
        elif t.text:
            loc = p.get_by_text(t.text, exact=bool(t.exact))
        elif t.name:
            loc = p.get_by_label(t.name, exact=bool(t.exact))
        elif t.selector:
            loc = p.locator(t.selector)
        else:
            raise StepError("A target needs role/name, label, placeholder, text or selector.")
        if t.nth is not None:
            return loc.nth(t.nth)
        return loc.first

    @staticmethod
    def _point(t: Target) -> tuple[float, float]:
        try:
            x, y = t.selector[1:].split(",")
            return float(x), float(y)
        except (ValueError, AttributeError, TypeError):
            raise StepError(f"Bad point target {t.selector!r}; use '@x,y'.")

    async def _resolve(self, t: Target, timeout: int = 6000) -> tuple[Any, Box | None]:
        loc = self._locator(t)
        if loc is None:
            x, y = self._point(t)
            return None, Box(x=x - 1, y=y - 1, w=2, h=2)
        try:
            await loc.wait_for(state="visible", timeout=timeout)
            await loc.scroll_into_view_if_needed(timeout=timeout)
            bb = await loc.bounding_box()
        except Exception as exc:
            raise StepError(f"Target not found or not visible: {t.model_dump(exclude_none=True)} ({type(exc).__name__})")
        box = Box(x=bb["x"], y=bb["y"], w=bb["width"], h=bb["height"]) if bb else None
        return loc, box

    async def _glide(self, x: float, y: float, ms: int = 450) -> None:
        """Move the real mouse so hover states show; the drawn cursor is added later."""
        await self.page.mouse.move(x, y, steps=max(4, ms // 25))
        self._mouse = (x, y)

    # ---------------------------------------------------------------- steps
    async def _do(self, step: Step, idx: int, t_base: float, on_camera: bool) -> StepEvent:
        a = step.action.lower()
        p = self.page
        t_start = time.time()
        box: Box | None = None
        point: tuple[float, float] | None = None
        key_display: str | None = None
        keystrokes: list[float] = []
        t_act: float | None = None
        value = step.value or ""
        if on_camera and ENV_REF.search(value):
            raise StepError("Typing a $env: value on camera is refused. Sign in off camera (film_view or web.signIn).")
        value = self.env.resolve(value)

        if a == "open":
            if not value:
                raise StepError("open needs a value: a path like /invoices or a full URL.")
            await p.goto(self._open_url(value), wait_until="domcontentloaded")
        elif a in ("click", "dblclick", "hover"):
            if not step.target:
                raise StepError(f"{a} needs a target.")
            loc, box = await self._resolve(step.target)
            point = box.center if box else self._mouse
            await self._glide(*point)
            await asyncio.sleep(0.12)
            t_act = time.time()
            if a == "hover":
                await asyncio.sleep(0.35)
            elif loc is None:
                await p.mouse.click(*point, click_count=2 if a == "dblclick" else 1)
            elif a == "dblclick":
                await loc.dblclick(timeout=5000)
            else:
                await loc.click(timeout=5000)
        elif a == "type":
            if step.target:
                loc, box = await self._resolve(step.target)
                point = box.center if box else self._mouse
                await self._glide(*point)
                t_act = time.time()
                await loc.click(timeout=5000) if loc else await p.mouse.click(*point)
                if step.until == "replace" and loc is not None:
                    await loc.fill("")
            delay = 42 if on_camera else 0
            t_type = time.time()
            if on_camera:
                await p.keyboard.type(value, delay=delay)
                keystrokes = [round(t_type - t_base + i * delay / 1000, 3) for i in range(len(value))]
            else:
                await p.keyboard.insert_text(value)
        elif a == "fill":
            if not step.target:
                raise StepError("fill needs a target.")
            loc, box = await self._resolve(step.target)
            point = box.center if box else self._mouse
            await self._glide(*point)
            await loc.fill(value, timeout=5000)
        elif a == "select":
            if not step.target:
                raise StepError("select needs a target.")
            loc, box = await self._resolve(step.target)
            point = box.center if box else self._mouse
            await self._glide(*point)
            await loc.select_option(label=value) if value else None
        elif a == "press":
            if not value:
                raise StepError("press needs a value such as Enter or Meta+K.")
            if step.target:
                loc, box = await self._resolve(step.target)
                await loc.focus() if loc else None
            t_act = time.time()
            await p.keyboard.press(value)
            key_display = " ".join(KEY_SYMBOLS.get(k, k.upper() if len(k) == 1 else k) for k in value.split("+"))
        elif a == "scroll":
            dy = float(value or 500)
            if step.target:
                loc, box = await self._resolve(step.target)
                point = box.center if box else self._mouse
                await self._glide(*point)
            n = max(4, int(abs(dy) / 60))
            for _ in range(n):
                await p.mouse.wheel(0, dy / n)
                await asyncio.sleep(0.025)
        elif a == "drag":
            if not step.target or not step.to:
                raise StepError("drag needs target and to.")
            _, b1 = await self._resolve(step.target)
            _, b2 = await self._resolve(step.to)
            if not b1 or not b2:
                raise StepError("drag targets have no box.")
            box = b1
            point = b2.center
            await self._glide(*b1.center)
            await p.mouse.down()
            await self._glide(*b2.center, ms=700)
            await p.mouse.up()
        elif a == "upload":
            if not step.target:
                raise StepError("upload needs a target (the file input).")
            path = Path(value).expanduser()
            if not path.exists():
                raise StepError(f"File to upload not found: {value}")
            loc = self._locator(step.target)
            await loc.set_input_files(str(path))
        elif a == "wait":
            if step.target:
                loc, box = await self._resolve(step.target, timeout=step.ms or 8000)
            else:
                await asyncio.sleep(min((step.ms or 800), 15000) / 1000)
        else:
            raise StepError(
                f"Unknown web action {step.action!r}. Use open, click, dblclick, type, fill, select, hover, "
                "scroll, press, drag, upload or wait."
            )
        if a not in ("wait",):
            await self._settle(180 if on_camera else 50)
        return StepEvent(
            index=idx,
            action=a,
            intent=step.intent,
            t_start=max(0.0, t_start - t_base),
            t_end=max(0.0, time.time() - t_base),
            t_act=max(0.0, t_act - t_base) if t_act else None,
            box=box,
            point=point,
            key_display=key_display,
            keystrokes=keystrokes,
        )

    async def run_beat(self, steps: list[Step], focus: Target | None) -> BeatResult:
        t0 = self.buffer.open_window()
        events: list[StepEvent] = []
        try:
            await asyncio.sleep(0.35)
            for i, step in enumerate(steps):
                events.append(await self._do(step, i, t0, on_camera=True))
            focus_box = None
            if focus:
                try:
                    _, focus_box = await self._resolve(focus, timeout=3000)
                except StepError:
                    focus_box = None
            await asyncio.sleep(0.9 if steps else 1.4)
        except Exception:
            self.buffer.close_window()
            raise
        t1 = time.time()
        await asyncio.sleep(0.12)  # let the last screencast frames arrive
        start, times, frames = self.buffer.close_window()
        keep = [(t, f) for t, f in zip(times, frames, strict=True) if t <= t1]
        return BeatResult(
            t0=start,
            t1=t1,
            times=[t for t, _ in keep],
            frames=[f for _, f in keep],
            steps=events,
            screen_text=await self.screen_text(),
            focus=focus_box,
            url_path=self._url_path(),
        )

    def _url_path(self) -> str | None:
        """The path the address bar shows for this beat."""
        return urlparse(self.page.url).path or "/"

    def _open_url(self, value: str) -> str:
        """Where an ``open`` step goes: a full URL as is, a path against the demo instance."""
        return value if value.startswith(("http://", "https://")) else urljoin(self.app_url, value)

    async def run_off_camera(self, steps: list[Step]) -> None:
        for i, step in enumerate(steps):
            await self._do(step, i, time.time(), on_camera=False)
        await self._settle(100)

    # ---------------------------------------------------------------- views
    async def screenshot(self, max_width: int = 1100) -> bytes:
        # Raw CDP capture: page.screenshot() changes device metrics, which would resize the screencast.
        if self._cdp:
            shot = await self._cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 80})
            raw = base64.b64decode(shot["data"])
        else:
            raw = await self.page.screenshot(type="jpeg", quality=75)
        img = Image.open(io.BytesIO(raw))
        if img.width > max_width:
            img = img.resize((max_width, int(img.height * max_width / img.width)), Image.LANCZOS)
        out = io.BytesIO()
        img.convert("RGB").save(out, "JPEG", quality=72)
        return out.getvalue()

    async def outline(self) -> str:
        try:
            snap = await self.page.locator("body").aria_snapshot(timeout=5000)
        except Exception:
            snap = (await self.screen_text())[:4000]
        return f"URL: {self.page.url}\n{snap[:9000]}"

    async def screen_text(self) -> str:
        try:
            return await self.page.evaluate(
                """() => {
                  const vals = [...document.querySelectorAll('input,textarea')].map(e => e.value).filter(Boolean);
                  return (document.title + '\\n' + document.body.innerText + '\\n' + vals.join('\\n')).slice(0, 40000);
                }"""
            )
        except Exception:
            return ""

    async def read_look(self) -> dict | None:
        try:
            out = await self.page.evaluate(LOOK_SCRIPT)
        except Exception:
            return None
        return out if isinstance(out, dict) else None

    async def apply_swaps(self, swaps: list[tuple[str, str]], whole_words: bool = True) -> int:
        for frm, to in swaps:
            if frm and frm != to:
                self.swaps.append({"from": frm, "to": to, "whole": whole_words})
        payload = json.dumps(self.swaps)
        await self._context.add_init_script(f"window.__pfaSwaps = {payload};")
        await self.page.evaluate(
            "(s) => { window.__pfaSwaps = s; window.__pfaApplySwaps && window.__pfaApplySwaps(); }", self.swaps
        )
        return len(self.swaps)
