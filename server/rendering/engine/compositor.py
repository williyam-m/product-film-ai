"""Frame compositor: window frame, camera, cursor, clicks, highlights, callouts, key caps,
captions, chapters, camera bubble, and the title and end cards.

Footage is sampled straight from its HiDPI source for whatever the camera shows, so zoomed
shots stay sharp. Every overlay is drawn in output space at a constant size.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .fonts import font, key_text
from .graphics import Reveal, fit, progress
from .motion import Layout, Plan
from .style import RGB, BrandLook, mix, on_color
from .timeline import Timeline

BILINEAR = Image.Resampling.BILINEAR
LANCZOS = Image.Resampling.LANCZOS


def _ease_out(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def _alpha(img: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return img
    r, g, b, al = img.split()
    al = al.point(lambda v: int(v * max(0.0, a)))
    return Image.merge("RGBA", (r, g, b, al))


@dataclass
class Assets:
    layout: Layout
    look: BrandLook
    out: tuple[int, int]
    frame: str
    display_host: str
    title: str
    kicker: str
    subtitle: str
    cta_label: str
    cta_url: str
    app_name: str
    footage_size: tuple[int, int]
    statics: dict[str, Image.Image] = field(default_factory=dict)
    content_mask: Image.Image | None = None
    title_layers: list[tuple[Image.Image, tuple[int, int], float]] | None = None
    end_layers: list[tuple[Image.Image, tuple[int, int], float]] | None = None
    card_bg: Image.Image | None = None
    caption_cache: dict[str, Image.Image] = field(default_factory=dict)
    callout_cache: dict[str, Image.Image] = field(default_factory=dict)
    keycap_cache: dict[str, Image.Image] = field(default_factory=dict)
    chapter_cache: dict[str, Image.Image] = field(default_factory=dict)

    @property
    def u(self) -> float:
        return self.out[0] / 1920


# ------------------------------------------------------------------------------- backgrounds
def background(look: BrandLook, size: tuple[int, int]) -> Image.Image:
    w, h = size
    mode = look.style.get("background") or "brand"
    if look.monochrome:
        return Image.new("RGB", size, look.ink if mode == "dark" or look.is_dark_theme else (245, 245, 245))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = (xx / w * 0.6 + yy / h * 0.4)[..., None]
    if mode == "dark":
        a = np.array(look.ink, np.float32)
        b = np.array(mix(look.ink, look.primary, 0.22), np.float32)
    elif mode == "light":
        a = np.array(look.background, np.float32)
        b = np.array(mix(look.background, (255, 255, 255), 0.6), np.float32)
    else:
        a = np.array(mix(look.primary, look.background, 0.80), np.float32)
        b = np.array(mix(look.primary, look.background, 0.55), np.float32)
    img = a * (1 - t) + b * t
    # soft radial glow, top-left
    d = np.sqrt((xx - w * 0.2) ** 2 + (yy - h * 0.1) ** 2) / (w * 0.9)
    glow = np.clip(1 - d, 0, 1)[..., None] ** 2 * 26
    img = np.clip(img + glow, 0, 255).astype(np.uint8)
    return Image.fromarray(img, "RGB")


def _rounded_mask(size: tuple[int, int], box: tuple[float, float, float, float], r: float) -> Image.Image:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle(box, radius=r, fill=255)
    return m


def _lock_icon(d: ImageDraw.ImageDraw, x: float, y: float, s: float, color: RGB) -> None:
    d.rounded_rectangle([x, y + s * 0.45, x + s * 0.8, y + s], radius=s * 0.12, fill=color)
    d.arc([x + s * 0.15, y, x + s * 0.65, y + s * 0.8], 180, 360, fill=color, width=max(1, int(s * 0.12)))


def build_static(A: Assets, url_path: str | None) -> Image.Image:
    key = "window:" + (url_path or "")
    if key in A.statics:
        return A.statics[key]
    L = A.layout
    W, H = A.out
    base = A.statics.get("__bg__")
    if base is None:
        base = background(A.look, (W, H))
        # shadow
        sh = Image.new("L", (W, H), 0)
        r = 14 * A.u
        off = 18 * A.u
        ImageDraw.Draw(sh).rounded_rectangle(
            [L.win_x, L.win_y + off, L.win_x + L.win_w, L.win_y + L.win_h + off], radius=r, fill=120
        )
        sh = sh.filter(ImageFilter.GaussianBlur(28 * A.u))
        dark = Image.new("RGB", (W, H), (12, 12, 12) if A.look.monochrome else (12, 10, 6))
        base = Image.composite(dark, base, sh)
        A.statics["__bg__"] = base
        A.content_mask = _rounded_mask(
            (W, H), (L.win_x, L.win_y, L.win_x + L.win_w - 1, L.win_y + L.win_h - 1), r
        )
        # Content area only (window mask minus toolbar)
        cm = A.content_mask.copy()
        ImageDraw.Draw(cm).rectangle([0, 0, W, L.content_y], fill=0)
        A.content_mask = cm
    img = base.copy()
    d = ImageDraw.Draw(img)
    r = 14 * A.u
    win = [L.win_x, L.win_y, L.win_x + L.win_w - 1, L.win_y + L.win_h - 1]
    term = A.frame == "terminal"
    if A.frame == "none":
        d.rounded_rectangle(win, radius=r, fill=(255, 255, 255))
    else:
        bar_color = (40, 38, 32) if term else (241, 240, 234)
        if A.look.monochrome:
            bar_color = (40, 40, 40) if term else (245, 245, 245)
        d.rounded_rectangle(win, radius=r, fill=bar_color)
        d.line([L.win_x, L.content_y - 1, L.win_x + L.win_w, L.content_y - 1], fill=(30, 28, 22) if term else (222, 220, 210), width=max(1, int(A.u)))
        cy = L.win_y + L.bar_h / 2
        dot = L.bar_h * 0.15
        for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
            if A.look.monochrome:
                c = (162, 162, 162)
            cx = L.win_x + L.bar_h * 0.55 + i * dot * 3.1
            d.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=c)
        fsize = max(10, int(L.bar_h * 0.36))
        f = font("sans", fsize)
        if term or A.frame == "window":
            # A terminal or desktop app: the window's title, centred, as macOS draws it.
            label = A.display_host or ("Terminal" if term else A.app_name)
            if not term:
                f = font("sans-semibold", fsize)
            while f.getlength(label) > L.win_w * 0.6 and len(label) > 8:
                label = label[:-2].rstrip() + "…"
            tw = f.getlength(label)
            d.text((L.win_x + L.win_w / 2 - tw / 2, cy - fsize * 0.62), label, font=f,
                   fill=(200, 196, 184) if term else (74, 70, 60))
        else:
            pill_w = min(L.win_w * 0.46, 760 * A.u)
            px0 = L.win_x + L.win_w / 2 - pill_w / 2
            ph = L.bar_h * 0.64
            d.rounded_rectangle([px0, cy - ph / 2, px0 + pill_w, cy + ph / 2], radius=ph / 2, fill=(255, 255, 255))
            host = A.display_host or "localhost"
            path = url_path if url_path and url_path != "/" else ""
            text = host + path
            limit = pill_w - ph * 1.6
            if f.getlength(text) > limit:
                lo, hi = 0, len(text)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if f.getlength(text[:mid] + "…") <= limit:
                        lo = mid
                    else:
                        hi = mid - 1
                text = text[:lo] + "…"
            tw = f.getlength(text) + fsize * 1.2
            tx = L.win_x + L.win_w / 2 - tw / 2
            _lock_icon(d, tx, cy - fsize * 0.5, fsize * 0.85, (120, 116, 104))
            hx = tx + fsize * 1.2
            d.text((hx, cy - fsize * 0.62), text[:len(host)], font=f, fill=(40, 38, 32))
            if path:
                d.text((hx + f.getlength(host), cy - fsize * 0.62), text[len(host):], font=f, fill=(138, 133, 117))
    # Keep the background and the current window, even on long multi-page recordings.
    if len(A.statics) > 1:
        A.statics = {"__bg__": base}
    if A.look.monochrome:
        img = img.convert("L").convert("RGB")
    A.statics[key] = img
    return img


# ------------------------------------------------------------------------------- overlays
@lru_cache(maxsize=4)
def cursor_image(size: int) -> Image.Image:
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(0.08, 0.04), (0.08, 0.78), (0.27, 0.62), (0.40, 0.92), (0.52, 0.87), (0.40, 0.58), (0.66, 0.58)]
    poly = [(x * s, y * s) for x, y in pts]
    sh = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(x + s * 0.03, y + s * 0.04) for x, y in poly], fill=(0, 0, 0, 90))
    sh = sh.filter(ImageFilter.GaussianBlur(s * 0.03))
    img = Image.alpha_composite(img, sh)
    d = ImageDraw.Draw(img)
    d.polygon(poly, fill=(255, 255, 255, 255))
    inner = [(0.13, 0.15), (0.13, 0.66), (0.28, 0.53), (0.42, 0.84), (0.47, 0.82), (0.34, 0.52), (0.54, 0.52)]
    d.polygon([(x * s, y * s) for x, y in inner], fill=(20, 20, 20, 255))
    return img.resize((size, size), LANCZOS)


def _pill(text: str, f, bg: RGB, fg: RGB, pad_x: float, pad_y: float, radius: float | None = None, alpha: int = 255) -> Image.Image:
    tw = f.getlength(text)
    asc, desc = f.getmetrics()
    w = int(tw + 2 * pad_x)
    h = int(asc + desc + 2 * pad_y)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius if radius is not None else h / 2, fill=(*bg, alpha))
    d.text((pad_x, pad_y), text, font=f, fill=fg)
    return img


def _corner(look: BrandLook, f, pad_y: float, u: float) -> float:
    """Corner radius of a pill set in ``f``: the app's own button radius when it was read."""
    asc, desc = f.getmetrics()
    return look.corner(u, asc + desc + 2 * pad_y)


