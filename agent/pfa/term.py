"""Terminal output for ``pfa``: Super mode (the default), plain text, or JSON.

**Super mode** paints with the web app's design tokens (``web/src/styles.css``), so the terminal
reads like the product: YC orange for kickers, ids, actions and progress; status pills in the web
app's soft fills (the same labels and classes as ``StatusPill.tsx``); warm muted grey for anything
secondary; bold headlines. Body text keeps the terminal's own colour, so it reads on dark and light
themes alike. Fonts are the terminal's: the web app's serif and sans have no terminal equivalent.

**Plain** is the same layout without colour (pipes, ``NO_COLOR``, ``TERM=dumb``, ``--plain``).
**JSON** prints the API's answer as is (``--json``), for scripts and coding agents.

``PFA_STYLE=super|plain|json`` picks a mode for every command; ``FORCE_COLOR`` keeps Super mode
in a pipe.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Sequence
from datetime import UTC, datetime

# The web app's design tokens (web/src/styles.css :root).
PALETTE = {
    "orange": "#fb651e",
    "orange_dark": "#e2540f",
    "orange_soft": "#fff1e8",
    "ink": "#16140f",
    "ink_2": "#3a372f",
    "muted": "#8a8575",
    "line": "#e6e4dc",
    "line_2": "#d8d5ca",
    "cream": "#f5f5ee",
    "paper": "#fdfdf8",
    "green": "#1f8f4e",
    "green_soft": "#e8f6ea",
    "red": "#d0021b",
    "red_soft": "#fde8e8",
    "amber": "#b77400",
    "amber_soft": "#fdf3dc",
    "pill": "#efede5",
}

# StatusPill.tsx: what each status says, and which pill colour it wears.
LABELS = {
    "ready": "Ready", "rendering": "Rendering", "queued": "Queued", "failed": "Failed", "stale": "Out of date",
    "draft": "Draft", "awaiting_publish": "Waiting to publish", "sent": "Sent", "scheduled": "Scheduled",
    "continuing": "Recording", "waiting": "Waiting for you", "blocked": "Stuck", "done": "Done",
    "running": "Recording", "succeeded": "Film uploaded", "skipped": "Skipped", "cancelled": "Stopped",
    "online": "Online", "offline": "Offline", "disabled": "Paused",
}
CLASSES = {
    "scheduled": "rendering", "running": "rendering", "continuing": "ready", "sent": "ready", "done": "ready",
    "succeeded": "ready", "online": "ready", "waiting": "stale", "disabled": "stale", "blocked": "failed",
    "offline": "failed", "skipped": "draft", "cancelled": "draft",
}
# styles.css .pill.<class>: (text colour, fill)
PILLS = {
    "ready": ("green", "green_soft"),
    "rendering": ("orange_dark", "orange_soft"),
    "queued": ("orange_dark", "orange_soft"),
    "failed": ("red", "red_soft"),
    "stale": ("amber", "amber_soft"),
    "awaiting_publish": ("amber", "amber_soft"),
}
PILL_DEFAULT = ("ink_2", "pill")

SUPER, PLAIN, JSON = "super", "plain", "json"
MODES = (SUPER, PLAIN, JSON)
_mode: str | None = None
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


# ---------------------------------------------------------------------------- mode
def configure(*, json_out: bool = False, plain: bool = False) -> None:
    """Set the mode from command-line flags (None: decide from the environment)."""
    global _mode
    _mode = JSON if json_out else PLAIN if plain else None


def _auto() -> str:
    env = (os.environ.get("PFA_STYLE") or "").strip().lower()
    if env in MODES:
        return env
    if os.environ.get("NO_COLOR"):
        return PLAIN
    if os.environ.get("FORCE_COLOR"):
        return SUPER
    if os.environ.get("TERM") == "dumb" or not sys.stdout.isatty():
        return PLAIN
    return SUPER


def mode() -> str:
    return _mode or _auto()


def is_json() -> bool:
    return mode() == JSON


def colored() -> bool:
    return mode() == SUPER


# ---------------------------------------------------------------------------- colour
def _truecolor() -> bool:
    if os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        return True
    return os.environ.get("TERM_PROGRAM", "") in ("iTerm.app", "vscode", "WezTerm", "ghostty", "Hyper", "Apple_Terminal")


def _rgb(value: str) -> tuple[int, int, int]:
    h = value.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def xterm256(r: int, g: int, b: int) -> int:
    """The nearest xterm-256 colour (6x6x6 cube or grey ramp), for terminals without truecolor."""
    levels = [0, 95, 135, 175, 215, 255]

    def q(v: int) -> int:
        return 0 if v < 48 else 1 if v < 115 else (v - 35) // 40

    ri, gi, bi = q(r), q(g), q(b)
    cube = 16 + 36 * ri + 6 * gi + bi
    d_cube = (levels[ri] - r) ** 2 + (levels[gi] - g) ** 2 + (levels[bi] - b) ** 2
    grey = max(0, min(23, round(((r + g + b) / 3 - 8) / 10)))
    gv = 8 + grey * 10
    d_grey = (gv - r) ** 2 + (gv - g) ** 2 + (gv - b) ** 2
    return cube if d_cube <= d_grey else 232 + grey


def _sgr(color: str, background: bool) -> str:
    r, g, b = _rgb(PALETTE.get(color, color))
    base = 48 if background else 38
    return f"{base};2;{r};{g};{b}" if _truecolor() else f"{base};5;{xterm256(r, g, b)}"


def paint(text: str, fg: str | None = None, bg: str | None = None, *, bold: bool = False, italic: bool = False,
          underline: bool = False) -> str:
    """``text`` in a palette colour (a token name or #rrggbb). Plain and JSON modes leave it as is."""
    if not colored() or not text:
        return text
    codes = []
    if bold:
        codes.append("1")
    if italic:
        codes.append("3")
    if underline:
        codes.append("4")
    if fg:
        codes.append(_sgr(fg, False))
    if bg:
        codes.append(_sgr(bg, True))
    return f"\x1b[{';'.join(codes)}m{text}\x1b[0m" if codes else text


def strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def visible_len(text: str) -> int:
    return len(strip_ansi(text))


def width() -> int:
    return shutil.get_terminal_size((100, 24)).columns


# ---------------------------------------------------------------------------- pieces
def brandmark() -> str:
    """The web app's brandmark: an orange ▶ and the name."""
    return paint("▶", "orange", bold=True) + " " + paint("product-film-ai", bold=True) if colored() else "product-film-ai"


def kicker(text: str) -> str:
    """styles.css .kicker: orange, bold, upper case."""
    return paint(text.upper(), "orange", bold=True)


def strong(text: str) -> str:
    return paint(text, bold=True)


def muted(text: str) -> str:
    return paint(text, "muted")


def accent(text: str) -> str:
    return paint(text, "orange")


def link(text: str) -> str:
    return paint(text, "orange", underline=True)


def swatch(hex_color: str) -> str:
    """A small block of a colour (a brand's own colours on Brand & look)."""
    if not colored() or not re.match(r"^#[0-9a-fA-F]{6}$", hex_color or ""):
        return ""
    return paint("   ", bg=hex_color) + " "


def pill(status: str | None, label: str | None = None) -> str:
    status = status or ""
    text = label or LABELS.get(status) or (status.replace("_", " ") if status else "–")
    if not colored():
        return f"[{text}]"
    fg, bg = PILLS.get(CLASSES.get(status, status), PILL_DEFAULT)
    return paint(f" ● {text} ", fg, bg, bold=True)


def progress(fraction: float | None, stage: str = "", bar: int = 28) -> str:
    f = max(0.0, min(1.0, float(fraction or 0)))
    done = round(f * bar)
    pct = f"{round(f * 100):>3}%"
    if colored():
        return paint("━" * done, "orange") + paint("━" * (bar - done), "line_2") + f" {pct}  " + muted(stage)
    return f"[{'#' * done}{'-' * (bar - done)}] {pct}  {stage}".rstrip()


# ---------------------------------------------------------------------------- blocks
def out(text: str = "") -> None:
    print(text)


def header(title: str, kicker_text: str | None = None, subtitle: str | None = None) -> None:
    """A page head: kicker, headline, a muted line."""
    if kicker_text:
        print(kicker(kicker_text))
    print(strong(title))
    if subtitle:
        print(muted(subtitle))
    print()


def section(title: str) -> None:
    """A card heading with a rule under it."""
    print()
    if colored():
        print(strong(title))
        print(paint("─" * max(len(title), min(width(), 60)), "line_2"))
    else:
        print(f"## {title}")


def kv(pairs: Sequence[tuple[str, object]]) -> None:
    rows = [(k, "–" if v in (None, "", []) else str(v)) for k, v in pairs]
    if not rows:
        return
    pad = max(len(k) for k, _ in rows)
    for k, v in rows:
        print(f"{muted(k.ljust(pad))}  {v}")


def code(text: str) -> None:
    """A code block (styles.css pre.code): an orange rule on the left in Super mode, raw text otherwise."""
    if not colored():
        print(text)
        return
    bar = paint("│", "orange")
    for line in text.splitlines() or [""]:
        print(f"{bar} {line}")


def notice(text: str, kind: str = "info") -> None:
    """styles.css .notice: orange for a note, green when it is good news, red for an error."""
    if colored():
        color = {"ok": "green", "err": "red"}.get(kind, "orange")
        print(paint("▌", color) + " " + text)
    else:
        print({"ok": "OK: ", "err": "Error: "}.get(kind, "Note: ") + text)


def success(text: str) -> None:
    if is_json():
        return
    print((paint("✓", "green", bold=True) + " " if colored() else "") + text)


def error(text: str) -> None:
    prefix = paint("✗", "red", bold=True) + " " if colored() and sys.stderr.isatty() else "Error: "
    print(prefix + text, file=sys.stderr)


def empty(text: str) -> None:
    print(muted(text))


def out_json(data: object) -> None:
    print(json.dumps(data, indent=2, default=str, ensure_ascii=False))


def _truncate(text: str, n: int) -> str:
    if len(text) <= n:
        return text
    return text[: max(1, n - 1)] + "…"


def table(headers: Sequence[str], rows: Sequence[Sequence[object]], flex: int | None = None) -> None:
    """A table like the web app's (styles.css table.t): muted upper-case headings and a rule.

    ``flex`` names the column that gives way when the table is wider than the terminal (default: the widest).
    """
    cells = [["–" if c in (None, "") else str(c) for c in r] for r in rows]
    if not cells:
        return
    n = len(headers)
    widths = [max([len(h)] + [visible_len(r[i]) for r in cells]) for i, h in enumerate(headers)]
    gap = 2
    total = sum(widths) + gap * (n - 1)
    room = width()
    if total > room:
        col = flex if flex is not None else max(range(n), key=lambda i: widths[i])
        widths[col] = max(12, widths[col] - (total - room))
        for r in cells:
            if "\x1b[" not in r[col]:
                r[col] = _truncate(r[col], widths[col])
    head = (" " * gap).join(h.upper().ljust(widths[i]) for i, h in enumerate(headers)).rstrip()
    print(muted(head))
    rule = "─" if colored() else "-"
    print(paint(rule * min(room, sum(widths) + gap * (n - 1)), "line_2"))
    for r in cells:
        parts = [c + " " * max(0, widths[i] - visible_len(c)) for i, c in enumerate(r)]
        print((" " * gap).join(parts).rstrip())


# ---------------------------------------------------------------------------- formats
def fmt_time(seconds: float | None) -> str:
    """0:48, like the web app's fmtTime."""
    s = max(0.0, float(seconds or 0))
    return f"{int(s // 60)}:{int(s % 60):02d}"


def _parse(iso: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def ago(iso: str | None) -> str:
    """just now, 5m ago, 3h ago, 2d ago (the web app's ago)."""
    if not iso:
        return "never"
    dt = _parse(iso)
    if not dt:
        return str(iso)
    d = (datetime.now(UTC) - dt).total_seconds()
    if d < 60:
        return "just now"
    if d < 3600:
        return f"{int(d // 60)}m ago"
    if d < 86400:
        return f"{int(d // 3600)}h ago"
    return f"{int(d // 86400)}d ago"


def local_time(iso: str | None) -> str:
    """An ISO timestamp in this machine's time zone, to the minute."""
    if not iso:
        return "–"
    dt = _parse(iso)
    return dt.astimezone().strftime("%Y-%m-%d %H:%M") if dt else str(iso)
