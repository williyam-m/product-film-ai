"""Common recorder interface and step model."""

from __future__ import annotations

import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..manifest import Box, StepEvent
from .frames import FrameBuffer

ENV_REF = re.compile(r"\$env:([A-Za-z_][A-Za-z0-9_]*)")


class Target(BaseModel):
    """Finds an element. Prefer role+name, then label/placeholder/text, then selector."""

    model_config = ConfigDict(extra="forbid")
    role: str | None = None
    name: str | None = None
    text: str | None = None
    label: str | None = None
    placeholder: str | None = None
    selector: str | None = Field(None, description="CSS selector (last resort) or '@x,y' for a point.")
    nth: int | None = None
    exact: bool | None = None
    match: str | None = Field(None, description="Terminal: a regex over the visible screen.")


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str
    target: Target | None = None
    to: Target | None = None
    value: str | None = None
    ms: int | None = None
    until: str | None = None
    intent: str | None = None


class StepError(RuntimeError):
    """A step could not be performed. The beat is not kept."""


@dataclass
class BeatResult:
    t0: float
    t1: float
    times: list[float]
    frames: list[bytes]
    steps: list[StepEvent] = field(default_factory=list)
    screen_text: str = ""
    focus: Box | None = None
    url_path: str | None = None
    typed_text: list[str] = field(default_factory=list)


class EnvResolver:
    """Resolves ``$env:NAME`` from an env file and the shell, without ever logging values."""

    def __init__(self, env: dict[str, str] | None = None):
        self.env = dict(env or {})

    def resolve(self, value: str) -> str:
        def sub(m: re.Match[str]) -> str:
            name = m.group(1)
            if name in self.env:
                return self.env[name]
            if name in os.environ:
                return os.environ[name]
            raise StepError(f"$env:{name} is not set in the env file or the shell.")

        return ENV_REF.sub(sub, value)


class Recorder(ABC):
    kind: str = "web"

    def __init__(self) -> None:
        self.buffer = FrameBuffer()

    @abstractmethod
    async def start(self, options: dict[str, Any]) -> None: ...

    @abstractmethod
    async def run_beat(self, steps: list[Step], focus: Target | None) -> BeatResult: ...

    @abstractmethod
    async def run_off_camera(self, steps: list[Step]) -> None: ...

    @abstractmethod
    async def screenshot(self, max_width: int = 1100) -> bytes: ...

    @abstractmethod
    async def outline(self) -> str: ...

    @abstractmethod
    async def screen_text(self) -> str: ...

    async def apply_swaps(self, swaps: list[tuple[str, str]], whole_words: bool = True) -> int:
        return 0

    async def read_look(self) -> dict | None:
        """The app's colours, fonts and corner radius as it renders them, or None (a terminal)."""
        return None

    @property
    def guard_stats(self) -> tuple[int, list[str]]:
        return 0, []

    @property
    def viewport(self) -> tuple[int, int]:
        return (1440, 900)

    @abstractmethod
    async def close(self) -> None: ...
