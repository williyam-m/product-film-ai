"""The soundtrack: narration, a generated music bed with ducking, clicks and key sounds.

Music beds are synthesized here (no samples, no licences to track): soft chord pads with a
slow swell, and for ``upbeat`` a gentle pulse. Same inputs always give the same audio.
"""

from __future__ import annotations

import numpy as np

from .media import SR

# Chord progressions as MIDI notes (I–V–vi–IV in C, and a calmer ii–V–I–vi).
PROGRESSIONS = {
    "calm": [[57, 60, 64, 69], [55, 59, 62, 67], [53, 57, 60, 65], [52, 55, 60, 64]],
    "upbeat": [[48, 55, 64, 67], [55, 59, 62, 67], [57, 60, 64, 69], [53, 57, 60, 65]],
    "focus": [[50, 57, 62, 65], [55, 59, 62, 65], [48, 55, 60, 64], [57, 60, 64, 67]],
}
MUSIC_STYLES = ["calm", "upbeat", "focus", "none"]


def _midi(n: int) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def _pad(freq: float, n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / SR
    detune = 1 + rng.uniform(-0.0025, 0.0025)
    wave = (
        np.sin(2 * np.pi * freq * t)
        + 0.35 * np.sin(2 * np.pi * freq * 2 * detune * t)
        + 0.12 * np.sin(2 * np.pi * freq * 3 * t)
        + 0.25 * np.sin(2 * np.pi * freq * 0.5 * t)
    )
    vib = 1 + 0.08 * np.sin(2 * np.pi * rng.uniform(0.15, 0.3) * t + rng.uniform(0, 6.28))
    return (wave * vib).astype(np.float32)


def music_bed(seconds: float, style: str = "calm", seed: int = 7, n: int | None = None) -> np.ndarray:
    """Stereo (n, 2) float32 bed at roughly -18 dBFS. Pass ``n`` for an exact sample count."""
    n = int(round(seconds * SR)) if n is None else n
    if style == "none" or n <= 0:
        return np.zeros((max(n, 0), 2), dtype=np.float32)
    prog = PROGRESSIONS.get(style, PROGRESSIONS["calm"])
    rng = np.random.default_rng(seed)
    bar = 4.0 if style != "upbeat" else 2.0
    bar_n = int(bar * SR)
    fade = int(0.9 * SR)
    left = np.zeros(n + bar_n, dtype=np.float32)
    right = np.zeros(n + bar_n, dtype=np.float32)
    env = np.ones(bar_n + fade, dtype=np.float32)
    env[:fade] = np.linspace(0, 1, fade) ** 1.5
    env[-fade:] = np.linspace(1, 0, fade) ** 1.5
    i = 0
    pos = 0
    while pos < n:
        chord = prog[i % len(prog)]
        for k, note in enumerate(chord):
            tone = _pad(_midi(note), bar_n + fade, rng) * env
            pan = 0.5 + 0.35 * ((k % 2) * 2 - 1) * (0.5 + 0.5 * rng.random())
            seg = slice(pos, min(pos + bar_n + fade, len(left)))
            ln = seg.stop - seg.start
            left[seg] += tone[:ln] * (1 - pan)
            right[seg] += tone[:ln] * pan
        pos += bar_n
        i += 1
    if style == "upbeat":
        beat = int(SR * 0.5)
        click = np.exp(-np.linspace(0, 30, int(0.12 * SR))).astype(np.float32)
        tone = np.sin(2 * np.pi * 110 * np.arange(len(click)) / SR).astype(np.float32) * click
        for p in range(0, n, beat):
            e = min(p + len(tone), len(left))
            left[p:e] += tone[: e - p] * 1.4
            right[p:e] += tone[: e - p] * 1.4
    bed = np.stack([left[:n], right[:n]], axis=1)
    # Gentle low-pass (one-pole impulse response, FFT convolution) to keep it soft under a voice.
    a = 0.12
    kernel = (a * (1 - a) ** np.arange(256)).astype(np.float32)
    del left, right
    # A single FFT of a long training film can consume gigabytes. Overlap-save retains
    # the exact FIR history, even at the last short block.
    size = 65536
    history = len(kernel) - 1
    kf = np.fft.rfft(kernel, size)
    for ch in range(2):
        previous = np.zeros(history, dtype=np.float32)
        for start in range(0, n, size - history):
            dest = bed[start:start + size - history, ch]
            block = np.concatenate((previous, dest))
            previous = block[-history:]
            dest[:] = np.fft.irfft(np.fft.rfft(block, size) * kf, size)[history:history + len(dest)]
    peak = float(np.max(np.abs(bed))) or 1.0
    bed *= 0.125 / peak
    # Fade in and out.
    fi, fo = int(1.2 * SR), int(2.0 * SR)
    bed[:fi] *= np.linspace(0, 1, min(fi, n))[:, None]
    bed[-fo:] *= np.linspace(1, 0, min(fo, n))[:, None]
    return bed


def click_sound(seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(0.045 * SR)
    t = np.arange(n) / SR
    noise = rng.normal(0, 1, n).astype(np.float32)
    body = np.sin(2 * np.pi * 1900 * t) * 0.6 + np.sin(2 * np.pi * 3400 * t) * 0.3
    env = np.exp(-t * 140)
    return ((noise * 0.35 + body) * env * 0.33).astype(np.float32)


def key_sound(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(0.03 * SR)
    t = np.arange(n) / SR
    f = rng.uniform(2300, 3100)
    noise = rng.normal(0, 1, n).astype(np.float32)
    env = np.exp(-t * 210)
    return ((noise * 0.5 + np.sin(2 * np.pi * f * t) * 0.4) * env * 0.12).astype(np.float32)


def _add(buf: np.ndarray, start: int, clip: np.ndarray, gain: float = 1.0) -> None:
    if start >= len(buf) or start + len(clip) <= 0:
        return
    s = max(0, start)
    c = clip[s - start :]
    e = min(len(buf), s + len(c))
    buf[s:e] += c[: e - s] * gain


def duck_envelope(voice: np.ndarray, depth: float = 0.28, attack: float = 0.08, release: float = 0.45) -> np.ndarray:
    """Gain curve for the music: ``depth`` while the voice speaks, 1 otherwise."""
    hop = int(0.02 * SR)
    frames = max(1, len(voice) // hop + 1)
    energy = np.zeros(frames, dtype=np.float32)
    for i in range(frames):
        blk = voice[i * hop : (i + 1) * hop]
        energy[i] = float(np.sqrt(np.mean(blk * blk))) if len(blk) else 0.0
    active = (energy > 0.01).astype(np.float32)
    # Hold through short gaps between words.
    hold = int(0.35 / 0.02)
    held = active.copy()
    last = -hold - 1
    for i in range(frames):
        if active[i]:
            last = i
        elif i - last <= hold:
            held[i] = 1.0
    target = 1.0 - held * (1.0 - depth)
    g = np.empty_like(target)
    cur = 1.0
    a_k = 1 - np.exp(-0.02 / attack)
    r_k = 1 - np.exp(-0.02 / release)
    for i, tv in enumerate(target):
        cur += (tv - cur) * (a_k if tv < cur else r_k)
        g[i] = cur
    result = np.empty_like(voice, dtype=np.float32)
    for start in range(0, len(voice), hop * 1000):
        dest = result[start:start + hop * 1000]
        curve = g[start // hop:start // hop + 1001]
        dest[:] = np.interp(np.arange(len(dest)), np.arange(len(curve)) * hop, curve)
    return result


def mix(
    duration: float,
    voice_clips: list[tuple[float, np.ndarray]],
    clicks: list[float],
    keys: list[float],
    music_style: str = "calm",
    music_volume: float = 0.16,
    click_sounds: bool = True,
    key_sounds: bool = True,
    accents: tuple[float, ...] = (),
) -> np.ndarray:
    n = int(duration * SR) + SR // 10
    voice = np.zeros(n, dtype=np.float32)
    for t, clip in voice_clips:
        _add(voice, int(t * SR), clip)
    fx = np.zeros(n, dtype=np.float32)
    if click_sounds:
        c = click_sound()
        for t in clicks:
            _add(fx, int(t * SR), c)
    if key_sounds:
        for i, t in enumerate(keys):
            _add(fx, int(t * SR), key_sound(i % 12))
    if music_style != "none" and music_volume:
        # A short rising interval on the reveal, synthesized with a soft attack.
        for at in accents:
            ts = np.arange(int(SR * 0.55)) / SR
            env = (1 - np.exp(-ts * 150)) * np.exp(-ts * 14)
            for delay, note in [(0, 72), (0.09, 79)]:
                _add(fx, int((at + delay) * SR), np.sin(2 * np.pi * _midi(note) * ts) * env, music_volume * 0.65)
        out = music_bed(n / SR, music_style, n=n)
        out *= (duck_envelope(voice) * (music_volume / 0.16))[:, None]
    else:
        out = np.zeros((n, 2), dtype=np.float32)
    voice *= 0.98
    fx *= 0.8
    voice += fx
    del fx
    out += voice[:, None]
    peak = float(np.max(np.abs(out))) if len(out) else 0.0
    if peak > 0.98:
        out *= 0.98 / peak
    return out
