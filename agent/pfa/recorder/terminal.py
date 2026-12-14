"""Terminal recorder: a real shell in a pty, emulated with pyte and rendered to frames.

The shell runs with a clean profile and a short prompt. Each finished command emits a
private OSC marker, so ``run`` steps know exactly when the prompt is back. Persona swaps
rewrite output before it reaches the screen.
"""

from __future__ import annotations

import asyncio
import codecs
import fcntl
import io
import os
import pty
import re
import signal
import struct
import tempfile
import termios
import time
from pathlib import Path
from typing import Any

import pyte
from PIL import Image, ImageDraw, ImageFont

from ..manifest import Box, StepEvent
from .base import ENV_REF, BeatResult, EnvResolver, Recorder, Step, StepError, Target

ASSETS = Path(__file__).resolve().parent.parent / "assets"
READY = b"\x1b]777;pfa-ready\x07"

# YC-flavoured dark terminal palette.
BG = (22, 20, 15)
FG = (245, 245, 238)
PALETTE = {
    "black": (40, 38, 32), "red": (255, 107, 94), "green": (126, 211, 133), "brown": (240, 190, 90),
    "yellow": (240, 190, 90), "blue": (108, 173, 255), "magenta": (214, 150, 255), "cyan": (110, 214, 214),
    "white": (225, 222, 212), "brightblack": (138, 133, 117), "brightred": (255, 140, 120),
    "brightgreen": (160, 230, 160), "brightyellow": (255, 214, 120), "brightbrown": (255, 214, 120),
    "brightblue": (150, 196, 255), "brightmagenta": (230, 180, 255), "brightcyan": (150, 230, 230),
    "brightwhite": (255, 255, 255),
}
KEYS = {
    "Enter": "\r", "Tab": "\t", "Escape": "\x1b", "Backspace": "\x7f", "Space": " ",
    "ArrowUp": "\x1b[A", "ArrowDown": "\x1b[B", "ArrowRight": "\x1b[C", "ArrowLeft": "\x1b[D",
    "Home": "\x1b[H", "End": "\x1b[F", "Delete": "\x1b[3~",
}
KEY_SYMBOLS = {"Control": "⌃", "Enter": "↵", "Escape": "esc", "Tab": "⇥", "Backspace": "⌫",
               "ArrowUp": "↑", "ArrowDown": "↓", "ArrowLeft": "←", "ArrowRight": "→"}


def _color(name: str, default: tuple[int, int, int]) -> tuple[int, int, int]:
    if not name or name == "default":
        return default
    if name in PALETTE:
        return PALETTE[name]
    if re.fullmatch(r"[0-9a-fA-F]{6}", name):
        return (int(name[0:2], 16), int(name[2:4], 16), int(name[4:6], 16))
    return default


def _glyph_bitmap(font: ImageFont.FreeTypeFont, ch: str) -> bytes:
    size = int(font.size * 1.6)
    im = Image.new("L", (size, size))
    ImageDraw.Draw(im).text((2, 2), ch, font=font, fill=255)
    return im.tobytes()


# Box drawing: which arms (left, right, up, down) each character has; heavy and double draw thicker.
_LIGHT = {"─": "lr", "│": "ud", "┌": "rd", "┐": "ld", "└": "ru", "┘": "lu", "├": "udr", "┤": "udl",
          "┬": "lrd", "┴": "lru", "┼": "lrud", "╭": "rd", "╮": "ld", "╰": "ru", "╯": "lu", "╴": "l", "╶": "r",
          "╵": "u", "╷": "d"}
_HEAVY = {"━": "lr", "┃": "ud", "┏": "rd", "┓": "ld", "┗": "ru", "┛": "lu", "┣": "udr", "┫": "udl",
          "┳": "lrd", "┻": "lru", "╋": "lrud", "═": "lr", "║": "ud", "╔": "rd", "╗": "ld", "╚": "ru", "╝": "lu"}
