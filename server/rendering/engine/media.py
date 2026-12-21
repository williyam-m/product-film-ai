"""ffmpeg helpers: decode audio to numpy, read video frames, write WAV."""

from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 48000


class MediaError(RuntimeError):
    pass


def ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise MediaError("ffmpeg is not installed on the render worker.")
    return exe


def decode_audio(path: Path, sr: int = SR) -> np.ndarray:
    """Any audio/video file to mono float32 at ``sr``."""
    res = subprocess.run(
        [ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        capture_output=True,
    )
    if res.returncode != 0:
        raise MediaError(f"Could not decode audio {path.name}: {res.stderr.decode(errors='ignore')[-300:]}")
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def write_wav(path: Path, stereo: np.ndarray, sr: int = SR) -> None:
    """``stereo`` is float32 (n, 2) in [-1, 1]."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        for start in range(0, len(stereo), sr):
            data = (np.clip(stereo[start:start + sr], -1.0, 1.0) * 32767).astype("<i2")
            w.writeframesraw(data.tobytes())


def probe_video_size(path: Path) -> tuple[int, int]:
    res = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    import re

    m = re.search(r"Video: .*?, (\d{2,5})x(\d{2,5})", res.stderr)
    if not m:
        raise MediaError(f"Could not read the video size of {path.name}.")
    return int(m.group(1)), int(m.group(2))


class FrameReader:
    """Sequential RGB frames from a video at a fixed rate."""

    def __init__(self, path: Path, fps: int, size: tuple[int, int] | None = None):
        self.w, self.h = size or probe_video_size(path)
        self.fps = fps
        self.frame_bytes = self.w * self.h * 3
        self.proc = subprocess.Popen(
            [ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-vf", f"fps={fps}",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE,
        )
        self.index = -1
        self.current: bytes | None = None

    def get(self, index: int) -> bytes:
        while self.index < index:
            buf = self.proc.stdout.read(self.frame_bytes)
            if len(buf) < self.frame_bytes:
                break  # end of footage: keep the last frame
            self.current = buf
            self.index += 1
        if self.current is None:
            raise MediaError("The footage has no frames.")
        return self.current

    def close(self) -> None:
        self.proc.kill()
        self.proc.stdout.close()
        self.proc.wait()


def read_small_frames(path: Path, fps: int, size: int, max_seconds: float) -> list[bytes]:
    """All frames of a short clip, center-cropped square and scaled (camera bubble)."""
    res = subprocess.run(
        [ffmpeg(), "-hide_banner", "-loglevel", "error", "-i", str(path), "-t", f"{max_seconds:.2f}",
         "-vf", f"fps={fps},crop='min(iw,ih)':'min(iw,ih)',scale={size}:{size}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
    )
    if res.returncode != 0:
        return []
    n = size * size * 3
    data = res.stdout
    return [data[i : i + n] for i in range(0, len(data) - n + 1, n)]


def has_video_stream(path: Path) -> bool:
    res = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    return "Video:" in res.stderr
