"""Font files for a brand's fonts, so the cards and captions are set in the product's typeface.

The bundled fonts (Inter, Source Serif 4, JetBrains Mono) are used as they are. Any other family
is looked up on Google Fonts, one request per weight, and the files are cached under
``PFA_VAR_DIR/font-cache``. A family Google Fonts does not have (a licensed or in-house font)
falls back to the bundled fonts, and that is remembered for a day so renders do not keep asking.
Set ``PFA_BRAND_FONTS=false`` to never fetch fonts (offline servers).
"""

from __future__ import annotations

import io
import logging
import re
import time
from pathlib import Path
from urllib.parse import quote_plus

from django.conf import settings

log = logging.getLogger(__name__)

WEIGHTS = (400, 600, 700)
MISS_TTL = 24 * 3600
FACE = re.compile(r"@font-face\s*{([^}]*)}", re.S)
FACE_WEIGHT = re.compile(r"font-weight:\s*(\d+)")
FACE_URL = re.compile(r"src:\s*url\(([^)]+)\)")
FACE_RANGE = re.compile(r"unicode-range:\s*([^;]+)")
FONT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,59}$")


def _bundled() -> dict[str, dict[int, Path]]:
    from .engine.fonts import FONT_DIR

    return {
        "inter": {400: FONT_DIR / "Inter-Regular.ttf", 600: FONT_DIR / "Inter-SemiBold.ttf", 700: FONT_DIR / "Inter-Bold.ttf"},
        "source serif 4": {500: FONT_DIR / "SourceSerif4-Medium.ttf", 600: FONT_DIR / "SourceSerif4-SemiBold.ttf"},
        "jetbrains mono": {400: FONT_DIR / "JetBrainsMono-Regular.ttf", 700: FONT_DIR / "JetBrainsMono-Bold.ttf"},
    }


def cache_dir() -> Path:
    return Path(settings.VAR_DIR) / "font-cache"


def _slug(family: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", family.lower()).strip("-") or "font"


def _valid_font(data: bytes) -> bool:
    from PIL import ImageFont

    try:
        ImageFont.truetype(io.BytesIO(data), 24).getlength("Aa")
        return True
    except Exception:
        return False


def _face_url(css: str, weight: int | None) -> str | None:
    """The file for ``weight`` in a Google Fonts stylesheet, preferring the Latin face."""
    best = None
    for block in FACE.findall(css):
        w = FACE_WEIGHT.search(block)
        u = FACE_URL.search(block)
        if not u or (weight is not None and w and int(w.group(1)) != weight):
            continue
        rng = FACE_RANGE.search(block)
        url = u.group(1).strip("'\" ")
        if not rng or "U+0000" in rng.group(1).upper():
            return url
        best = best or url
    return best


def _download(family: str, weight: int | None) -> bytes | None:
    from integrations import fetch

    spec = quote_plus(family) + (f":wght@{weight}" if weight else "")
    try:
        r = fetch.get(f"https://fonts.googleapis.com/css2?family={spec}&display=swap", timeout=10)
        if r.status_code >= 400:
            return None
        url = _face_url(r.text, weight)
        if not url or not url.startswith("https://"):
            return None
        f = fetch.get(url, timeout=20)
        if f.status_code >= 400 or not _valid_font(f.content):
            return None
        return f.content
    except Exception as exc:  # noqa: BLE001 - network or decoding trouble: fall back to the bundled fonts
        log.info("Could not fetch the font %s %s: %s", family, weight, exc)
        return None


def family_files(family: str | None) -> dict[int, Path]:
    """Weight -> font file for ``family``; empty when it can be found nowhere."""
    if not family or not FONT_NAME.match(family):
        return {}
    bundled = _bundled().get(family.lower())
    if bundled:
        return bundled
    folder = cache_dir() / _slug(family)
    have = {int(p.stem): p for p in folder.glob("[0-9]*.ttf")} if folder.exists() else {}
    miss = folder / ".missing"
    if have and all(w in have for w in WEIGHTS):
        return have
    if miss.exists() and time.time() - miss.stat().st_mtime < MISS_TTL:
        return have
    if not getattr(settings, "PFA_BRAND_FONTS", True):
        return have
    folder.mkdir(parents=True, exist_ok=True)
    for w in WEIGHTS:
        if w in have:
            continue
        data = _download(family, w)
        if data:
            tmp = folder / f".{w}.tmp"
            tmp.write_bytes(data)
            tmp.replace(folder / f"{w}.ttf")
            have[w] = folder / f"{w}.ttf"
    if not have:
        data = _download(family, None)  # a family with one weight answers only a plain request
        if data:
            (folder / "400.ttf").write_bytes(data)
            have[400] = folder / "400.ttf"
    if not all(w in have for w in WEIGHTS):
        miss.touch()
    return have


def nearest(files: dict[int, Path], weight: int) -> str | None:
    if not files:
        return None
    return str(files[min(files, key=lambda w: (abs(w - weight), -w))])


def files_for(fonts: dict, heading_weight: int | None = None) -> dict:
    """Paths for the render engine's font roles. Roles left out use the bundled fonts."""
    heading, body = fonts.get("heading"), fonts.get("body")
    roles: dict[str, str] = {"heading_family": heading or "", "body_family": body or ""}
    if body and body.lower() != "inter":
        files = family_files(body)
        if files:
            roles.update({"sans": nearest(files, 400), "sans-semibold": nearest(files, 600), "sans-bold": nearest(files, 700)})
    if heading and heading.lower() != "source serif 4":
        files = family_files(heading)
        if files:
            w = heading_weight or 600
            roles.update({"serif": nearest(files, w), "serif-semibold": nearest(files, max(w, 600))})
    return {k: v for k, v in roles.items() if v}