_BLOCKS = {"█": (0, 0, 1, 1), "▀": (0, 0, 1, .5), "▄": (0, .5, 1, 1), "▌": (0, 0, .5, 1), "▐": (.5, 0, 1, 1),
           "▏": (0, 0, .125, 1), "▎": (0, 0, .25, 1), "▍": (0, 0, .375, 1), "▋": (0, 0, .625, 1), "▊": (0, 0, .75, 1),
           "▉": (0, 0, .875, 1), "▁": (0, .875, 1, 1), "▂": (0, .75, 1, 1), "▃": (0, .625, 1, 1), "▅": (0, .375, 1, 1),
           "▆": (0, .25, 1, 1), "▇": (0, .125, 1, 1)}
_SHADES = {"░": 0.25, "▒": 0.5, "▓": 0.75}


def draw_symbol(d: ImageDraw.ImageDraw, ch: str, x: float, y: float, w: float, h: float,
                fg: tuple[int, int, int], bold: bool = False) -> bool:
    """Draw a symbol the font lacks as shapes in its cell. False when there is no drawing for it."""
    cx, cy = x + w / 2, y + h / 2
    lw = max(1, round(w / 9)) * (2 if bold else 1)
    if ch in _LIGHT or ch in _HEAVY:
        arms = _LIGHT.get(ch) or _HEAVY[ch]
        # Pixel-snapped rectangles: lines with fractional ends drift a pixel cell to cell and look wavy.
        t = lw * (2 if ch in _HEAVY else 1)
        x0, x1, y0, y1 = round(x), round(x + w), round(y), round(y + h)
        mx, my = round(cx - t / 2), round(cy - t / 2)
        boxes = {"l": (x0, my, mx + t - 1, my + t - 1), "r": (mx, my, x1, my + t - 1),
                 "u": (mx, y0, mx + t - 1, my + t - 1), "d": (mx, my, mx + t - 1, y1)}
        for a in arms:
            d.rectangle(boxes[a], fill=fg)
        return True
    if ch in _BLOCKS:
        x0, y0, x1, y1 = _BLOCKS[ch]
        d.rectangle([x + x0 * w, y + y0 * h, x + x1 * w, y + y1 * h], fill=fg)
        return True
    if ch in _SHADES:
        bg = d.im.getpixel((int(cx), int(cy)))
        k = _SHADES[ch]
        d.rectangle([x, y, x + w, y + h], fill=tuple(int(b + (f - b) * k) for f, b in zip(fg, bg[:3], strict=False)))
        return True
    r = w * 0.32
    if ch in "●◉⬤":
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fg)
    elif ch in "○◯":
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=fg, width=lw)
    elif ch in "■◼":
        d.rectangle([cx - r, cy - r, cx + r, cy + r], fill=fg)
    elif ch in "▶►▸":
        d.polygon([(cx - r, cy - r * 1.2), (cx + r * 1.1, cy), (cx - r, cy + r * 1.2)], fill=fg)
    elif ch in "◀◄◂":
        d.polygon([(cx + r, cy - r * 1.2), (cx - r * 1.1, cy), (cx + r, cy + r * 1.2)], fill=fg)
    elif ch in "▲":
        d.polygon([(cx - r * 1.2, cy + r), (cx, cy - r * 1.1), (cx + r * 1.2, cy + r)], fill=fg)
    elif ch in "▼":
        d.polygon([(cx - r * 1.2, cy - r), (cx, cy + r * 1.1), (cx + r * 1.2, cy - r)], fill=fg)
    elif ch in "→←↑↓":
        a = w * 0.42
        (x0, y0), (x1, y1) = {"→": ((cx - a, cy), (cx + a, cy)), "←": ((cx + a, cy), (cx - a, cy)),
                              "↑": ((cx, cy + a), (cx, cy - a)), "↓": ((cx, cy - a), (cx, cy + a))}[ch]
        d.line([(x0, y0), (x1, y1)], fill=fg, width=lw)
        ux, uy = (x1 - x0) / (2 * a), (y1 - y0) / (2 * a)
        hd = w * 0.28
        d.line([(x1, y1), (x1 - hd * (ux - uy), y1 - hd * (uy + ux))], fill=fg, width=lw)
        d.line([(x1, y1), (x1 - hd * (ux + uy), y1 - hd * (uy - ux))], fill=fg, width=lw)
    elif ch == "↳":
        d.line([(cx - r, cy - r * 1.6), (cx - r, cy + r * 0.6), (cx + r * 1.3, cy + r * 0.6)], fill=fg, width=lw)
        d.line([(cx + r * 1.3, cy + r * 0.6), (cx + r * 0.5, cy - r * 0.2)], fill=fg, width=lw)
        d.line([(cx + r * 1.3, cy + r * 0.6), (cx + r * 0.5, cy + r * 1.4)], fill=fg, width=lw)
    elif ch in "✓✔":
        d.line([(cx - r * 1.2, cy), (cx - r * 0.3, cy + r), (cx + r * 1.3, cy - r * 1.2)], fill=fg, width=lw + 1)
    elif ch in "✗✘✕×":
        d.line([(cx - r, cy - r), (cx + r, cy + r)], fill=fg, width=lw + 1)
        d.line([(cx - r, cy + r), (cx + r, cy - r)], fill=fg, width=lw + 1)
    else:
        return False
    return True


