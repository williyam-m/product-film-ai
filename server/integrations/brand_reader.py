"""Read a brand's logo, colours and fonts from its website."""

from __future__ import annotations

import colorsys
import io
import re
from collections import Counter
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from PIL import Image

from . import fetch

HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGBF = re.compile(r"rgba?\(\s*(\d{1,3})[ ,]+(\d{1,3})[ ,]+(\d{1,3})")
FONT = re.compile(r"font-family\s*:\s*([^;}{]+)")
GENERIC = {"sans-serif", "serif", "monospace", "system-ui", "ui-sans-serif", "ui-serif", "ui-monospace", "inherit",
           "initial", "-apple-system", "blinkmacsystemfont", "segoe ui", "roboto", "helvetica", "arial", "apple color emoji",
           "segoe ui emoji", "segoe ui symbol", "noto color emoji", "var", "cursive", "emoji", "helvetica neue"}


def _norm_hex(h: str) -> str:
    h = h.lstrip("#").lower()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _saturation(h: str) -> tuple[float, float]:
    r, g, b = (c / 255 for c in _rgb(h))
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    return ss, ll


def pick_colors(css: str, theme_color: str | None = None) -> dict:
    counts: Counter[str] = Counter()
    for m in HEX.finditer(css):
        counts[_norm_hex(m.group(0))] += 1
    for m in RGBF.finditer(css):
        r, g, b = (min(255, int(x)) for x in m.groups())
        counts[f"#{r:02x}{g:02x}{b:02x}"] += 1
    vivid = [(c, n) for c, n in counts.most_common(60) if _saturation(c)[0] > 0.45 and 0.25 < _saturation(c)[1] < 0.7]
    primary = _norm_hex(theme_color) if theme_color and HEX.fullmatch(theme_color.strip()) else (vivid[0][0] if vivid else "#fb651e")
    darks = [c for c, _ in counts.most_common(60) if _saturation(c)[1] < 0.2]
    lights = [c for c, _ in counts.most_common(60) if _saturation(c)[1] > 0.93]
    text = darks[0] if darks else "#16140f"
    background = lights[0] if lights else "#f5f5ee"
    accent = next((c for c, _ in vivid if c != primary), text)
    return {"primary": primary, "accent": accent, "background": background, "text": text}


def pick_fonts(css: str) -> dict:
    counts: Counter[str] = Counter()
    for m in FONT.finditer(css):
        for fam in m.group(1).split(","):
            f = fam.strip().strip("'\"").strip()
            if f and f.lower() not in GENERIC and not f.lower().startswith("var(") and len(f) < 40:
                counts[f] += 1
                break
    fams = [f for f, _ in counts.most_common(4)]
    return {"heading": fams[0] if fams else "Source Serif 4", "body": fams[1] if len(fams) > 1 else (fams[0] if fams else "Inter")}


def _logo_candidates(soup: BeautifulSoup, base: str) -> list[str]:
    out = []
    for img in soup.find_all("img"):
        attrs = " ".join([img.get("alt", ""), " ".join(img.get("class", [])), img.get("id", ""), img.get("src", "")]).lower()
        if "logo" in attrs and img.get("src"):
            out.append(urljoin(base, img["src"]))
    for want in ("apple-touch-icon", "icon", "shortcut icon"):
        for link in soup.find_all("link", rel=lambda r, want=want: r and want in " ".join(r).lower()):
            if link.get("href"):
                out.append(urljoin(base, link["href"]))
    og = soup.find("meta", property="og:logo") or soup.find("meta", attrs={"name": "og:logo"})
    if og and og.get("content"):
        out.insert(0, urljoin(base, og["content"]))
    out.append(urljoin(base, "/favicon.ico"))
    return out


def _to_png(data: bytes, ctype: str) -> bytes | None:
    if "svg" in ctype or data.lstrip()[:5] in (b"<svg ", b"<?xml"):
        return None  # Pillow cannot rasterise SVG; keep looking
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        im = im.convert("RGBA")
        if im.width < 16:
            return None
        out = io.BytesIO()
        im.save(out, "PNG")
        return out.getvalue()
    except Exception:
        return None


def read_site(url: str) -> dict:
    resp = fetch.get(url)
    if resp.status_code >= 400:
        raise fetch.FetchError(f"{url} answered {resp.status_code}")
    html = resp.text.replace("\x00", "")  # PostgreSQL stores no NUL (the name and fonts are read from here)
    soup = BeautifulSoup(html, "html.parser")
    css = "\n".join(s.get_text() for s in soup.find_all("style"))
    css += "\n".join(t.get("style", "") for t in soup.find_all(style=True))
    for link in soup.find_all("link", rel=lambda r: r and "stylesheet" in r)[:4]:
        href = link.get("href")
        if not href:
            continue
        try:
            r = fetch.get(urljoin(url, href), timeout=10)
            if r.status_code < 400:
                css += "\n" + r.text[:800_000]
        except fetch.FetchError:
            continue
    theme = soup.find("meta", attrs={"name": "theme-color"})
    name = None
    for sel in (("meta", {"property": "og:site_name"}), ("meta", {"name": "application-name"})):
        tag = soup.find(*sel)
        if tag and tag.get("content"):
            name = tag["content"].strip()
            break
    if not name and soup.title and soup.title.string:
        name = re.split(r"[|\-–—:]", soup.title.string)[0].strip()
    logo_png = None
    for cand in _logo_candidates(soup, url)[:6]:
        try:
            r = fetch.get(cand, timeout=10)
        except fetch.FetchError:
            continue
        if r.status_code < 400:
            logo_png = _to_png(r.content, r.headers.get("content-type", ""))
            if logo_png:
                break
    return {
        "name": (name or "")[:120],
        "colors": pick_colors(css, theme.get("content") if theme else None),
        "fonts": pick_fonts(css),
        "logo_png": logo_png,
    }
