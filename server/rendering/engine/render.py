"""The render pipeline, as steps over a work directory (no Django in here).

    work/spec.json       inputs: manifest, edits, style, brand, footage, booth takes
    work/voices/*.f32    one voiced line per beat (48 kHz mono float32)
    work/plan.json       timeline + motion plan + chunk ranges
    work/chunks/*.mp4    video chunks, rendered in parallel
    work/out/*           film.mp4, poster.jpg, captions.vtt, chapters.vtt, social.mp4, preview.gif

Each step is idempotent, so Temporal can retry any of them. Chunks run in their own
process (``python -m rendering.engine.render chunk <work> <k>``) for real parallelism.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from pfa.manifest import Manifest

from . import audio as audio_mod
from . import motion, timeline
from .compositor import Assets, Compositor
from .fonts import font_path, use_brand_fonts
from .media import SR, FrameReader, MediaError, ffmpeg, has_video_stream, read_small_frames, write_wav
from .style import BrandLook
from .tts import Narrator, booth_line

QUALITY = {"720p": (1280, 720), "1080p": (1920, 1080)}
MIN_CHUNK_FRAMES = 120


class RenderError(RuntimeError):
    pass


# ------------------------------------------------------------------------------- spec
def load_spec(work: Path) -> dict:
    return json.loads((work / "spec.json").read_text())


def write_spec(work: Path, spec: dict) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "spec.json").write_text(json.dumps(spec, indent=1, default=str))


def _manifest(spec: dict) -> Manifest:
    return Manifest.model_validate(spec["manifest"])


def _style(spec: dict) -> dict:
    return {**(spec.get("style") or {}), **((spec.get("edits") or {}).get("style") or {})}


def effective_frame(m: Manifest, style: dict) -> str:
    """The window frame a film is cut in: what was recorded, or the look's choice where it fits.

    ``auto`` keeps the recorded frame; ``none`` drops it; ``browser`` only suits web films (a
    desktop app or a terminal has no address bar); ``window`` is a plain title bar.
    """
    want = str(style.get("frame") or "auto").lower()
    if want == "none":
        return "none"
    if want == "browser" and m.kind == "web":
        return "browser"
    if want == "window":
        return "terminal" if m.kind == "terminal" else "window"
    return m.frame


def _display_host(m: Manifest, look_name: str) -> str:
    """What the frame's bar shows: the address for web films, the window's title otherwise."""
    if m.display_host:
        return m.display_host
    if m.kind == "web":
        return "localhost"
    return m.app_name or ("Terminal" if m.kind == "terminal" else look_name)


# ------------------------------------------------------------------------------- 1. voice
def voice_lines(work: Path, tts_engine: str = "auto", cache_dir: Path | None = None) -> dict:
    """Voice every visible line. Returns {beat_id: seconds} and the engines used."""
    spec = load_spec(work)
    m = _manifest(spec)
    style = _style(spec)
    edits = spec.get("edits") or {}
    vdir = work / "voices"
    vdir.mkdir(exist_ok=True)
    narrator = Narrator(cache_dir or work / "tts-cache", "silent" if style.get("voice") == "none" else tts_engine)
    voice = style.get("voice") or "en-US-AndrewNeural"
    booth = spec.get("booth") or {}
    durations: dict[str, float] = {}
    engines: dict[str, str] = {}
    for beat, e in timeline.effective_beats(m, edits):
        text = timeline.line_text(beat, e)
        take = booth.get(beat.id)
        if take and Path(take["path"]).exists():
            line = booth_line(Path(take["path"]))
        else:
            line = narrator.voice_line(text, voice)
        line.audio.astype(np.float32).tofile(vdir / f"{beat.id}.f32")
        durations[beat.id] = round(line.seconds, 3)
        engines[beat.id] = line.engine
    out = {"durations": durations, "engines": engines}
    (work / "voices.json").write_text(json.dumps(out))
    return out


# ------------------------------------------------------------------------------- 2. plan
def make_plan(work: Path, parallelism: int = 4) -> dict:
    spec = load_spec(work)
    m = _manifest(spec)
    style = _style(spec)
    voices = json.loads((work / "voices.json").read_text())
    tl = timeline.plan(m, voices["durations"], spec.get("edits") or {}, style)
    out_size = QUALITY.get(style.get("quality") or "1080p", QUALITY["1080p"])
    layout = motion.make_layout(out_size, (m.viewport.width, m.viewport.height), effective_frame(m, style))
    fps = m.fps
    mp = motion.build(m, tl, layout, fps, style)
    n = len(mp.camera)
    size = max(MIN_CHUNK_FRAMES, math.ceil(n / max(1, parallelism)))
    chunks = [[a, min(a + size, n)] for a in range(0, n, size)]
    plan = {
        "timeline": tl.as_dict(),
        "layout": layout.as_dict(),
        "motion": mp.as_dict(),
        "frames": n,
        "fps": fps,
        "out_size": list(out_size),
        "chunks": chunks,
    }
    plan["timeline"]["tour"] = motion.tour_stops(m, tl, layout, mp)
    (work / "plan.json").write_text(json.dumps(plan))
    (work / "out").mkdir(exist_ok=True)
    (work / "out" / "captions.vtt").write_text(timeline.captions_vtt(tl))
    (work / "out" / "chapters.vtt").write_text(timeline.chapters_vtt(tl))
    return {"frames": n, "chunks": len(chunks), "duration": tl.duration}


def _load_plan(work: Path, spec: dict) -> tuple[Manifest, timeline.Timeline, motion.Layout, motion.Plan, dict]:
    m = _manifest(spec)
    style = _style(spec)
    plan = json.loads((work / "plan.json").read_text())
    voices = json.loads((work / "voices.json").read_text())
    tl = timeline.plan(m, voices["durations"], spec.get("edits") or {}, style)
    L = motion.Layout(**plan["layout"])
    mo = plan["motion"]
    mp = motion.Plan(
        camera=[tuple(c) for c in mo["camera"]],
        cursor=[tuple(c) if c else None for c in mo["cursor"]],
        clicks=[tuple(c) for c in mo["clicks"]],
        keys=mo["keys"],
        keycaps=[tuple(k) for k in mo["keycaps"]],
        callouts=[tuple(c) for c in mo["callouts"]],
        highlights=[tuple(h) for h in mo["highlights"]],
    )
    return m, tl, L, mp, plan


def _assets(spec: dict, m: Manifest, L: motion.Layout, out_size: tuple[int, int], footage_size: tuple[int, int]) -> Assets:
    style = _style(spec)
    brand = dict(spec.get("brand") or {})
    brand["style"] = style
    look = BrandLook.from_dict(brand)
    use_brand_fonts(brand.get("font_files"))
    cta = (spec.get("edits") or {}).get("cta", m.cta.model_dump() if m.cta else None)
    return Assets(
        layout=L,
        look=look,
        out=out_size,
        frame=effective_frame(m, style),
        display_host=_display_host(m, look.name),
        title=((spec.get("edits") or {}).get("title") or m.title),
        kicker=((spec.get("edits") or {}).get("kicker", m.kicker) or ""),
        subtitle=((spec.get("edits") or {}).get("subtitle", m.subtitle) or ""),
        cta_label=cta["label"] if cta else "",
        cta_url=(cta.get("url") or "") if cta else "",
        app_name=m.app_name or look.name,
        footage_size=footage_size,
    )


# ------------------------------------------------------------------------------- 3. chunks
def _probe_footage(path: Path) -> tuple[int, int]:
    from .media import probe_video_size

    return probe_video_size(path)


def _bubbles(spec: dict, tl: timeline.Timeline, fps: int, size: int) -> dict[str, list[bytes]]:
    out: dict[str, list[bytes]] = {}
    for seg in tl.beats():
        take = (spec.get("booth") or {}).get(seg.beat_id)
        if take and take.get("camera") and Path(take["path"]).exists() and has_video_stream(Path(take["path"])):
            frames = read_small_frames(Path(take["path"]), fps, size, seg.duration)
            if frames:
                # line up with the voice lead-in
                lead = int(timeline.VOICE_LEAD * fps)
                out[seg.beat_id] = [frames[0]] * lead + frames
    return out


def render_chunk(work: Path, k: int) -> Path:
    spec = load_spec(work)
    m, tl, L, mp, plan = _load_plan(work, spec)
    a, b = plan["chunks"][k]
    fps = plan["fps"]
    out_size = tuple(plan["out_size"])
    footage = Path(spec["footage"])
    fsize = _probe_footage(footage)
    A = _assets(spec, m, L, out_size, fsize)
    style = _style(spec)
    bubble = int(230 * out_size[0] / 1920)
    comp = Compositor(A, tl, mp, fps, bool(style.get("burn_captions", True)), _bubbles(spec, tl, fps, bubble), bubble)

    def footage_index(seg, t: float) -> int:
        return max(0, int(round(seg.footage_time(t) * fps)))

    # Footage indexes in this chunk are non-decreasing: seek once, read forward.
    first_idx = None
    for i in range(a, b):
        seg = tl.at(i / fps)
        if seg.kind == "beat":
            first_idx = footage_index(seg, i / fps)
            break
    reader = None
    if first_idx is not None:
        reader = _SeekReader(footage, fps, fsize, first_idx)

    chunk_dir = work / "chunks"
    chunk_dir.mkdir(exist_ok=True)
    out = chunk_dir / f"{k:04d}.mp4"
    tmp = chunk_dir / f"{k:04d}.part.mp4"
    W, H = out_size
    enc = subprocess.Popen(
        [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
         "-pix_fmt", "yuv420p", "-r", str(fps), "-movflags", "+faststart", str(tmp)],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    edge_cache: dict[str, Image.Image] = {}
    # Capture outcomes for guides and controls for tours without a second decode.
    guide_frames = {
        round((step.out_end - min(0.32, step.duration * 0.2)) * fps): n
        for n, step in enumerate(tl.beats(), 1)
    }
    tour_frames = {stop["frame"]: n for n, stop in enumerate(plan["timeline"].get("tour", []), 1)}

    def save_still(frame: Image.Image):
        shot = frame.convert("RGB")
        shot.thumbnail((1280, 720), Image.Resampling.LANCZOS)
        if i in guide_frames:
            shot.save(chunk_dir / f"step-{guide_frames[i]}.jpg", "JPEG", quality=88)
        if i in tour_frames:
            shot.save(chunk_dir / f"tour-{tour_frames[i]}.jpg", "JPEG", quality=88)

    try:
        for i in range(a, b):
            t = i / fps
            seg = tl.at(t)
            if seg.kind == "beat":
                fr = reader.get(footage_index(seg, t))
                still = save_still if i in guide_frames or i in tour_frames else None
                img = comp.beat_frame(i, Image.frombytes("RGB", fsize, fr), seg, still=still)
            else:
                img = comp.card_frame(i, seg, _edge_frame(work, spec, tl, comp, seg, fps, fsize, edge_cache))
            enc.stdin.write(img.tobytes())
        enc.stdin.close()
    finally:
        if reader:
            reader.close()
    err = enc.stderr.read().decode(errors="ignore")
    if enc.wait() != 0:
        raise RenderError(f"Encoding chunk {k} failed: {err[-300:]}")
    tmp.replace(out)
    return out


class _SeekReader:
    def __init__(self, path: Path, fps: int, size: tuple[int, int], start: int):
        self.start = start
        self.fps = fps
        self.reader = FrameReader.__new__(FrameReader)
        self.reader.w, self.reader.h = size
        self.reader.fps = fps
        self.reader.frame_bytes = size[0] * size[1] * 3
        self.reader.proc = subprocess.Popen(
            [ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{start / fps:.4f}", "-i", str(path),
             "-vf", f"fps={fps},scale={size[0]}:{size[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE,
        )
        self.reader.index = -1
        self.reader.current = None
        self.path, self.size = path, size

    def get(self, idx: int) -> bytes:
        try:
            return self.reader.get(max(0, idx - self.start))
        except MediaError:
            # The chunk starts past the footage's last frame (a beat held longer than its footage, its
            # line still being said): hold on the footage's last frame, as the reader does mid-chunk.
            self.reader.current = _last_frame(self.path, self.size)
            return self.reader.current

    def close(self) -> None:
        self.reader.close()


def _last_frame(path: Path, size: tuple[int, int]) -> bytes:
    """The footage's last frame, read from its final seconds (``-sseof``), whatever its length."""
    need = size[0] * size[1] * 3
    for tail in (1.0, 3.0):
        res = subprocess.run(
            [ffmpeg(), "-hide_banner", "-loglevel", "error", "-sseof", f"-{tail}", "-i", str(path),
             "-vf", f"scale={size[0]}:{size[1]}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            capture_output=True,
        )
        if res.returncode == 0 and len(res.stdout) >= need:
            n = len(res.stdout) // need
            return res.stdout[(n - 1) * need : n * need]
    return _single_frame(path, 0.0, size)


def _single_frame(path: Path, t: float, size: tuple[int, int]) -> bytes:
    need = size[0] * size[1] * 3
    # Seeking to the very last frame can return nothing; step back until a frame decodes.
    for back in (0.0, 0.05, 0.15, 0.4, 1.0):
        res = subprocess.run(
            [ffmpeg(), "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t - back):.4f}", "-i", str(path),
             "-vf", f"scale={size[0]}:{size[1]}", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            capture_output=True,
        )
        if res.returncode == 0 and len(res.stdout) >= need:
            return res.stdout[:need]
    raise MediaError("Could not read a frame from the footage.")


def _edge_frame(work, spec, tl, comp: Compositor, seg, fps, fsize, cache) -> Image.Image | None:
    """The beat frame next to a card, for the cross-fade."""
    beats = tl.beats()
    if not beats:
        return None
    if seg.kind == "title":
        nb = beats[0]
        i = int(math.ceil(nb.out_start * fps))
    else:
        nb = beats[-1]
        i = max(0, int(nb.out_end * fps) - 1)
    key = f"{seg.kind}:{i}"
    if key not in cache:
        ft = nb.footage_time(i / fps)
        raw = _single_frame(Path(spec["footage"]), ft, fsize)
        cache[key] = comp.beat_frame(min(i, len(comp.plan.camera) - 1), Image.frombytes("RGB", fsize, raw), nb)
    return cache[key]


# ------------------------------------------------------------------------------- 4. finalize
def build_audio(work: Path) -> Path:
    spec = load_spec(work)
    m, tl, L, mp, plan = _load_plan(work, spec)
    style = _style(spec)
    clips = []
    for seg in tl.beats():
        p = work / "voices" / f"{seg.beat_id}.f32"
        if p.exists():
            clips.append((seg.voice_start, np.fromfile(p, dtype=np.float32)))
    music = style.get("music") or "calm"
    mixed = audio_mod.mix(
        tl.duration,
        clips,
        [c[0] for c in mp.clicks],
        mp.keys,
        music_style=music,
        music_volume=float(style.get("music_volume", 0.16)),
        click_sounds=bool(style.get("click_sounds", True)),
        key_sounds=bool(style.get("key_sounds", True)),
    )
    out = work / "soundtrack.wav"
    write_wav(out, mixed, SR)
    return out


def finalize(work: Path) -> dict:
    spec = load_spec(work)
    m, tl, L, mp, plan = _load_plan(work, spec)
    out_dir = work / "out"
    out_dir.mkdir(exist_ok=True)
    chunks = [work / "chunks" / f"{k:04d}.mp4" for k in range(len(plan["chunks"]))]
    missing = [c.name for c in chunks if not c.exists()]
    if missing:
        raise RenderError(f"Missing chunks: {', '.join(missing)}")
    lst = work / "chunks.txt"
    lst.write_text("".join(f"file '{c.resolve().as_posix()}'\n" for c in chunks))
    silent = work / "video.mp4"
    _run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
          "-c", "copy", str(silent)], "concat")
    wav = build_audio(work)
    film = out_dir / "film.mp4"
    _run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(silent), "-i", str(wav),
          "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
          "-movflags", "+faststart", str(film)], "mux")

    # Poster: the payoff moment.
    beats = tl.beats()
    payoff = next((b for b in beats if b.payoff), beats[-1])
    poster = out_dir / "poster.jpg"
    _run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, payoff.out_end - 0.3):.3f}",
          "-i", str(film), "-frames:v", "1", "-q:v", "2", str(poster)], "poster")

    social = out_dir / "social.mp4"
    _social_clip(film, social, tl, spec)
    gif = out_dir / "preview.gif"
    _preview_gif(film, gif, tl)
    return {
        "film": str(film),
        "poster": str(poster),
        "captions": str(out_dir / "captions.vtt"),
        "chapters": str(out_dir / "chapters.vtt"),
        "social": str(social) if social.exists() else None,
        "gif": str(gif) if gif.exists() else None,
        "duration": round(tl.duration, 3),
        "timeline": plan["timeline"],
        "guide": [str(work / "chunks" / f"step-{n}.jpg") for n in range(1, len(beats) + 1)],
        "tour": [str(work / "chunks" / f"tour-{n}.jpg") for n, _ in enumerate(plan["timeline"].get("tour", []), 1)],
    }


