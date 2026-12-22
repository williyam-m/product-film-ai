"""Dub the visible beats of a finished film. Preserve the video stream and all seek times."""

from __future__ import annotations

import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

from pfa.manifest import Manifest

from . import motion
from .media import SR, MediaError, ffmpeg
from .render import soundtrack
from .timeline import Segment, Timeline
from .tts import Narrator, TTSError

MAX_SPEED = 1.25
# The OS and eSpeak use different identifiers for regional voices.
MAC_LOCALES = {"es": "es-ES", "pt": "pt-PT", "fr": "fr-FR", "no": "nb-NO", "zh-Hans": "zh-CN", "zh-Hant": "zh-TW"}
ESPEAK_CODES = {"en": "en-us", "es-MX": "es-419", "fr": "fr-fr", "no": "nb", "zh-Hans": "cmn", "zh-Hant": "cmn"}


def _list_voices(exe, *args):
    if not exe:
        return []
    try:
        return subprocess.check_output([exe, *args], text=True, encoding="utf-8", timeout=6, stderr=subprocess.DEVNULL).splitlines()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return []


@lru_cache(maxsize=1)
def _installed():
    mac, linux = [], set()
    for row in _list_voices(shutil.which("say"), "-v", "?"):
        if match := re.match(r"(.+?)\s+([a-z]+)_([A-Z0-9]+)\s+#", row):
            name, lang, region = match.groups()
            mac.append((name, f"{lang}-{region}"))
    for row in _list_voices(shutil.which("espeak-ng") or shutil.which("espeak"), "--voices"):
        fields = row.split()
        if len(fields) > 1 and fields[0].isdigit():
            linux.add(fields[1].lower())
    return mac, linux


def voices(code):
    """Only offer explicit installed matches. Never fall back to an English or silent track."""
    mac, linux = _installed()
    locale = MAC_LOCALES.get(code, code)
    result = {}
    for name, language in sorted(mac, key=lambda pair: "(" in pair[0]):
        if language == locale or language.startswith(locale + "-"):
            result["say:" + name] = f"{name} · {language}"
    variant = ESPEAK_CODES.get(code, code.lower())
    if variant in linux:
        result["espeak:" + variant] = f"eSpeak · {variant}"
    return result


def _compress(audio, speed):
    # atempo preserves pitch but may return a few more samples than predicted.
    result = subprocess.run(
        [ffmpeg(), "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
         "-af", f"atempo={speed:.6f}", "-f", "f32le", "pipe:1"],
        input=audio.tobytes(), capture_output=True, timeout=30, check=True,
    )
    return np.frombuffer(result.stdout, dtype="<f4")


def _fit(audio, window):
    """Borrow the original pauses first. Keep a small breath at both ends, even after fitting."""
    limit = int((window - 0.12) * SR)
    speed = 1.0
    if len(audio) > limit:
        if limit <= 0 or len(audio) > MAX_SPEED * limit:
            return None, None
        speed = min(MAX_SPEED, len(audio) / max(1, limit - int(0.025 * SR)))
        audio = _compress(audio, speed)
        if len(audio) > limit:
            return None, None
    if not len(audio) or not np.isfinite(audio).all() or np.max(np.abs(audio)) < 0.001:
        raise TTSError("The voice returned no speech.")
    return audio, round(speed, 3)


def render_dub(*, work: Path, video, timeline, style, manifest, lines, code, voice, cache, progress):
    if voice not in voices(code):
        raise TTSError("Voice unavailable on this worker.")
    engine, speaker = voice.split(":", 1)
    narrator = Narrator(cache, engine, native=True)
    tl = Timeline(duration=timeline["duration"], segments=[Segment(**s) for s in timeline["segments"]])
    clips, report = [], {}
    for i, seg in enumerate(tl.beats(), 1):
        # Neither renderer should interpret embedded speech commands from an editor.
        text = lines[seg.beat_id].replace("[", " ").replace("]", " ")
        line = narrator.voice_line(text, speaker)
        audio, speed = _fit(line.audio, seg.duration)
        report[seg.beat_id] = {"seconds": round(line.seconds, 3), "window": round(seg.duration, 3), "speed": speed}
        if audio is not None:
            lead = max(0.06, min(seg.voice_start - seg.out_start, seg.duration - len(audio) / SR - 0.06))
            clips.append((seg.out_start + lead, audio))
        progress(i)
    if len(clips) != len(report):
        return report, None  # Report every overflow together. Never cut off a word.
    clicks, keys = motion.sound_events(Manifest.model_validate(manifest), tl)
    wav = soundtrack(work, style, tl, clips, clicks, keys)
    output = work / "dub.mp4"
    result = subprocess.run(
        [ffmpeg(), "-nostdin", "-v", "error", "-i", str(video), "-i", str(wav),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
         # The master may run past the rounded timeline. Only pad the new soundtrack.
         "-af", "apad", "-shortest", "-movflags", "+faststart", str(output)],
        capture_output=True, timeout=180,
    )
    if result.returncode or not output.stat().st_size:
        raise MediaError("Could not mux this cut.")
    return report, output