def _caption_layout(A: Assets, text: str):
    u = A.u
    phrase = A.look.style.get("caption_mode") == "phrase"
    f, lines, _ = fit(text, "sans-bold" if phrase else "sans-semibold", (48 if phrase else 38) * u,
                      A.out[0] * 0.72, 144 * u, 2)
    asc, desc = f.getmetrics()
    lh = (asc + desc) * 1.12
    return f, lines, lh, int(lh * len(lines) + 30 * u)


def caption_image(A: Assets, text: str) -> Image.Image:
    if text in A.caption_cache:
        return A.caption_cache[text]
    u = A.u
    f, lines, lh, h = _caption_layout(A, text)
    w = int(max(f.getlength(ln) for ln in lines) + 56 * u)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=A.look.corner(u, h, 14), fill=(*A.look.overlay, 218))
    for i, ln in enumerate(lines):
        lw = f.getlength(ln)
        d.text(((w - lw) / 2, 15 * u + i * lh - 2 * u), ln, font=f, fill=(255, 255, 255))
    A.caption_cache[text] = img
    return img


def keycap_image(A: Assets, text: str) -> Image.Image:
    if text in A.keycap_cache:
        return A.keycap_cache[text]
    u = A.u
    f = font("sans-semibold", int(34 * u))
    keys = text.split(" ")
    imgs = []
    for k in keys:
        runs = key_text(k, f)
        tw = sum(rf.getlength(rt) for rt, rf in runs)
        w = int(max(tw + 34 * u, 64 * u))
        h = int(64 * u)
        im = Image.new("RGBA", (w, h + int(5 * u)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 5 * u, w - 1, h + 4 * u], radius=12 * u, fill=(0, 0, 0, 150))
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=12 * u, fill=(42, 40, 34, 245), outline=(80, 76, 66, 255), width=max(1, int(1.5 * u)))
        x = (w - tw) / 2
        for rt, rf in runs:
            d.text((x, h / 2), rt, font=rf, fill=(255, 255, 255), anchor="lm")
            x += rf.getlength(rt)
        imgs.append(im)
    gap = int(10 * u)
    W = sum(i.width for i in imgs) + gap * (len(imgs) - 1)
    H = max(i.height for i in imgs)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    x = 0
    for im in imgs:
        out.alpha_composite(im, (x, 0))
        x += im.width + gap
    A.keycap_cache[text] = out
    return out


