"""Output-space typography and art direction for the result reveal and feed cuts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFilter

from .fonts import font
from .style import mix, on_color, readable

if TYPE_CHECKING:
    from .compositor import Assets
    from .timeline import Timeline


def _lines(text, face, width):
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if face.getlength(candidate) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
        # A URL, identifier or text without spaces must also stay inside the canvas.
        while word and face.getlength(word) > width:
            lo, hi = 1, len(word)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if face.getlength(word[:mid]) <= width:
                    lo = mid
                else:
                    hi = mid - 1
            lines.append(word[:lo])
            word = word[lo:]
        line = word
    if line:
        lines.append(line)
    return lines or [""]


def fit(text, role, size, width, height, lines):
    """Fit the largest legible face. Cap untrusted display strings before measuring."""
    text = " ".join(text[:500].split())
    lo, hi = max(9, int(size * 0.32)), int(size)
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        face = font(role, mid)
        wrapped = _lines(text, face, width)
        leading = sum(face.getmetrics())
        if len(wrapped) <= lines and leading * len(wrapped) <= height:
            best = face, wrapped, leading
            lo = mid + 1
        else:
            hi = mid - 1
    if best:
        return best
    face = font(role, lo)
    leading = sum(face.getmetrics())
    wrapped = _lines(text, face, width)[:max(1, min(lines, int(height / leading)))]
    last = wrapped[-1]
    while last and face.getlength(last + "…") > width:
        last = last[:-1]
    wrapped[-1] = last + "…"
    return face, wrapped, leading


def typeset(image, text, role, size, bounds, lines, color, *, center=False):
    x, y, width, height = bounds
    face, wrapped, leading = fit(text, role, size, width, height, lines)
    top = y + (height - len(wrapped) * leading) / 2
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(wrapped):
        left = x + (width - face.getlength(line)) / 2 if center else x
        draw.text((round(left), round(top + i * leading)), line, font=face, fill=color)


def progress(image, fraction, boundaries, color, bottom, thickness, margin=0):
    """A high-contrast track, split at beat boundaries."""
    draw = ImageDraw.Draw(image)
    width = image.width - 2 * margin
    edge = margin + round(width * min(1, max(0, fraction)))
    track = (42, 42, 42) if max(color) - min(color) <= 5 else (41, 42, 48)
    tint = readable(color, track, 3)
    draw.rectangle((margin, bottom - thickness, image.width - margin - 1, bottom), fill=track)
    if edge > margin:
        draw.rectangle((margin, bottom - thickness, edge - 1, bottom), fill=tint)
    for boundary in boundaries:
        x = margin + round(boundary * width)
        draw.rectangle((x - 2, bottom - thickness, x + 1, bottom), fill=(240, 240, 240))


class Reveal:
    """Show a real frame from the chosen outcome before the first narrated action."""

    def __init__(self, a: Assets, shot: Image.Image, framing: dict | None = None):
        w, h = a.out
        self.base = Image.new("RGB", (w, h), a.look.card_bg)
        self.tint = readable(a.look.button, a.look.card_bg, 3)
        draw = ImageDraw.Draw(self.base)
        if not a.look.monochrome:
            draw.ellipse((w * 0.49, -h * 0.25, w * 1.32, h * 1.25),
                         fill=mix(a.look.card_bg, a.look.primary, 0.16))
        if framing:
            # The editor selected the actual proof. Preserve it with some surrounding context.
            sw, sh = shot.size
            cx, cy = (framing["x"] + framing["w"] / 2) * sw, (framing["y"] + framing["h"] / 2) * sh
            width = min(sw, max(sw * 0.36, framing["w"] * sw * 1.10))
            height = min(sh, max(width * 0.59, framing["h"] * sh * 1.18))
            x, y = min(sw - width, max(0, cx - width / 2)), min(sh - height, max(0, cy - height / 2))
            shot = shot.crop((round(x), round(y), round(x + width), round(y + height)))
        scale = min(w * 0.51 / shot.width, h * 0.76 / shot.height)
        size = max(1, round(shot.width * scale)), max(1, round(shot.height * scale))
        self.shot = shot.resize(size, Image.Resampling.LANCZOS)
        self.mask = Image.new("L", size, 0)
        ImageDraw.Draw(self.mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=18 * a.u, fill=255)
        self.x = round(w * 0.71 - size[0] * 0.5)
        self.y = round((h - size[1]) * 0.5)
        shadow = Image.new("L", self.base.size, 0)
        shadow.paste(self.mask, (self.x, self.y + round(18 * a.u)))
        self.base.paste((0, 0, 0), (0, 0, w, h), shadow.filter(ImageFilter.GaussianBlur(30 * a.u)).point(lambda v: v // 4))
        typeset(self.base, a.app_name or a.kicker, "sans-bold", 32 * a.u,
                (w * 0.055, h * 0.13, w * 0.35, h * 0.08), 1, readable(a.look.button, a.look.card_bg))
        typeset(self.base, a.title, "serif-semibold", 90 * a.u,
                (w * 0.055, h * 0.25, w * 0.36, h * 0.46), 5, a.look.card_text)
        if a.subtitle:
            typeset(self.base, a.subtitle, "sans", 34 * a.u,
                    (w * 0.055, h * 0.73, w * 0.35, h * 0.16), 3, a.look.card_text)

    def frame(self, fraction):
        image = self.base.copy()
        w, h = image.size
        ease = 1 - (1 - min(fraction * 3, 1)) ** 3
        image.paste(self.shot, (self.x + round(w * 0.026 * (1 - ease)), self.y), self.mask)
        ImageDraw.Draw(image).rectangle((w * 0.055, h * 0.228, w * (0.055 + ease * 0.075), h * 0.235), fill=self.tint)
        return image


class Social:
    """Reuse the camera pass before master captions. Set independent type at phone size."""

    def __init__(self, assets: Assets, tl: Timeline, clip: dict):
        self.clip = clip
        self.look = look = assets.look
        self.first, self.end, fps = clip["first"], clip["end"], clip["fps"]
        self.cues = [c for c in tl.captions if c.end * fps > self.first and c.start * fps < self.end]
        self.boundaries = [(b.out_start * fps - self.first) / (self.end - self.first)
                           for b in tl.beats() if self.first < b.out_start * fps < self.end]
        w, h = clip["width"], clip["height"]
        self.base = Image.new("RGB", (w, h), look.card_bg)
        portrait = h > 1500
        square = h == w
        self.y = 466 if portrait else 236 if square else 352
        self.portrait = portrait
        self.screen = (1024, 576)
        self.mask = Image.new("L", self.screen, 0)
        ImageDraw.Draw(self.mask).rounded_rectangle((0, 0, 1023, 575), radius=20, fill=255)
        draw = ImageDraw.Draw(self.base)
        tint = mix(look.card_bg, look.button, 0.2)
        draw.rounded_rectangle((15, self.y - 13, 1065, self.y + 589), radius=32, fill=tint)
        start = 168 if portrait else 24 if square else 66
        label = assets.app_name or assets.kicker
        draw.rounded_rectangle((72, start + 10, 95, start + 33), radius=6, fill=look.button)
        typeset(self.base, label, "sans-bold", 29, (116, start, 830, 44), 1, readable(look.button, look.card_bg))
        typeset(self.base, assets.title, "serif-semibold", 86 if portrait else 67,
                (68, start + 48, 925, self.y - 85 - start), 3 if portrait else 2, look.card_text)
        self.caption_top = 1290 if portrait else self.y + 615
        self.caption_height = 184 if portrait else 126 if square else 164
        if portrait:
            self.detail_mask = Image.new("L", (936, 176), 0)
            ImageDraw.Draw(self.detail_mask).rounded_rectangle((0, 0, 935, 175), radius=18, fill=255)
            self.chapters = {}
        self.cta = None
        self.cta_y = self.caption_top + self.caption_height + (30 if portrait else 10)
        if assets.cta_label and look.style.get("end_card", True):
            self.cta = Image.new("RGBA", (936, 68))
            ImageDraw.Draw(self.cta).rounded_rectangle((0, 0, 935, 67), radius=look.corner(1, 68), fill=look.button)
            typeset(self.cta, assets.cta_label, "sans-bold", 32, (26, 6, 884, 56), 1, on_color(look.button), center=True)
        self.caption_cache = {}

    def _detail(self, image, t, source, seg, beat, layout):
        """Pair a wide establishing shot with a close-up sampled from the original pixels."""
        local = t - seg.out_start
        active = next((s for s in beat.steps if s.box and s.t_start - 0.12 <= local <= s.t_end), None)
        box = active.box if active else beat.focus if all(local >= s.t_end for s in beat.steps) else None
        if seg.framing:
            # The main view is already a close-up. Use the lower panel for the chapter.
            box = None
        # Never crop the only view of a workflow. Unfocused moments get a chapter marker.
        width, height = self.detail_mask.size
        if (box and seg.zoom != "off" and self.look.style.get("zoom") != "off" and
                0 < box.w <= layout.vw * (0.9 if seg.highlight else 0.67) and 0 < box.h <= layout.vh * 0.18 and
                0 <= box.center[0] <= layout.vw and 0 <= box.center[1] <= layout.vh):
            sw, sh = source.size
            sx, sy = sw / layout.vw, sh / layout.vh
            span = min(sw, sh * width / height, max(330 * sx, box.w * sx * 1.16, box.h * sy * 1.3 * width / height))
            high = min(sh, span * height / width)
            x = min(sw - span, max(0, box.center[0] * sx - span / 2))
            y = min(sh - high, max(0, box.center[1] * sy - high / 2))
            tile = source.resize((width, height), Image.Resampling.LANCZOS,
                                 box=(x, y, min(sw, x + span), min(sh, y + high)))
        else:
            if beat.id not in self.chapters:
                number = self.clip["beats"].index(beat.id) + 1
                tile = Image.new("RGB", (width, height), mix(self.look.card_bg, self.look.button, 0.14))
                label = f"{number:02d}  /  {len(self.clip['beats']):02d}"
                typeset(tile, label, "mono-bold", 40, (32, 0, 210, height), 1, readable(self.look.button, tile.getpixel((0, 0))))
                typeset(tile, seg.chapter or seg.callout or "", "sans-semibold", 44, (274, 0, 630, height), 2, self.look.card_text)
                self.chapters[beat.id] = tile
            tile = self.chapters[beat.id]
        image.paste(tile, (72, 1096), self.detail_mask)

    def frame(self, i, screen, source, seg, beat, layout):
        image = self.base.copy()
        image.paste(screen.resize(self.screen, Image.Resampling.LANCZOS), (28, self.y), self.mask)
        t = i / self.clip["fps"]
        if self.portrait:
            self._detail(image, t, source, seg, beat, layout)
        fraction = (i + 1 - self.first) / (self.end - self.first)
        if self.look.style.get("progress"):
            progress(image, fraction, self.boundaries, self.look.primary, self.y + 602, 6, 54)
        if self.look.style.get("burn_captions", False):
            cue = next((c for c in self.cues if c.start <= t < c.end), None)
            if cue:
                if cue.text not in self.caption_cache:
                    layer = Image.new("RGB", (936, self.caption_height), self.look.card_bg)
                    typeset(layer, cue.text, "sans-semibold", 66 if self.portrait else 52, (0, 0, layer.width, layer.height), 3,
                            self.look.card_text, center=True)
                    self.caption_cache[cue.text] = layer
                offset = round(12 * max(0, 1 - (t - cue.start) / 0.15) ** 2)
                image.paste(self.caption_cache[cue.text], (72, self.caption_top + offset))
        remaining = (self.end - i) / self.clip["fps"]
        if self.cta and remaining <= 2.5:
            image.paste(self.cta, (72, self.cta_y), self.cta)
        return image
