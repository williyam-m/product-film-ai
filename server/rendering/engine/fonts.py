"""Bundled OFL fonts, with symbol fallback for key caps (⌘ ⇧ ⌥ ↵...)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

FONT_DIR = Path(__file__).resolve().parents[2] / "rendering_assets" / "fonts"

FILES = {
    "sans": "Inter-Regular.ttf",
    "sans-semibold": "Inter-SemiBold.ttf",
    "sans-bold": "Inter-Bold.ttf",
    "serif": "SourceSerif4-Medium.ttf",
    "serif-semibold": "SourceSerif4-SemiBold.ttf",
    "mono": "JetBrainsMono-Regular.ttf",
    "mono-bold": "JetBrainsMono-Bold.ttf",
}

SYMBOL_FALLBACKS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Apple Symbols.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]

KEY_WORDS = {"⌘": "Cmd", "⌃": "Ctrl", "⌥": "Opt", "⇧": "Shift", "↵": "Enter", "⌫": "Del", "⇥": "Tab", "⌦": "Del",
             "↑": "Up", "↓": "Down", "←": "Left", "→": "Right"}


@lru_cache(maxsize=64)
def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / FILES[name]), size)


def _missing(f: ImageFont.FreeTypeFont, ch: str) -> bool:
    try:
        return f.getmask(ch).tobytes() == f.getmask("\ue000").tobytes()
    except Exception:
        return True


@lru_cache(maxsize=16)
def symbol_font(size: int) -> ImageFont.FreeTypeFont | None:
    for p in SYMBOL_FALLBACKS:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return None


def key_text(text: str, f: ImageFont.FreeTypeFont) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """Split key-cap text into runs, each with a font that has its glyphs."""
    runs: list[tuple[str, ImageFont.FreeTypeFont]] = []
    sym = symbol_font(f.size)
    for ch in text:
        use = f
        out = ch
        if ch.strip() and _missing(f, ch):
            if sym is not None and not _missing(sym, ch):
                use = sym
            else:
                out = KEY_WORDS.get(ch, ch)
        if runs and runs[-1][1] is use:
            runs[-1] = (runs[-1][0] + out, use)
        else:
            runs.append((out, use))
    return runs
