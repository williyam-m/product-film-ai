"""Timestamped frame capture and constant-frame-rate encoding.

Capture sources (CDP screencast, terminal renderer) push JPEG frames with a wall-clock
timestamp. A beat keeps the frames inside its window; :func:`encode_segment` turns them
into an exact-length CFR H.264 segment by repeating the latest frame at each tick.
"""

from __future__ import annotations

import bisect
import math
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

FPS = 30


class EncodeError(RuntimeError):
    pass


@dataclass
class FrameBuffer:
    """Thread-safe store of (time, jpeg) frames. Keeps only what an open window needs."""

    _times: list[float] = field(default_factory=list)
    _frames: list[bytes] = field(default_factory=list)
    _last: tuple[float, bytes] | None = None
    _window_start: float | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def push(self, jpeg: bytes, t: float | None = None) -> None:
        t = time.time() if t is None else t
        with self._lock:
            if self._window_start is not None:
                self._times.append(t)
                self._frames.append(jpeg)
            self._last = (t, jpeg)

    @property
    def last_frame(self) -> bytes | None:
        with self._lock:
            return self._last[1] if self._last else None

    def open_window(self) -> float:
        with self._lock:
            t0 = time.time()
            self._window_start = t0
            self._times.clear()
            self._frames.clear()
            if self._last is not None:
                # The state on screen when the window opens is its first frame.
                self._times.append(t0)
                self._frames.append(self._last[1])
            return t0

    def close_window(self) -> tuple[float, list[float], list[bytes]]:
        with self._lock:
            t0 = self._window_start or time.time()
            times, frames = list(self._times), list(self._frames)
            self._window_start = None
            self._times.clear()
            self._frames.clear()
            return t0, times, frames


def frame_plan(t0: float, t1: float, times: list[float], fps: int = FPS) -> list[int]:
    """Index of the frame to show at each CFR tick in [t0, t1)."""
    if not times:
        return []
    n = max(1, math.ceil((t1 - t0) * fps))
    plan = []
    for i in range(n):
        t = t0 + i / fps
        idx = bisect.bisect_right(times, t) - 1
        plan.append(max(0, idx))
    return plan


def encode_segment(
    out_path: Path,
    t0: float,
    t1: float,
    times: list[float],
    frames: list[bytes],
    fps: int = FPS,
    crf: int = 18,
    size: tuple[int, int] | None = None,
) -> int:
    """Encode the window as CFR H.264 at ``size``. Returns the number of frames written.

    Every segment of a take must share one size so they concatenate without re-encoding.
    """
    plan = frame_plan(t0, t1, times, fps)
    if not plan:
        raise EncodeError("No frames were captured for this beat.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = size if size else (0, 0)
    scale = f"scale={w // 2 * 2}:{h // 2 * 2}" if size else "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps), "-i", "-",
        "-vf", f"{scale}:flags=lanczos,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
        "-r", str(fps), "-movflags", "+faststart", str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for idx in plan:
            proc.stdin.write(frames[idx])
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode(errors="ignore") if proc.stderr else ""
    if proc.wait() != 0:
        raise EncodeError(f"ffmpeg failed: {err[-400:]}")
    return len(plan)


def concat_segments(segments: list[Path], out_path: Path) -> None:
    """Concatenate segments encoded with identical settings, without re-encoding."""
    lst = out_path.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in segments))
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", str(lst),
        "-c", "copy", "-movflags", "+faststart", str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    lst.unlink(missing_ok=True)
    if res.returncode != 0:
        raise EncodeError(f"ffmpeg concat failed: {res.stderr[-400:]}")

