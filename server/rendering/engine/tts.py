"""Narrator voices.

Engines, tried in order for ``auto``: Microsoft Edge neural voices (``edge-tts``, needs
network), macOS ``say``, ``espeak-ng``/``espeak``. ``silent`` makes timing-only silence so a
film still renders (with step notes instead of a voice) on a worker with no engine.

Every line is cached by (engine, voice, text) so re-renders after an edit only voice the
lines that changed.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .media import SR, MediaError, decode_audio

log = logging.getLogger(__name__)

VOICES = [
    {"id": "en-US-AndrewNeural", "label": "Andrew (US, warm)", "engine": "edge"},
    {"id": "en-US-AvaNeural", "label": "Ava (US, bright)", "engine": "edge"},
    {"id": "en-US-BrianNeural", "label": "Brian (US, casual)", "engine": "edge"},
    {"id": "en-US-EmmaNeural", "label": "Emma (US, clear)", "engine": "edge"},
    {"id": "en-GB-RyanNeural", "label": "Ryan (UK)", "engine": "edge"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia (UK)", "engine": "edge"},
    {"id": "en-AU-WilliamNeural", "label": "William (AU)", "engine": "edge"},
    {"id": "en-IN-NeerjaNeural", "label": "Neerja (IN)", "engine": "edge"},
]
SAY_VOICE = {"en-GB": "Daniel", "en-AU": "Karen", "en-IN": "Rishi"}


class TTSError(RuntimeError):
    pass


@dataclass
class Line:
    audio: np.ndarray  # mono float32 at SR
    engine: str

    @property
    def seconds(self) -> float:
        return len(self.audio) / SR


def _trim(a: np.ndarray, thresh: float = 0.006) -> np.ndarray:
    idx = np.where(np.abs(a) > thresh)[0]
    if len(idx) == 0:
        return a
    start = max(0, idx[0] - int(0.02 * SR))
    end = min(len(a), idx[-1] + int(0.06 * SR))
    return a[start:end]


def _normalize(a: np.ndarray, peak: float = 0.89) -> np.ndarray:
    m = float(np.max(np.abs(a))) if len(a) else 0.0
    return a * (peak / m) if m > 1e-4 else a


async def _edge(text: str, voice: str, out: Path) -> None:
    import edge_tts

    last: Exception | None = None
    for attempt in range(3):
        try:
            com = edge_tts.Communicate(text, voice, rate="+4%")
            # Bound the entire transfer, including stalls after a successful connection.
            await asyncio.wait_for(com.save(str(out)), timeout=15)
            if out.exists() and out.stat().st_size > 1000:
                return
        except Exception as exc:  # NoAudioReceived and network hiccups are retried
            last = exc
        if attempt < 2:
            await asyncio.sleep(0.8)
    raise TTSError(f"edge-tts failed: {last}")


def _say(text: str, voice: str, out: Path, native: bool = False) -> None:
    say = shutil.which("say")
    if not say:
        raise TTSError("macOS say is not available.")
    v = voice if native else SAY_VOICE.get(voice[:5], "Samantha")
    # Let say choose its native AIFF encoding. Some macOS versions reject LEF32
    # in AIFF. decode_audio already converts any sample rate to 48 kHz float.
    args = ["-r", "185", "-o", str(out)]
    res = subprocess.run([say, "-v", v, *args], input=text.encode(), capture_output=True, timeout=45)
    if res.returncode != 0 and not native:
        res = subprocess.run([say, *args], input=text.encode(), capture_output=True, timeout=45)
    if res.returncode != 0 or not out.exists():
        raise TTSError("say failed")


def _espeak(text: str, voice: str, out: Path, native: bool = False) -> None:
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        raise TTSError("espeak is not available.")
    v = voice if native else "en-us"
    res = subprocess.run([exe, "-v", v, "-s", "165", "-w", str(out), "--stdin"], input=text.encode(), capture_output=True, timeout=45)
    if res.returncode != 0:
        raise TTSError("espeak failed")


class Narrator:
    def __init__(self, cache_dir: Path, engine: str = "auto", *, native: bool = False):
        self.native = native
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.engine = engine
        self._dead: set[str] = set()

    def _order(self) -> list[str]:
        if self.engine != "auto":
            return [self.engine]
        return ["edge", "say", "espeak", "silent"]

    def _key(self, engine: str, voice: str, text: str) -> str:
        namespace = "native:" if self.native else ""
        return hashlib.sha256(f"{namespace}{engine}|{voice}|{text}".encode()).hexdigest()[:24]

    def voice_line(self, text: str, voice: str) -> Line:
        errors = []
        for engine in self._order():
            if engine in self._dead:
                continue
            if engine == "silent":
                from pfa.lint import speech_seconds

                return Line(np.zeros(int(speech_seconds(text) * SR), dtype=np.float32), "silent")
            key = self._key(engine, voice, text)
            cached = self.cache_dir / f"{key}.f32"
            if cached.exists():
                return Line(np.fromfile(cached, dtype=np.float32), engine)
            # Concurrent workers can voice the same line. Publish a complete cache entry atomically.
            temp = tempfile.TemporaryDirectory(dir=self.cache_dir)
            raw = Path(temp.name) / {"edge": "speech.mp3", "say": "speech.aiff"}.get(engine, "speech.wav")
            try:
                if engine == "edge":
                    asyncio.run(_edge(text, voice, raw))
                elif engine == "say":
                    _say(text, voice, raw, self.native)
                elif engine == "espeak":
                    _espeak(text, voice, raw, self.native)
                audio = _normalize(_trim(decode_audio(raw)))
                if len(audio) < SR * 0.2:
                    raise TTSError("The voice came back empty.")
                entry = raw.with_suffix(".f32")
                audio.astype(np.float32).tofile(entry)
                entry.replace(cached)
                return Line(audio, engine)
            except (TTSError, MediaError, OSError, subprocess.TimeoutExpired) as exc:
                errors.append(f"{engine}: {exc}")
                log.warning("TTS engine %s failed: %s", engine, exc)
                # Once retries are exhausted, stop paying the outage cost per line.
                self._dead.add(engine)
            finally:
                temp.cleanup()
        raise TTSError("No voice engine worked: " + "; ".join(errors))


def booth_line(path: Path) -> Line:
    """A line the person read in the booth, cleaned up a little."""
    a = decode_audio(path)
    return Line(_normalize(_trim(a, 0.01), 0.85), "booth")
