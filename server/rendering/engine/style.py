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


def on_color(c: RGB) -> RGB:
    """Readable text colour on ``c``."""
    return (22, 20, 15) if luminance(c) > 0.45 else (255, 255, 255)


@dataclass
class BrandLook:
    name: str = "Your product"
    primary: RGB = (251, 101, 30)
    accent: RGB = (22, 20, 15)
    background: RGB = (245, 245, 238)
    text: RGB = (22, 20, 15)
    logo_path: Path | None = None
    badge: bool = True
    style: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "BrandLook":
        colors = d.get("colors") or {}
        logo = d.get("logo_path")
        return cls(
            name=d.get("name") or "Your product",
            primary=hex_rgb(colors.get("primary"), (251, 101, 30)),
            accent=hex_rgb(colors.get("accent"), (22, 20, 15)),
            background=hex_rgb(colors.get("background"), (245, 245, 238)),
            text=hex_rgb(colors.get("text"), (22, 20, 15)),
            logo_path=Path(logo) if logo and Path(logo).exists() else None,
            badge=bool(d.get("badge", True)),
            style=d.get("style") or {},
        )

    @property
    def muted(self) -> RGB:
        return mix(self.text, self.background, 0.45)

    @property
    def dark_canvas(self) -> bool:
        return (self.style.get("background") or "brand") == "dark"

    @property
    def card_bg(self) -> RGB:
        return (22, 20, 15) if self.dark_canvas else self.background

    @property
    def card_text(self) -> RGB:
        return (245, 245, 238) if self.dark_canvas else self.text