def key_sequence(spec: str) -> str:
    parts = spec.split("+")
    if len(parts) == 2 and parts[0] in ("Control", "Ctrl") and len(parts[1]) == 1:
        return chr(ord(parts[1].upper()) - 64)
    if spec in KEYS:
        return KEYS[spec]
    if len(spec) == 1:
        return spec
    raise StepError(f"Unknown key {spec!r}. Use Enter, Tab, Escape, Backspace, arrows, or Control+C.")


class TerminalRecorder(Recorder):
    kind = "terminal"

    def __init__(self, env: EnvResolver | None = None):
        super().__init__()
        self.env = env or EnvResolver()
        self.cols, self.rows = 92, 26
        self.scale = 1.5
        self._viewport = (1280, 800)
        self.font_size = 0
        self.screen: pyte.Screen | None = None
        self.stream: pyte.Stream | None = None
        self.pid = 0
        self.fd = -1
        self._reader: asyncio.Task | None = None
        self._painter: asyncio.Task | None = None
        self._dirty = True
        self._ready_count = 0
        self._partial = b""  # the start of a ready marker that a read cut in two
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.swaps: list[tuple[str, str, bool]] = []
        self._scratch: tempfile.TemporaryDirectory | None = None
        self.title = "Terminal"
        self.pad_x = self.pad_y = 0
        self.cell_w = self.cell_h = 0.0

    @property
    def viewport(self) -> tuple[int, int]:
        return self._viewport

    # ---------------------------------------------------------------- lifecycle
    async def start(self, options: dict[str, Any]) -> None:
        term = options.get("terminal") or {}
        self.title = term.get("title") or "Terminal"
        self.font_size = int(term.get("fontSize") or 18)
        vw, vh = self._viewport
        px = self.font_size * self.scale
        self.font = ImageFont.truetype(str(ASSETS / "JetBrainsMono-Regular.ttf"), int(px))
        self.font_bold = ImageFont.truetype(str(ASSETS / "JetBrainsMono-Bold.ttf"), int(px))
        self.cell_w = self.font.getlength("M")
        self.cell_h = px * 1.42
        W, H = int(vw * self.scale), int(vh * self.scale)
        self.pad_x = int(28 * self.scale)
        self.pad_y = int(22 * self.scale)
        self.cols = int((W - 2 * self.pad_x) // self.cell_w)
        self.rows = int((H - 2 * self.pad_y) // self.cell_h)
        self.screen = pyte.Screen(self.cols, self.rows)
        self.stream = pyte.Stream(self.screen)

        cwd = Path(term.get("cwd") or options.get("repoDir") or os.getcwd()).expanduser()
        if not cwd.exists():
            raise StepError(f"terminal.cwd does not exist: {cwd}")
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "TERM": "xterm-256color",
            "LANG": os.environ.get("LANG", "en_US.UTF-8"),
            "COLUMNS": str(self.cols),
            "LINES": str(self.rows),
            "BASH_SILENCE_DEPRECATION_WARNING": "1",
            "PS1": r"\[\e[1;38;5;208m\]\W\[\e[0m\] \[\e[38;5;244m\]$\[\e[0m\] ",
            "PROMPT_COMMAND": "printf '\\033]777;pfa-ready\\007'",
            "HISTFILE": "/dev/null",
            "USER": "demo",
        }
        if (term.get("home") or "scratch") == "scratch":
            self._scratch = tempfile.TemporaryDirectory(prefix="pfa-home-")
            env["HOME"] = self._scratch.name
        else:
            env["HOME"] = os.environ.get("HOME", "/tmp")
        for k, v in (term.get("env") or {}).items():
            env[str(k)] = self.env.resolve(str(v))
        shell = term.get("shell") or "/bin/bash"

        pid, fd = pty.fork()
        if pid == 0:  # child
            try:
                os.chdir(cwd)
                args = [shell, "--noprofile", "--norc", "-i"] if shell.endswith("bash") else [shell, "-f", "-i"]
                os.execve(shell, args, env)
            finally:
                os._exit(127)
        self.pid, self.fd = pid, fd
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))
        os.set_blocking(fd, False)
        loop = asyncio.get_running_loop()
        loop.add_reader(fd, self._on_readable)
        await self._wait_ready(0, 8000)

        setup = term.get("setup") or []
        timeout = int(term.get("setupTimeoutMs") or 120000)
        for cmd in setup:
            n = self._ready_count
            self._write(self.env.resolve(cmd) + "\r")
            await self._wait_ready(n, timeout)
        n = self._ready_count
        self._write("clear\r")
        await self._wait_ready(n, 8000)
        await asyncio.sleep(0.15)
        self._push_frame()
        self._painter = asyncio.create_task(self._paint_loop())

    async def close(self) -> None:
        if self._painter:
            self._painter.cancel()
        try:
            asyncio.get_running_loop().remove_reader(self.fd)
        except Exception:
            pass
        if self.pid:
            try:
                os.kill(self.pid, signal.SIGHUP)
                os.waitpid(self.pid, 0)
            except (OSError, ChildProcessError):
                pass
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
        if self._scratch:
            self._scratch.cleanup()
        self.pid, self.fd = 0, -1

    # ---------------------------------------------------------------- pty io
    def _on_readable(self) -> None:
        try:
            data = os.read(self.fd, 65536)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            data = b""
        if not data:
            try:
                asyncio.get_running_loop().remove_reader(self.fd)
            except Exception:
                pass
            return
        # A read can end in the middle of the ready marker: keep that piece for the next read, or the
        # marker is never counted and a `run` step waits for a prompt that already came back.
        data, self._partial = self._partial + data, b""
        self._ready_count += data.count(READY)
        data = data.replace(READY, b"")
        for k in range(len(READY) - 1, 0, -1):
            if data.endswith(READY[:k]):
                data, self._partial = data[:-k], data[-k:]
                break
        text = self._decoder.decode(data)
        for frm, to, whole in self.swaps:
            text = re.sub(rf"(?<![\w@.]){re.escape(frm)}(?![\w@])", to, text) if whole else text.replace(frm, to)
        self.stream.feed(text)
        self._dirty = True

    def _write(self, s: str) -> None:
        os.write(self.fd, s.encode())

    async def _wait_ready(self, since: int, timeout_ms: int, at_least: int = 1) -> None:
        deadline = time.time() + timeout_ms / 1000
        while self._ready_count < since + at_least:
            if time.time() > deadline:
                raise StepError(f"The command did not finish within {timeout_ms} ms.")
            await asyncio.sleep(0.03)

    async def _wait_regex(self, pattern: str, timeout_ms: int) -> re.Match[str]:
        rx = re.compile(pattern)
        deadline = time.time() + timeout_ms / 1000
        while True:
            m = rx.search(self._text())
            if m:
                return m
            if time.time() > deadline:
                raise StepError(f"Timed out waiting for /{pattern}/ on the terminal.")
            await asyncio.sleep(0.05)

    # ---------------------------------------------------------------- render
    def _text(self) -> str:
        return "\n".join(self.screen.display)

    def render(self) -> Image.Image:
        W, H = int(self._viewport[0] * self.scale), int(self._viewport[1] * self.scale)
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        buf = self.screen.buffer
        for y in range(self.rows):
            row = buf[y]
            py = self.pad_y + y * self.cell_h
            for x in range(self.cols):
                ch = row[x]
                fg = _color(ch.fg, FG)
                bg = _color(ch.bg, BG)
                if ch.reverse:
                    fg, bg = bg, fg
                px = self.pad_x + x * self.cell_w
                if bg != BG:
                    d.rectangle([px, py, px + self.cell_w, py + self.cell_h], fill=bg)
                if ch.data.strip():
                    font = self.font_bold if ch.bold else self.font
                    if not self._has_glyph(font, ch.data) and draw_symbol(d, ch.data, px, py, self.cell_w, self.cell_h, fg, ch.bold):
                        continue
                    d.text((px, py + self.cell_h * 0.12), ch.data, font=font, fill=fg)
        c = self.screen.cursor
        if not c.hidden:
            px = self.pad_x + c.x * self.cell_w
            py = self.pad_y + c.y * self.cell_h
            d.rectangle([px, py + 2, px + self.cell_w - 1, py + self.cell_h - 2], fill=(251, 101, 30))
        return img

    def _has_glyph(self, font: ImageFont.FreeTypeFont, ch: str) -> bool:
        """Whether the font draws ``ch`` (the bundled subset has no box drawing, ●, →, ✓…)."""
        cache = self.__dict__.setdefault("_glyphs", {})
        key = (id(font), ch)
        if key not in cache:
            cache[key] = ord(ch) < 0x2190 or _glyph_bitmap(font, ch) != _glyph_bitmap(font, "\ue000")
        return cache[key]

    def _push_frame(self) -> None:
        out = io.BytesIO()
        self.render().save(out, "JPEG", quality=90)
        self.buffer.push(out.getvalue())
        self._dirty = False

    async def _paint_loop(self) -> None:
        last = 0.0
        while True:
            await asyncio.sleep(1 / 30)
            if self._dirty or time.time() - last > 1.0:
                self._push_frame()
                last = time.time()

    def _cursor_box(self) -> Box:
        c = self.screen.cursor
        return Box(
            x=(self.pad_x + c.x * self.cell_w) / self.scale,
            y=(self.pad_y + c.y * self.cell_h) / self.scale,
            w=self.cell_w / self.scale,
            h=self.cell_h / self.scale,
        )

    def _match_box(self, pattern: str) -> Box | None:
        rx = re.compile(pattern)
        for y, line in enumerate(self.screen.display):
            m = rx.search(line)
            if m:
                return Box(
                    x=(self.pad_x + m.start() * self.cell_w) / self.scale,
                    y=(self.pad_y + y * self.cell_h) / self.scale,
                    w=max(1, m.end() - m.start()) * self.cell_w / self.scale,
                    h=self.cell_h / self.scale,
                )
        return None

    # ---------------------------------------------------------------- steps
    async def _type(self, text: str, on_camera: bool, t_base: float) -> list[float]:
        stamps = []
        if not on_camera:
            self._write(text)
            return stamps
        for ch in text:
            stamps.append(round(time.time() - t_base, 3))
            self._write(ch)
            await asyncio.sleep(0.045)
        return stamps

    async def _do(self, step: Step, idx: int, t_base: float, on_camera: bool) -> StepEvent:
        a = step.action.lower()
        value = step.value or ""
        if on_camera and ENV_REF.search(value):
            raise StepError("Typing a $env: value on camera is refused. Put it in terminal.env or a setup command.")
        value = self.env.resolve(value)
        t_start = time.time()
        keystrokes: list[float] = []
        key_display = None
        box: Box | None = None
        t_act = None
        if a == "type":
            box = self._cursor_box()
            keystrokes = await self._type(value, on_camera, t_base)
        elif a == "press":
            seq = key_sequence(value)
            t_act = time.time()
            n = self._ready_count
            self._write(seq)
            key_display = " ".join(KEY_SYMBOLS.get(k, k.upper() if len(k) == 1 else k) for k in value.split("+"))
            if value == "Enter":
                try:
                    await self._wait_ready(n, step.ms or 2500)
                except StepError:
                    pass
        elif a == "run":
            if not value:
                raise StepError("run needs a value: the command to run.")
            box = self._cursor_box()
            keystrokes = await self._type(value, on_camera, t_base)
            await asyncio.sleep(0.25 if on_camera else 0)
            n = self._ready_count
            t_act = time.time()
            self._write("\r")
            timeout = step.ms or 30000
            if step.until:
                await self._wait_regex(step.until, timeout)
            else:
                await self._wait_ready(n, timeout)
        elif a == "wait_for":
            if not value:
                raise StepError("wait_for needs a value: a regex the screen must match.")
            await self._wait_regex(value, step.ms or 15000)
            box = self._match_box(value)
        elif a == "wait":
            await asyncio.sleep(min(step.ms or 800, 15000) / 1000)
        else:
            raise StepError(f"Unknown terminal action {step.action!r}. Use type, press, run, wait_for or wait.")
        await asyncio.sleep(0.12)
        return StepEvent(
            index=idx, action=a, intent=step.intent,
            t_start=max(0.0, t_start - t_base), t_end=max(0.0, time.time() - t_base),
            t_act=max(0.0, t_act - t_base) if t_act else None,
            box=box, point=box.center if box else None, key_display=key_display, keystrokes=keystrokes,
        )

    async def run_beat(self, steps: list[Step], focus: Target | None) -> BeatResult:
        self._push_frame()
        t0 = self.buffer.open_window()
        events: list[StepEvent] = []
        try:
            await asyncio.sleep(0.3)
            for i, s in enumerate(steps):
                events.append(await self._do(s, i, t0, on_camera=True))
            await asyncio.sleep(0.9 if steps else 1.4)
        except Exception:
            self.buffer.close_window()
            raise
        self._push_frame()
        t1 = time.time()
        start, times, frames = self.buffer.close_window()
        focus_box = None
        if focus and focus.match:
            focus_box = self._match_box(focus.match)
        return BeatResult(t0=start, t1=t1, times=times, frames=frames, steps=events,
                          screen_text=self._text(), focus=focus_box, url_path=None)

    async def run_off_camera(self, steps: list[Step]) -> None:
        for i, s in enumerate(steps):
            await self._do(s, i, time.time(), on_camera=False)

    async def screenshot(self, max_width: int = 1100) -> bytes:
        img = self.render()
        img = img.resize((max_width, int(img.height * max_width / img.width)), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=72)
        return out.getvalue()

    async def outline(self) -> str:
        lines = [ln.rstrip() for ln in self.screen.display]
        while lines and not lines[-1]:
            lines.pop()
        return "Terminal screen:\n" + "\n".join(lines)

    async def screen_text(self) -> str:
        return self._text()

    async def apply_swaps(self, swaps: list[tuple[str, str]], whole_words: bool = True) -> int:
        for frm, to in swaps:
            if frm and frm != to:
                self.swaps.append((frm, to, whole_words))
        return len(self.swaps)
