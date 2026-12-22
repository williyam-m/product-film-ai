"""The take manifest: the contract between the local recorder and the render server.

A take is uploaded as three files: ``manifest.json`` (this schema), ``footage.mp4`` (the
raw beats, concatenated, constant frame rate, no cursor) and ``poster.jpg``. The server
adds everything else: voice, cursor, zoom, captions, cards, music and sound.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = 1

# Limits of one take (enforced by the recorder and again by the server).
MAX_BEATS = 40
MAX_LINE_CHARS = 400
MAX_TITLE_CHARS = 120
MAX_DURATION_S = 600
MAX_STEPS_PER_BEAT = 24
BEAT_ID_PATTERN = r"^[A-Za-z0-9_-]{1,10}$"

Kind = Literal["web", "terminal", "electron"]
FrameStyle = Literal["browser", "terminal", "window", "none"]


class _Model(BaseModel):
    # No inf or NaN anywhere: JSON has neither, so a take carrying one could not be stored or played.
    model_config = ConfigDict(extra="ignore", populate_by_name=True, allow_inf_nan=False)


class Box(_Model):
    """A rectangle in viewport CSS pixels."""

    x: float
    y: float
    w: float
    h: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)


class StepEvent(_Model):
    """One action performed on camera, with when and where it happened."""

    index: int
    action: str
    intent: str | None = None
    t_start: float = Field(ge=0, description="Seconds from the start of the beat's footage.")
    t_end: float = Field(ge=0)
    t_act: float | None = Field(None, description="When the click/keypress itself happened.")
    box: Box | None = None
    point: tuple[float, float] | None = None
    key_display: str | None = Field(None, max_length=100, description="Key cap text for press steps, e.g. '⌘ K'.")
    keystrokes: list[float] = Field(default_factory=list, description="Times of key presses.")


class Beat(_Model):
    """One narrated line and the footage that covers it."""

    # The recorder numbers beats b1, b2, ... The server stores the id (10 characters) and names the
    # beat's voice file after it, so it is a short, path-safe name.
    id: str = Field(pattern=BEAT_ID_PATTERN)
    say: str = Field(max_length=MAX_LINE_CHARS)
    caption: str | None = Field(None, max_length=MAX_LINE_CHARS)
    payoff: bool = False
    chapter: str | None = Field(None, max_length=240)
    docs_section: str | None = None
    callout: str | None = Field(None, max_length=120)
    focus: Box | None = None
    url_path: str | None = Field(None, max_length=4096)
    footage_start: float = Field(ge=0)
    footage_end: float = Field(ge=0)
    steps: list[StepEvent] = Field(default_factory=list, max_length=MAX_STEPS_PER_BEAT)
    screen_text: str = Field("", description="Visible text at the end of the beat, for the secret scan.")

    @property
    def footage_duration(self) -> float:
        return max(0.0, self.footage_end - self.footage_start)

    @property
    def caption_text(self) -> str:
        return self.caption or self.say


def max_trim(beat: dict, fps: int) -> float:
    """Seconds of trailing footage that can be removed without cutting a recorded interaction."""
    import math

    duration = beat["footage_end"] - beat["footage_start"]
    # A key press is instantaneous. Its post-key wait often contains a loading screen.
    last = max((s["t_act"] if s["action"] == "press" and s.get("t_act") is not None else s["t_end"]
                for s in beat.get("steps", []) if s["action"] != "wait"), default=0)
    return max(0.0, math.floor((duration - last - 1 / fps) * 1000) / 1000)


class Cta(_Model):
    label: str = Field(max_length=60)
    url: str | None = None

    @field_validator("url")
    @classmethod
    def _https_only(cls, v: str | None) -> str | None:
        if v and not v.startswith("https://"):
            raise ValueError("cta.url must be an https link")
        return v


_HEX6 = re.compile(r"^#[0-9a-f]{6}$")
_FONT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,59}$")


class Look(_Model):
    """The product's own look, read from the live app while it was recorded.

    The server uses it for everything around the footage (cards, captions, callouts) unless the
    brand's owner set a value by hand. Every field is optional and a value that does not parse is
    dropped, never an error: an odd stylesheet must not block a take.
    """

    primary: str | None = None
    accent: str | None = None
    background: str | None = None
    text: str | None = None
    heading_font: str | None = None
    body_font: str | None = None
    heading_weight: int | None = None
    radius: float | None = Field(None, description="Corner radius of the app's buttons, CSS pixels.")

    @field_validator("primary", "accent", "background", "text", mode="before")
    @classmethod
    def _hex(cls, v):
        if not isinstance(v, str):
            return None
        v = v.strip().lower()
        return v if _HEX6.match(v) else None

    @field_validator("heading_font", "body_font", mode="before")
    @classmethod
    def _font(cls, v):
        if not isinstance(v, str):
            return None
        v = v.strip().strip("'\"").strip()
        return v if _FONT_NAME.match(v) else None

    @field_validator("heading_weight", mode="before")
    @classmethod
    def _weight(cls, v):
        try:
            w = int(float(v))
        except (TypeError, ValueError):
            return None
        return w if 100 <= w <= 900 else None

    @field_validator("radius", mode="before")
    @classmethod
    def _radius(cls, v):
        try:
            r = float(v)
        except (TypeError, ValueError):
            return None
        return round(min(max(r, 0.0), 999.0), 1) if r == r else None  # r == r: not NaN

    def is_empty(self) -> bool:
        return all(v is None for v in self.model_dump().values())


class Viewport(_Model):
    width: int = Field(1440, ge=1, le=16384)
    height: int = Field(900, ge=1, le=16384)


class Check(_Model):
    name: str
    status: Literal["ok", "warn", "fail"]
    detail: str = ""


class GuardStats(_Model):
    blocked: int = 0
    hosts: list[str] = Field(default_factory=list)


class GitInfo(_Model):
    branch: str | None = None
    commit: str | None = None
    remote: str | None = None
    dirty_files: int = 0


class Manifest(_Model):
    schema_version: int = SCHEMA_VERSION
    kind: Kind = "web"
    frame: FrameStyle = "browser"
    title: str = Field(max_length=MAX_TITLE_CHARS)
    kicker: str | None = Field(None, max_length=60)
    subtitle: str | None = Field(None, max_length=160)
    cta: Cta | None = None
    app_name: str | None = Field(None, max_length=200)
    display_host: str | None = Field(None, max_length=500, description="Host shown in the browser frame's address bar.")
    viewport: Viewport = Field(default_factory=Viewport)
    look: Look | None = Field(None, description="The product's look, read from the live app.")
    fps: int = Field(30, ge=1, le=60)
    beats: list[Beat] = Field(min_length=1, max_length=MAX_BEATS)

    @field_validator("beats")
    @classmethod
    def _unique_beat_ids(cls, v: list[Beat]) -> list[Beat]:
        ids = [b.id for b in v]
        if len(set(ids)) != len(ids):
            raise ValueError("beat ids must be unique")
        return v

    checks: list[Check] = Field(default_factory=list)
    guard: GuardStats = Field(default_factory=GuardStats)
    persona_swaps: int = 0
    git: GitInfo = Field(default_factory=GitInfo)
    film_id: str | None = Field(None, description="Re-record: the film this take becomes a new version of.")
    brand_id: str | None = Field(None, description="The brand to file the film under (else the request's, the repo's or the token's).")
    request_id: str | None = Field(None, description="The Record request (req_...) this take answers, from the prompt.")
    feature_ids: list[str] = Field(default_factory=list, max_length=8)
    docs_section_ids: list[str] = Field(default_factory=list, max_length=24)
    watch_paths: list[str] = Field(default_factory=list, max_length=32)
    footage_sha256: str = ""
    confirmation_code: str = ""
    recorder_version: str = ""
    recorded_at: str = ""

    @property
    def footage_duration(self) -> float:
        return sum(b.footage_duration for b in self.beats)

    def review_text(self) -> list[tuple[str, str]]:
        """All text shown or spoken, including card and overlay copy."""
        items = [
            ("title", self.title), ("subtitle", self.subtitle), ("kicker", self.kicker),
            ("app name", self.app_name), ("display host", self.display_host),
        ]
        if self.cta:
            items.extend([("action", self.cta.label), ("action link", self.cta.url)])
        for beat in self.beats:
            items.extend([
                (f"{beat.id} narration", beat.say), (f"{beat.id} caption", beat.caption),
                (f"{beat.id} chapter", beat.chapter), (f"{beat.id} callout", beat.callout),
                (f"{beat.id} screen", beat.screen_text), (f"{beat.id} address", beat.url_path),
            ])
            for step in beat.steps:
                items.extend([(f"{beat.id} step {step.index}", step.intent), (f"{beat.id} key", step.key_display)])
        return [(where, text) for where, text in items if text]

    def canonical_json(self) -> str:
        """JSON used for the confirmation code: everything except the code itself.

        ``look`` is left out too: it only styles the cards, and a server from before it existed
        drops it on parsing, so signing it would break uploads to that server.
        """
        data = self.model_dump(mode="json", exclude={"confirmation_code", "look"})
        return json.dumps(data, sort_keys=True, separators=(",", ":"))

    def compute_confirmation_code(self) -> str:
        return hashlib.sha256(self.canonical_json().encode()).hexdigest()[:12]


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
