"""Colours and brand look used by the compositor."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

RGB = tuple[int, int, int]


def hex_rgb(value: str | None, default: RGB) -> RGB:
    if not value or not re.fullmatch(r"#?[0-9a-fA-F]{6}", value.strip()):
        return default
    v = value.strip().lstrip("#")
    return (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))


def mix(a: RGB, b: RGB, t: float) -> RGB:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))  # type: ignore[return-value]


def luminance(c: RGB) -> float:
    def ch(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def contrast(a: RGB, b: RGB) -> float:
    """WCAG contrast ratio, 1 (none) to 21."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


INK: RGB = (22, 20, 15)
PAPER: RGB = (245, 245, 238)


def on_color(c: RGB) -> RGB:
    """Readable text colour on ``c``."""
    if max(c) - min(c) > 5 and contrast(INK, c) >= 4.5:
        return INK
    return max(((0, 0, 0), (255, 255, 255)), key=lambda color: contrast(c, color))


def readable(fg: RGB, bg: RGB, minimum: float = 4.5) -> RGB:
    """``fg``, or the nearest shade of it toward black or white that reads on ``bg``."""
    if contrast(fg, bg) >= minimum:
        return fg
    toward = on_color(bg)
    for i in range(1, 11):
        c = mix(fg, toward, i / 10)
        if contrast(c, bg) >= minimum:
            return c
    return toward


@dataclass
class BrandLook:
    name: str = "Your product"
    primary: RGB = (251, 101, 30)
    accent: RGB = INK
    background: RGB = PAPER
    text: RGB = INK
    logo_path: Path | None = None
    badge: bool = True
    style: dict = field(default_factory=dict)
    radius: float | None = None  # the app's button radius, CSS pixels
    heading_weight: int | None = None

    @classmethod
    def from_dict(cls, d: dict) -> BrandLook:
        colors = d.get("colors") or {}
        design = d.get("design") or {}
        logo = d.get("logo_path")
        radius = design.get("radius")
        weight = design.get("heading_weight")
        return cls(
            name=d.get("name") or "Your product",
            primary=hex_rgb(colors.get("primary"), (251, 101, 30)),
            accent=hex_rgb(colors.get("accent"), INK),
            background=hex_rgb(colors.get("background"), PAPER),
            text=hex_rgb(colors.get("text"), INK),
            logo_path=Path(logo) if logo and Path(logo).exists() else None,
            badge=bool(d.get("badge", True)),
            style=d.get("style") or {},
            radius=float(radius) if isinstance(radius, (int, float)) and radius >= 0 else None,
            heading_weight=int(weight) if isinstance(weight, (int, float)) else None,
        )

    @property
    def monochrome(self) -> bool:
        return all(max(c) - min(c) <= 5 for c in (self.primary, self.accent, self.text, self.background))

    @property
    def button(self) -> RGB:
        return self.card_text if self.monochrome else self.primary

    @property
    def dark_canvas(self) -> bool:
        return (self.style.get("background") or "brand") == "dark"

    @property
    def is_dark_theme(self) -> bool:
        """The product itself is dark (its background is): its cards are dark too."""
        return luminance(self.background) < 0.18

    @property
    def ink(self) -> RGB:
        """The brand's darkest colour: the text of a light app, the background of a dark one."""
        c = min((self.text, self.background), key=luminance)
        return c if luminance(c) < 0.06 else INK

    @property
    def card_bg(self) -> RGB:
        return self.ink if self.dark_canvas else self.background

    @property
    def card_text(self) -> RGB:
        if self.dark_canvas:
            light = max((self.text, self.background), key=luminance)
            return readable(light if luminance(light) > 0.6 else PAPER, self.card_bg)
        return readable(self.text, self.background)

    @property
    def muted(self) -> RGB:
        return readable(mix(self.card_text, self.card_bg, 0.45), self.card_bg, 3.0)

    @property
    def emphasis(self) -> RGB:
        """The primary colour as text on the cards (the kicker), darkened or lightened until it reads."""
        return readable(self.button, self.card_bg, 4.5)

    @property
    def overlay(self) -> RGB:
        """Fill of captions and chapter pills: the brand's own dark, not a generic black."""
        return self.ink

    def corner(self, u: float, height: float, default: float = 12.0) -> float:
        """Corner radius in output pixels, following the app's buttons (pills stay pills)."""
        if self.radius is None:
            return default * u
        return min(self.radius * 1.5 * u, height / 2)