def callout_image(A: Assets, text: str) -> Image.Image:
    if text in A.callout_cache:
        return A.callout_cache[text]
    u = A.u
    f, lines, _ = fit(text, "sans-semibold", 30 * u, A.out[0] - 108 * u, 50 * u, 1)
    img = _pill(lines[0], f, A.look.primary, on_color(A.look.primary), 22 * u, 12 * u, radius=_corner(A.look, f, 12 * u, u))
    A.callout_cache[text] = img
    return img


def chapter_image(A: Assets, text: str) -> Image.Image:
    if text in A.chapter_cache:
        return A.chapter_cache[text]
    u = A.u
    f, lines, _ = fit(text.upper(), "sans-semibold", 24 * u, A.out[0] * 0.75, 48 * u, 1)
    label = lines[0]
    img = _pill(label, f, A.look.overlay, (255, 255, 255), 18 * u, 9 * u, alpha=225)
    d = ImageDraw.Draw(img)
    d.ellipse([7 * u, img.height / 2 - 4 * u, 15 * u, img.height / 2 + 4 * u], fill=A.look.primary)
    A.chapter_cache[text] = img
    return img


# ------------------------------------------------------------------------------- cards
def _logo(A: Assets, height: int) -> Image.Image | None:
    if not A.look.logo_path:
        return None
    try:
        im = Image.open(A.look.logo_path).convert("RGBA")
    except Exception:
        return None
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    w = int(im.width * height / max(im.height, 1))
    if w > height * 6:
        w = height * 6
        height = int(im.height * w / im.width)
    return im.resize((max(1, w), max(1, height)), LANCZOS)


