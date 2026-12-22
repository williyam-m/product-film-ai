"""Which colours, fonts and design details a film is cut in.

Each value comes from the first of these that has it:

1. **You**: a value someone set by hand on the Brand page, ``pfa brand set`` or the API. It is
   "locked" and nothing learned replaces it.
2. **The app**: what the recorder read from the live product while it filmed this take (computed
   styles, so CSS variables, Tailwind and CSS-in-JS resolve to what was on screen), else what the
   brand's most recent take with a look learned.
3. **The website**: what the brand reader found on the brand's website.
4. **Defaults**: product-film-ai's own look.

Pure functions, no Django: the render pipeline, the API and the tests share them.
"""

from __future__ import annotations

import re

from pfa.direction import product_name

COLOR_KEYS = ("primary", "accent", "background", "text")
FONT_KEYS = ("heading", "body")
DESIGN_KEYS = ("radius", "heading_weight")
# The key each brand value has in a take's ``look`` (the manifest names fonts heading_font, body_font).
LOOK_KEY = {**{f"colors.{k}": k for k in COLOR_KEYS}, "fonts.heading": "heading_font", "fonts.body": "body_font",
            "design.radius": "radius", "design.heading_weight": "heading_weight"}
LOCKABLE = tuple(f"colors.{k}" for k in COLOR_KEYS) + tuple(f"fonts.{k}" for k in FONT_KEYS)

DEFAULT_COLORS = {"primary": "#fb651e", "accent": "#16140f", "background": "#f5f5ee", "text": "#16140f"}
DEFAULT_FONTS = {"heading": "Source Serif 4", "body": "Inter"}


def resolve(colors: dict | None, fonts: dict | None, locked: list | None, learned: dict | None,
            take_look: dict | None = None) -> dict:
    """The effective look, and where each value came from (``you``, ``app``, ``website``, ``default``)."""
    colors = colors or {}
    fonts = fonts or {}
    locked_set = set(locked or [])
    app = {**(learned or {}), **{k: v for k, v in (take_look or {}).items() if v not in (None, "")}}
    # A missing vivid swatch on an otherwise high-contrast neutral screen is useful
    # evidence. Do not borrow an accent from a different take or the orange default.
    sample = take_look or learned or {}
    bg, ink = _neutral(sample.get("background")), _neutral(sample.get("text"))
    if (bg is not None and ink is not None and abs(bg - ink) >= 150
            and all(not sample.get(k) or _neutral(sample[k]) is not None for k in ("primary", "accent"))):
        for k in ("primary", "accent"):
            app[k] = sample.get(k) or sample["text"]
    out: dict = {"colors": {}, "fonts": {}, "design": {}, "sources": {}}

    def pick(key: str, saved, default):
        section, name = key.split(".", 1)
        if key in locked_set and saved not in (None, ""):
            value, src = saved, "you"
        elif app.get(LOOK_KEY[key]) not in (None, ""):
            value, src = app[LOOK_KEY[key]], "app"
        elif saved not in (None, "") and saved != default:
            value, src = saved, "website"
        else:
            value, src = default, "default"
        out[section][name] = value
        out["sources"][key] = src

    for k in COLOR_KEYS:
        pick(f"colors.{k}", colors.get(k), DEFAULT_COLORS[k])
    for k in FONT_KEYS:
        pick(f"fonts.{k}", fonts.get(k), DEFAULT_FONTS[k])
    for k in DESIGN_KEYS:
        pick(f"design.{k}", None, None)
    return out


def clean_look(look: dict | None) -> dict:
    """The non-empty values of a take's look, under the manifest's key names."""
    return {k: v for k, v in (look or {}).items() if k in LOOK_KEY.values() and v not in (None, "")}


def _neutral(value):
    if not isinstance(value, str) or not re.fullmatch("#[0-9a-fA-F]{6}", value):
        return None
    channels = bytes.fromhex(value[1:])
    return channels[0] if max(channels) - min(channels) <= 5 else None


def film_look(brand, manifest: dict, edits: dict) -> dict:
    """Resolve this film independently of any previous product in the workspace."""
    mode = edits.get("palette", "auto")
    take = clean_look(manifest.get("look"))
    look = brand.resolved_look(take)
    name = (edits.get("product_name") or "").strip() or product_name(manifest, brand.name)
    if mode == "brand":
        look["colors"] = {**DEFAULT_COLORS, **(brand.colors or {})}
    if mode == "monochrome":
        look["colors"] = {"primary": "#0a0a0a", "accent": "#181818", "background": "#ffffff", "text": "#0a0a0a"}
    colors = look["colors"]
    mono = all(_neutral(colors[k]) is not None for k in COLOR_KEYS)
    look["identity"] = {"name": name, "primary": colors["primary"], "monochrome": mono}
    return look