def _run(cmd: list[str], what: str) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RenderError(f"ffmpeg {what} failed: {res.stderr[-400:]}")


def _social_clip(film: Path, out: Path, tl: timeline.Timeline, spec: dict) -> None:
    """A 4:5 clip of at most 30 s: the walkthrough up to the payoff, with the title on top."""
    beats = tl.beats()
    start = beats[0].out_start
    payoff = next((b for b in beats if b.payoff), beats[-1])
    end = min(payoff.out_end + 0.4, start + 30.0, tl.duration)
    if end - start < 3:
        end = min(tl.duration, start + 30.0)
    look = BrandLook.from_dict({**(spec.get("brand") or {}), "style": _style(spec)})
    bg = "0x{:02x}{:02x}{:02x}".format(*look.card_bg)
    fg = "0x{:02x}{:02x}{:02x}".format(*look.card_text)
    use_brand_fonts((spec.get("brand") or {}).get("font_files"))

    title = ((spec.get("edits") or {}).get("title") or spec["manifest"]["title"])[:60]
    title = title.replace("\\", "").replace(":", "\\:").replace("'", "\u2019").replace("%", "\\%")
    fontfile = font_path("serif").replace("\\", "/").replace(":", "\\:").replace("'", "")
    dur = end - start
    vf = (
        f"scale=1080:-2,pad=1080:1350:0:(oh-ih)/2+60:color={bg},"
        f"drawtext=fontfile='{fontfile}':text='{title}':fontcolor={fg}:fontsize=54:x=(w-text_w)/2:y=150,"
        f"fade=t=out:st={max(0.0, dur - 0.5):.2f}:d=0.5"
    )
    res = subprocess.run(
        [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(film),
         "-vf", vf, "-af", f"afade=t=out:st={max(0.0, dur - 0.6):.2f}:d=0.6", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        out.unlink(missing_ok=True)


def _preview_gif(film: Path, out: Path, tl: timeline.Timeline) -> None:
    """A short looping GIF for READMEs and docs that cannot play video."""
    beats = tl.beats()
    start = beats[0].out_start
    dur = min(8.0, tl.duration - start)
    vf = "fps=12,scale=720:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160[p];[b][p]paletteuse=dither=sierra2_4a"
    res = subprocess.run(
        [ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(film),
         "-vf", vf, "-loop", "0", str(out)],
        capture_output=True,
    )
    if res.returncode != 0:
        out.unlink(missing_ok=True)


# ------------------------------------------------------------------------------- whole render
def render_all(work: Path, tts_engine: str = "auto", parallelism: int = 4, cache_dir: Path | None = None) -> dict:
    """Every step in order, chunks in parallel subprocesses. Used by the inline backend and the CLI."""
    voice_lines(work, tts_engine, cache_dir)
    info = make_plan(work, parallelism)
    run_chunks_parallel(work, info["chunks"], parallelism)
    return finalize(work)


def chunk_command(work: Path, k: int) -> list[str]:
    return [sys.executable, "-m", "rendering.engine.render", "chunk", str(work), str(k)]


def run_chunks_parallel(work: Path, n: int, parallelism: int) -> None:
    import os

    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")])}
    pending = list(range(n))
    running: list[tuple[int, subprocess.Popen]] = []
    while pending or running:
        while pending and len(running) < max(1, parallelism):
            k = pending.pop(0)
            running.append((k, subprocess.Popen(chunk_command(work, k), env=env, stderr=subprocess.PIPE)))
        k, p = running.pop(0)
        _, err = p.communicate()
        if p.returncode != 0:
            for _, q in running:
                q.kill()
            raise RenderError(f"Chunk {k} failed: {err.decode(errors='ignore')[-600:]}")


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[0] == "chunk":
        render_chunk(Path(argv[1]), int(argv[2]))
        return 0
    if len(argv) >= 2 and argv[0] == "all":
        print(json.dumps(render_all(Path(argv[1])), indent=1))
        return 0
    print("usage: python -m rendering.engine.render chunk <work> <k> | all <work>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