def build_cards(A: Assets) -> None:
    W, H = A.out
    u = A.u
    look = A.look
    bg = Image.new("RGB", (W, H), look.card_bg)
    grad = background(look, (W, H)) if look.style.get("background") != "dark" else bg
    A.card_bg = bg if look.monochrome else Image.blend(bg, grad, 0.35)
    fg = look.card_text
    muted = look.muted

    layers: list[tuple[Image.Image, tuple[int, int], float]] = []
    y = H * 0.30
    logo = _logo(A, int(64 * u))
    if logo:
        layers.append((logo, (int((W - logo.width) / 2), int(y - logo.height - 40 * u)), 0.0))
    elif A.app_name:
        f, lines, _ = fit(A.app_name, "sans-bold", 34 * u, W * 0.8, 58 * u, 1)
        im = _pill(lines[0], f, look.button, on_color(look.button), 20 * u, 10 * u, radius=_corner(look, f, 10 * u, u))
        layers.append((im, (int((W - im.width) / 2), int(y - im.height - 40 * u)), 0.0))
    if A.kicker and A.kicker.casefold() != A.app_name.casefold():
        txt = A.kicker.upper()
        f, lines, _ = fit(txt, "sans-bold", 26 * u, W * 0.88 - len(txt) * 2.5 * u, 40 * u, 1)
        txt = lines[0]
        tw = f.getlength(txt) + len(txt) * 2.5 * u
        im = Image.new("RGBA", (int(tw + 4), int(40 * u)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        x = 0.0
        for ch in txt:
            d.text((x, 0), ch, font=f, fill=look.emphasis)
            x += f.getlength(ch) + 2.5 * u
        layers.append((im, (int((W - im.width) / 2), int(y)), 0.12))
        y += 58 * u
    f, lines, _ = fit(A.title, "serif", 92 * u, W * 0.78, H * 0.345, 3)
    asc, desc = f.getmetrics()
    lh = (asc + desc) * 1.02
    im = Image.new("RGBA", (W, int(lh * len(lines) + 20 * u)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        d.text(((W - f.getlength(ln)) / 2, i * lh), ln, font=f, fill=fg)
    layers.append((im, (0, int(y)), 0.22))
    y += im.height + 18 * u
    if A.subtitle:
        f2, sl, _ = fit(A.subtitle, "sans", 36 * u, W * 0.75, H * 0.155, 3)
        a2, d2 = f2.getmetrics()
        im = Image.new("RGBA", (W, int((a2 + d2) * 1.25 * len(sl) + 10)), (0, 0, 0, 0))
        dd = ImageDraw.Draw(im)
        for i, ln in enumerate(sl):
            dd.text(((W - f2.getlength(ln)) / 2, i * (a2 + d2) * 1.25), ln, font=f2, fill=muted)
        layers.append((im, (0, int(y)), 0.34))
    A.title_layers = layers

    end: list[tuple[Image.Image, tuple[int, int], float]] = []
    y = H * 0.30
    logo = _logo(A, int(84 * u))
    if logo:
        end.append((logo, (int((W - logo.width) / 2), int(y)), 0.0))
        y += logo.height + 44 * u
    name = A.app_name or look.name
    f, lines, _ = fit(name, "serif", 76 * u, W * 0.9, 110 * u, 1)
    name = lines[0]
    im = Image.new("RGBA", (W, int(110 * u)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text(((W - f.getlength(name)) / 2, 0), name, font=f, fill=fg)
    end.append((im, (0, int(y)), 0.08))
    y += 128 * u
    if A.cta_label:
        fb, lines, _ = fit(A.cta_label, "sans-semibold", 36 * u, W * 0.82, 60 * u, 1)
        btn = _pill(lines[0], fb, look.button, on_color(look.button), 40 * u, 20 * u, radius=_corner(look, fb, 20 * u, u))
        end.append((btn, (int((W - btn.width) / 2), int(y)), 0.2))
        y += btn.height + 26 * u
    if A.cta_url:
        disp = A.cta_url.removeprefix("https://").rstrip("/")
        fu, lines, _ = fit(disp, "sans", 30 * u, W * 0.8, 50 * u, 1)
        disp = lines[0]
        im = Image.new("RGBA", (W, int(50 * u)), (0, 0, 0, 0))
        ImageDraw.Draw(im).text(((W - fu.getlength(disp)) / 2, 0), disp, font=fu, fill=muted)
        end.append((im, (0, int(y)), 0.3))
    if look.badge:
        fb = font("sans", int(22 * u))
        text = "Made with product-film-ai"
        im = Image.new("RGBA", (W, int(40 * u)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        tw = fb.getlength(text) + 26 * u
        x0 = (W - tw) / 2
        d.rounded_rectangle([x0, 4 * u, x0 + 16 * u, 20 * u], radius=3 * u, fill=look.button)
        d.text((x0 + 26 * u, 0), text, font=fb, fill=muted)
        end.append((im, (0, int(H - 80 * u)), 0.45))
    A.end_layers = end


def render_card(A: Assets, layers, local_t: float) -> Image.Image:
    img = A.card_bg.copy().convert("RGBA")
    u = A.u
    for im, (x, y), delay in layers:
        k = _ease_out((local_t - delay) / 0.6)
        if k <= 0:
            continue
        img.alpha_composite(_alpha(im, k), (x, int(y + (1 - k) * 24 * u)))
    return img.convert("RGB")


# ------------------------------------------------------------------------------- frames
class Compositor:
    def __init__(self, A: Assets, tl: Timeline, plan: Plan, fps: int, burn_captions: bool,
                 bubbles: dict[str, list[bytes]] | None = None, bubble_size: int = 0):
        self.A = A
        self.tl = tl
        self.plan = plan
        self.fps = fps
        # Reserve the same space across every shot, including pauses between cues.
        # Scale the finished shot as a unit so camera moves and pointer positions
        # stay aligned, even when the zoom fills the entire frame.
        self.caption_band = 0
        if burn_captions and tl.captions:
            # A worker only needs to paint the cues in its own chunk.
            self.caption_band = max(_caption_layout(A, c.text)[-1] for c in tl.captions) + round(42 * A.u)
            w, h = A.out
            height = h - self.caption_band
            width = round(w * height / h)
            self.shot_size = (width, height)
            self.shot_left = (w - width) // 2
            # Extend the shot's gradient to the edges without a visible seam.
            grad = background(A.look, self.shot_size)
            padding = ((0, self.caption_band), (self.shot_left, w - width - self.shot_left), (0, 0))
            self.caption_backdrop = Image.fromarray(np.pad(np.asarray(grad), padding, mode="edge"))
        self.bubbles = bubbles or {}
        self.bubble_size = bubble_size
        self._bubble_mask = None
        if bubble_size:
            m = Image.new("L", (bubble_size * 4, bubble_size * 4), 0)
            ImageDraw.Draw(m).ellipse([0, 0, bubble_size * 4 - 1, bubble_size * 4 - 1], fill=255)
            self._bubble_mask = m.resize((bubble_size, bubble_size), LANCZOS)
        self.cursor = cursor_image(int(34 * A.u))
        beats = tl.beats()
        self.start = beats[0].out_start
        self.span = beats[-1].out_end - self.start
        self.boundaries = [(b.out_start - self.start) / self.span for b in beats[1:]]
        self.reveal: Reveal | None = None
        build_cards(A)

    def _to_out(self, cam: tuple[float, float, float], x_css: float, y_css: float) -> tuple[float, float]:
        s, cx, cy = cam
        W, H = self.A.out
        px, py = self.A.layout.css_to_canvas(x_css, y_css)
        return ((px - (cx - W / (2 * s))) * s, (py - (cy - H / (2 * s))) * s)

    def beat_frame(self, i: int, footage: Image.Image, seg, *, still=None, social=None) -> Image.Image:
        A = self.A
        L = A.layout
        W, H = A.out
        cam = self.plan.camera[i]
        s, cx, cy = cam
        rx0 = min(max(cx - W / (2 * s), 0.0), W - W / s)
        ry0 = min(max(cy - H / (2 * s), 0.0), H - H / s)
        rx1, ry1 = rx0 + W / s, ry0 + H / s
        cam = (s, rx0 + W / (2 * s), ry0 + H / (2 * s))
        # A close-up fully inside the recording needs no background, mask, shadow
        # or second full-frame resize. Sample once from the original high-DPI pixels.
        inset = 16 * A.u
        if (rx0 >= L.content_x + inset and ry0 >= L.content_y + inset
                and rx1 <= L.content_x + L.content_w - inset and ry1 <= L.content_y + L.content_h - inset):
            fx, fy = footage.width / L.content_w, footage.height / L.content_h
            box = ((rx0 - L.content_x) * fx, (ry0 - L.content_y) * fy,
                   (rx1 - L.content_x) * fx, (ry1 - L.content_y) * fy)
            frame = footage.resize((W, H), BILINEAR, box=box)
        elif s <= 1.0001:
            frame = build_static(A, seg.url_path).copy()
            cw, ch = int(round(L.content_w)), int(round(L.content_h))
            content = footage.resize((cw, ch), BILINEAR)
            ox, oy = int(round(L.content_x)), int(round(L.content_y))
            mask = A.content_mask.crop((ox, oy, ox + cw, oy + ch))
            frame.paste(content, (ox, oy), mask)
        else:
            frame = build_static(A, seg.url_path).resize((W, H), BILINEAR, box=(rx0, ry0, rx1, ry1))
            ix0, iy0 = max(rx0, L.content_x), max(ry0, L.content_y)
            ix1, iy1 = min(rx1, L.content_x + L.content_w), min(ry1, L.content_y + L.content_h)
            if ix1 > ix0 and iy1 > iy0:
                ox0, oy0 = round((ix0 - rx0) * s), round((iy0 - ry0) * s)
                ox1, oy1 = round((ix1 - rx0) * s), round((iy1 - ry0) * s)
                fw, fh = footage.size
                fx = fw / L.content_w
                fy = fh / L.content_h
                box = ((ix0 - L.content_x) * fx, (iy0 - L.content_y) * fy, (ix1 - L.content_x) * fx, (iy1 - L.content_y) * fy)
                size = (max(1, ox1 - ox0), max(1, oy1 - oy0))
                content = footage.resize(size, BILINEAR, box=box)
                mask = A.content_mask.resize(size, BILINEAR, box=(ix0, iy0, ix1, iy1))
                frame.paste(content, (ox0, oy0), mask)
        # Use the same camera crop for documentation. The player adds its own markers
        # and translated text outside the image, so avoid baking video overlays into it.
        if still is not None:
            still(frame)
        return self._overlays(frame, i, cam, seg, social)

    def _overlays(self, frame: Image.Image, i: int, cam, seg, social) -> Image.Image:
        A = self.A
        u = A.u
        t = i / self.fps
        W, H = A.out
        # The base is opaque. Blend only the area of each overlay and allocate
        # a screen-sized layer only on frames with a click or spotlight.
        canvas = frame

        def blend(layer, position):
            canvas.paste(layer, position, layer)

        over = None
        s = cam[0]

        for t0, t1, box in self.plan.highlights:
            if t0 <= t <= t1:
                if over is None:
                    over = Image.new("RGBA", (W, H))
                    d = ImageDraw.Draw(over)
                k = _ease_out((t - t0) / 0.35) * min(1.0, (t1 - t) / 0.25)
                x0, y0 = self._to_out(cam, box["x"] - 6, box["y"] - 6)
                x1, y1 = self._to_out(cam, box["x"] + box["w"] + 6, box["y"] + box["h"] + 6)
                col = A.look.primary
                if A.look.style.get("spotlight") and x1 > 0 and y1 > 0 and x0 < W and y0 < H:
                    d.rectangle((0, 0, W, H), fill=(*A.look.overlay, round(120 * k)))
                    d.rounded_rectangle((x0, y0, x1, y1), radius=10 * u, fill=(0, 0, 0, 0))
                for g in range(3):
                    pad = (3 - g) * 4 * u
                    d.rounded_rectangle([x0 - pad, y0 - pad, x1 + pad, y1 + pad], radius=12 * u + pad,
                                        outline=(*col, int(40 * k)), width=int(4 * u))
                d.rounded_rectangle([x0, y0, x1, y1], radius=10 * u, outline=(*col, int(255 * k)), width=max(2, int(3.5 * u)))

        for tc, x, y in self.plan.clicks:
            dt = t - tc
            if 0 <= dt <= 0.5:
                if over is None:
                    over = Image.new("RGBA", (W, H))
                    d = ImageDraw.Draw(over)
                px, py = self._to_out(cam, x, y)
                k = dt / 0.5
                r = (14 + 30 * _ease_out(k)) * u
                a = int(200 * (1 - k))
                d.ellipse([px - r, py - r, px + r, py + r], outline=(*A.look.primary, a), width=max(2, int(4 * u)))
                d.ellipse([px - r * 0.45, py - r * 0.45, px + r * 0.45, py + r * 0.45], fill=(*A.look.primary, int(a * 0.35)))
        if over is not None:
            blend(over, (0, 0))

        for t0, t1, text, anchor in self.plan.callouts:
            if t0 <= t <= t1:
                k = _ease_out((t - t0) / 0.35) * min(1.0, (t1 - t) / 0.25)
                im = callout_image(A, text)
                if anchor:
                    ax, ay = self._to_out(cam, anchor["x"] + anchor["w"] / 2, anchor["y"])
                    _, by = self._to_out(cam, 0, anchor["y"] + anchor["h"])
                    x = ax - im.width / 2
                    y = ay - im.height - 18 * u
                    if y < 40 * u:
                        y = by + 18 * u
                else:
                    x, y = (W - im.width) / 2, 90 * u
                x = min(max(x, 24 * u), W - im.width - 24 * u)
                blend(_alpha(im, k), (int(x), int(y + (1 - k) * 10 * u)))

        cur = self.plan.cursor[i] if i < len(self.plan.cursor) else None
        if cur:
            px, py = self._to_out(cam, *cur)
            press = any(0 <= t - tc <= 0.14 for tc, _, _ in self.plan.clicks)
            cimg = self.cursor
            if press:
                cimg = cimg.resize((int(cimg.width * 0.86), int(cimg.height * 0.86)), LANCZOS)
            blend(cimg, (int(px - cimg.width * 0.08), int(py - cimg.height * 0.04)))

        if A.look.style.get("show_labels") and seg.chapter and s < 1.08:
            first = next((b for b in self.tl.beats() if b.chapter == seg.chapter), seg)
            dt = t - first.out_start
            if 0 <= dt <= 2.6:
                k = _ease_out(dt / 0.4) * min(1.0, (2.6 - dt) / 0.4)
                k *= max(0.0, 1.0 - (s - 1.0) / 0.08)  # sits in the margin; hide it once the camera zooms in
                im = chapter_image(A, seg.chapter)
                blend(_alpha(im, k), (int(36 * u), int(26 * u)))

        for t0, t1, text in self.plan.keycaps:
            if t0 <= t <= t1:
                k = _ease_out((t - t0) / 0.15) * min(1.0, (t1 - t) / 0.2)
                im = keycap_image(A, text)
                blend(_alpha(im, k), (int((W - im.width) / 2), int(H - im.height - 60 * u)))
                break

        bub = self.bubbles.get(seg.beat_id or "")
        if bub and self._bubble_mask is not None:
            idx = min(int((t - seg.out_start) * self.fps), len(bub) - 1)
            if idx >= 0:
                n = self.bubble_size
                im = Image.frombytes("RGB", (n, n), bub[idx])
                ring = Image.new("RGBA", (n + int(10 * u), n + int(10 * u)), (0, 0, 0, 0))
                ImageDraw.Draw(ring).ellipse([0, 0, ring.width - 1, ring.height - 1], fill=(*A.look.primary, 255))
                bx, by = int(W - n - 40 * u), int(H - n - 40 * u)
                blend(ring, (bx - int(5 * u), by - int(5 * u)))
                canvas.paste(im, (bx, by), self._bubble_mask)
        # The social canvas sets captions at its own scale, outside the product image.
        if social:
            social(canvas)
        if self.caption_band:
            shot = canvas.resize(self.shot_size, BILINEAR)
            canvas = self.caption_backdrop.copy()
            canvas.paste(shot, (self.shot_left, 0))
            cue = next((c for c in self.tl.captions if c.start <= t < c.end), None)
            if cue:
                caption = caption_image(A, cue.text)
                k = _ease_out((t - cue.start) / 0.12)
                lift = (1 - k) * 18 * u if A.look.style.get("caption_mode") == "phrase" else 0
                y = H - (self.caption_band + caption.height) / 2
                blend(_alpha(caption, 0.7 + 0.3 * k), ((W - caption.width) // 2, round(y + lift)))
        if A.look.style.get("progress"):
            progress(canvas, (t + 1 / self.fps - self.start) / self.span, self.boundaries, A.look.primary, H - 1, round(7 * u))
        return canvas

    def card_frame(self, i: int, seg, neighbour: Image.Image | None) -> Image.Image:
        t = i / self.fps
        local = t - seg.out_start
        if seg.kind == "title":
            img = self.reveal.frame(local / seg.duration) if self.reveal else render_card(self.A, self.A.title_layers, local)
            fade = 0.4
            if neighbour is not None and local > seg.duration - fade:
                k = (local - (seg.duration - fade)) / fade
                img = Image.blend(img, neighbour, _ease_out(k))
            return img
        img = render_card(self.A, self.A.end_layers, local - 0.25)
        fade = 0.45
        if neighbour is not None and local < fade:
            img = Image.blend(neighbour, img, _ease_out(local / fade))
        return img
