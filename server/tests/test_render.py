"""The render engine: timeline maths, the soundtrack, a real ffmpeg render, and the Temporal workflow."""

from __future__ import annotations

import re
import shutil
import subprocess
import uuid
from pathlib import Path

import numpy as np
import pytest
from temporalio import activity
from temporalio.client import WorkflowFailureError
from temporalio.exceptions import ApplicationError

from films.models import Film, Version
from pfa.lint import speech_seconds
from rendering.engine import audio, motion, render, timeline
from rendering.engine.media import SR

from .conftest import as_json, manifest, take_files

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


# ---------------------------------------------------------------------------- timeline (pure)
def test_a_beat_lasts_as_long_as_its_line_or_its_footage():
    m = manifest()
    tl = timeline.plan(m, {"b1": 1.0, "b2": 4.0})
    kinds = [s.kind for s in tl.segments]
    assert kinds == ["title", "beat", "beat", "end"]
    b1, b2 = tl.beats()
    assert b1.out_start == timeline.TITLE_SECONDS
    assert b1.duration == pytest.approx(1.85)  # 0.35 lead + 1.0 voice + 0.5 tail beats 1.5 s of footage
    assert b2.duration == pytest.approx(4.85)
    assert b1.voice_start == pytest.approx(b1.out_start + timeline.VOICE_LEAD)
    assert tl.duration == pytest.approx(timeline.TITLE_SECONDS + 1.85 + 4.85 + timeline.END_SECONDS)


def test_footage_holds_its_last_frame_when_the_line_runs_long():
    b1 = timeline.plan(manifest(), {"b1": 5.0, "b2": 1.0}).beats()[0]
    assert b1.footage_time(b1.out_start) == 0.0
    assert b1.footage_time(b1.out_end - 0.01) == pytest.approx(1.5 - 1e-3)


def test_edits_hide_beats_rewrite_lines_and_drop_cards():
    tl = timeline.plan(manifest(), {}, {"beats": {"b1": {"hidden": True}, "b2": {"say": "Send it."}}},
                       {"title_card": False, "end_card": False})
    assert [s.kind for s in tl.segments] == ["beat"]
    assert tl.segments[0].say == "Send it." and tl.segments[0].out_start == 0.0
    assert tl.segments[0].voice_duration == pytest.approx(speech_seconds("Send it."))  # no voice yet: estimated
    with pytest.raises(ValueError):
        timeline.plan(manifest(), {}, {"beats": {"b1": {"hidden": True}, "b2": {"hidden": True}}})


def test_tour_controls_follow_the_camera_and_exclude_hidden_steps():
    m = manifest()
    m.beats[1].steps[0].point = (340.0, 195.0)
    tl = timeline.plan(m, {})
    layout = motion.make_layout((1280, 720), (640, 400), "browser")
    plan = motion.build(m, tl, layout, m.fps, {"zoom": "off"})
    stop, = motion.tour_stops(m, tl, layout, plan)
    assert stop["step"] == 2
    assert 0.2 < stop["frame"] / m.fps - tl.beats()[1].out_start < 0.4
    px, py = layout.css_to_canvas(340, 195)
    assert stop["x"] == pytest.approx(100 * px / 1280, abs=0.001)
    assert stop["y"] == pytest.approx(100 * py / 720, abs=0.001)
    plan.camera[stop["frame"]] = (1.5, px - 100, py)
    zoomed, = motion.tour_stops(m, tl, layout, plan)
    assert zoomed["x"] == pytest.approx(50 + 15000 / 1280, abs=0.001)
    assert zoomed["y"] == 50
    hidden = timeline.plan(m, {}, {"beats": {"b2": {"hidden": True}}})
    assert motion.tour_stops(m, hidden, layout, plan) == []
    assert motion.tour_stops(m.model_copy(update={"kind": "terminal"}), tl, layout, plan) == []


def test_captions_split_long_lines_and_stay_inside_their_beat():
    long = "Pick a template, drop in your logo, and your first invoice is ready to send to Northwind in seconds."
    assert all(len(c) <= timeline.CAPTION_MAX_CHARS for c in timeline.chunk_caption(long))
    assert " ".join(timeline.chunk_caption(long)) == long
    # No stray last word on a cue of its own.
    assert timeline.chunk_caption("The slash commands your coding agent uses run from the shell too.") == [
        "The slash commands your coding agent uses", "run from the shell too."]
    tl = timeline.plan(manifest(beats=[{"id": "b1", "say": long, "footage_start": 0, "footage_end": 2}]), {"b1": 6.0})
    beat = tl.beats()[0]
    assert len(tl.captions) > 1
    assert all(beat.out_start <= c.start < c.end <= beat.out_end for c in tl.captions)
    vtt = timeline.captions_vtt(tl)
    assert vtt.startswith("WEBVTT\n\n1\n00:00:03.350 --> ")


def test_chapters_span_the_beats_that_share_them():
    m = manifest(beats=[
        {"id": "b1", "say": "One.", "chapter": "Invoices", "footage_start": 0, "footage_end": 2},
        {"id": "b2", "say": "Two.", "footage_start": 2, "footage_end": 4},
        {"id": "b3", "say": "Three.", "chapter": "Payments", "footage_start": 4, "footage_end": 6},
    ])
    tl = timeline.plan(m, {"b1": 1, "b2": 1, "b3": 1})
    (a0, a1, t0), (b0, b1, t1) = tl.chapters()
    assert (t0, t1) == ("Invoices", "Payments") and a1 == b0 == tl.beats()[2].out_start
    assert "Invoices" in timeline.chapters_vtt(tl)


@pytest.mark.parametrize("kind,recorded,want,cut", [
    ("web", "browser", "auto", "browser"),
    ("web", "browser", "none", "none"),
    ("web", "browser", "window", "window"),
    ("terminal", "terminal", "browser", "terminal"),  # a terminal has no address bar
    ("terminal", "terminal", "window", "terminal"),
    ("electron", "window", "browser", "window"),
])
def test_the_window_frame_fits_the_kind_of_app(kind, recorded, want, cut):
    assert render.effective_frame(manifest(kind=kind, frame=recorded), {"frame": want}) == cut


# ---------------------------------------------------------------------------- soundtrack (pure)
@pytest.mark.e2e
@needs_ffmpeg
@pytest.mark.skipif(not shutil.which("say"), reason="needs macOS speech synthesis")
def test_native_mac_narration_decodes_and_reuses_audio(tmp_path):
    from rendering.engine.tts import Narrator

    narrator = Narrator(tmp_path, "say")
    line = narrator.voice_line("Send your first invoice.", "en-US-AndrewNeural")
    assert line.seconds > 0.3 and np.max(np.abs(line.audio)) > 0.1
    assert np.array_equal(line.audio, narrator.voice_line("Send your first invoice.", "en-US-AndrewNeural").audio)


def test_the_music_bed_is_deterministic_and_quiet():
    a = audio.music_bed(3.0, "calm")
    assert a.shape == (3 * SR, 2) and np.array_equal(a, audio.music_bed(3.0, "calm"))
    assert 0.05 < float(np.max(np.abs(a))) <= 0.13
    assert not np.any(audio.music_bed(3.0, "none"))


def test_music_ducks_under_the_voice_and_the_mix_never_clips():
    voice = np.zeros(4 * SR, dtype=np.float32)
    voice[SR: 2 * SR] = 0.5 * np.sin(np.linspace(0, 440 * 2 * np.pi, SR))
    gain = audio.duck_envelope(voice)
    assert gain[int(0.5 * SR)] == pytest.approx(1.0, abs=0.01)
    assert gain[int(1.8 * SR)] < 0.35
    loud = [(1.0, np.ones(SR, dtype=np.float32))]
    out = audio.mix(4.0, loud, clicks=[0.5, 1.2], keys=[2.0, 2.1], music_volume=1.0)
    assert out.shape[1] == 2 and float(np.max(np.abs(out))) <= 0.98 + 1e-6


# ---------------------------------------------------------------------------- a real render (ffmpeg)
def _footage(path: Path, seconds: float = 3.0) -> bytes:
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=960x600:rate=30:d={seconds}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


def _probe(path: str) -> dict:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    size = re.search(r"Video: .*?(\d{3,4})x(\d{3,4})", err)
    return {"duration": int(h) * 3600 + int(m) * 60 + float(s), "size": (int(size[1]), int(size[2])) if size else None,
            "audio": "Audio:" in err}


@pytest.mark.e2e
@needs_ffmpeg
def test_an_uploaded_take_renders_into_a_film(owner, transactional_db, tmp_path):
    """Upload → render (sync backend, silent narrator) → a published film with every output, playing on its share page."""
    from rest_framework.test import APIClient

    owner.brand.style = {**owner.brand.resolved_style, "quality": "720p"}
    owner.brand.save()
    m = manifest()
    m.beats[1].steps[0].point = (340.0, 195.0)
    files = take_files(m, footage=_footage(tmp_path / "footage.mp4"))
    resp = owner.client().post("/api/v1/takes", files, format="multipart")
    assert resp.status_code == 201, resp.content
    v = Version.objects.get(pk=as_json(resp)["version"])
    assert v.status == Version.READY, v.error
    film = Film.objects.get(pk=v.take.film_id)
    assert film.published_version_id == v.id and v.stage == "Ready" and v.progress == 1.0

    assert set(v.guide_images) == {"1", "2", "tour-1"}
    assert v.timeline["tour"][0]["step"] == 2
    for path in v.guide_images.values():
        with v.video.storage.open(path) as image:
            assert image.read(2) == b"\xff\xd8"
    out = _probe(v.video.path)
    assert out["size"] == (1280, 720) and out["audio"]
    assert out["duration"] == pytest.approx(v.duration, abs=0.25)
    assert [s["kind"] for s in v.timeline["segments"]] == ["title", "beat", "beat", "end"]
    vtt = Path(v.captions.path).read_text()
    assert "Every invoice you send lives here." in vtt and "Northwind" in vtt
    assert "Invoices" in Path(v.chapters.path).read_text()
    assert Path(v.poster.path).read_bytes()[:2] == b"\xff\xd8"
    assert _probe(v.social_clip.path)["size"] == (1080, 1350)  # 4:5 for social feeds
    assert Path(v.preview_gif.path).read_bytes()[:6] == b"GIF89a"
    assert v.voice_seconds == pytest.approx(speech_seconds("Every invoice you send lives here.")
                                            + speech_seconds("Send it, and Northwind gets a payment link."), abs=0.05)

    page = APIClient().get(f"/f/{film.slug}")
    assert page.status_code == 200 and b"/film.mp4" in page.content
    assert APIClient().get(f"/f/{film.slug}/film.mp4", HTTP_RANGE="bytes=0-99").status_code == 206


@pytest.mark.e2e
@needs_ffmpeg
def test_a_chunk_that_starts_after_the_footage_ends_holds_the_last_frame(tmp_path):
    """A beat held on screen while its line is said can start a chunk past the footage's last frame."""
    path = tmp_path / "footage.mp4"
    _footage(path)
    size = render._probe_footage(path)
    reader = render._SeekReader(path, 30, size, start=10_000)  # far past the end
    try:
        frame = reader.get(10_005)
    finally:
        reader.close()
    assert len(frame) == size[0] * size[1] * 3


@pytest.mark.e2e
@needs_ffmpeg
def test_a_render_that_fails_says_why(owner, transactional_db):
    resp = owner.client().post("/api/v1/takes", take_files(manifest(), footage=b"not a video"), format="multipart")
    v = Version.objects.get(pk=as_json(resp)["version"])
    assert v.status == Version.FAILED and v.stage == "Failed" and v.error
    assert Film.objects.get(pk=v.take.film_id).published_version is None


# ---------------------------------------------------------------------------- the Temporal workflow
TEMPORAL_CLI = shutil.which("temporal")


@pytest.mark.e2e
@pytest.mark.skipif(not TEMPORAL_CLI, reason="needs the temporal CLI (brew install temporal)")
async def test_the_render_workflow_runs_each_step_and_renders_chunks_in_parallel():
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    from rendering.workflows import RenderFilmWorkflow

    calls: list[tuple] = []
    fail_chunk: set[int] = set()

    @activity.defn(name="prepare_render")
    async def prepare(version_id: int) -> str:
        calls.append(("prepare", version_id))
        return "/work/v7"

    @activity.defn(name="voice_lines")
    async def voice(version_id: int, work: str) -> dict:
        calls.append(("voice", work))
        return {"durations": {}}

    @activity.defn(name="plan_render")
    async def plan(version_id: int, work: str) -> dict:
        calls.append(("plan", work))
        return {"chunks": 3}

    @activity.defn(name="render_chunk")
    async def chunk(version_id: int, work: str, k: int, total: int) -> str:
        calls.append(("chunk", k, total))
        if k in fail_chunk:
            raise ApplicationError(f"chunk {k} broke", non_retryable=True)
        return f"{work}/chunks/{k:04d}.mp4"

    @activity.defn(name="finalize_render")
    async def finalize(version_id: int, work: str) -> dict:
        calls.append(("finalize", work))
        return {"film": f"{work}/out/film.mp4"}

    @activity.defn(name="publish_render")
    async def publish(version_id: int, result: dict) -> dict:
        calls.append(("publish", result["film"]))
        return {"version": version_id, "published": True}

    @activity.defn(name="fail_render")
    async def fail(version_id: int, error: str) -> None:
        calls.append(("fail", error))

    async with await WorkflowEnvironment.start_local(dev_server_existing_path=TEMPORAL_CLI) as env:
        queue = f"test-render-{uuid.uuid4().hex[:8]}"
        async with Worker(env.client, task_queue=queue, workflows=[RenderFilmWorkflow],
                          activities=[prepare, voice, plan, chunk, finalize, publish, fail]):
            out = await env.client.execute_workflow(RenderFilmWorkflow.run, 7, id=f"render-{queue}", task_queue=queue)
            assert out == {"version": 7, "published": True}
            assert calls[:3] == [("prepare", 7), ("voice", "/work/v7"), ("plan", "/work/v7")]
            assert sorted(c[1] for c in calls if c[0] == "chunk") == [0, 1, 2]
            assert calls[-2:] == [("finalize", "/work/v7"), ("publish", "/work/v7/out/film.mp4")]

            calls.clear()
            fail_chunk.add(1)
            with pytest.raises(WorkflowFailureError):
                await env.client.execute_workflow(RenderFilmWorkflow.run, 8, id=f"render-{queue}-2", task_queue=queue)
            assert calls[-1][0] == "fail" and calls[-1][1].startswith("chunks:") and "chunk 1 broke" in calls[-1][1]
            assert not any(c[0] in ("finalize", "publish") for c in calls)


def test_voice_failure_revoices_earlier_lines_without_retrying_dead_service(tmp_path, monkeypatch):
    from rendering.engine import tts

    m = manifest()
    render.write_spec(tmp_path, {"manifest": m.model_dump()})
    narrator = tts.Narrator(tmp_path / "tts-cache")
    key = narrator._key("edge", "en-US-AndrewNeural", m.beats[0].say)
    np.ones(SR, dtype=np.float32).tofile(narrator.cache_dir / f"{key}.f32")
    attempts = []

    async def unavailable(*args):
        attempts.append(1)
        raise tts.TTSError("offline")

    monkeypatch.setattr(tts, "_edge", unavailable)
    monkeypatch.setattr(tts, "_say", lambda *args: None)
    monkeypatch.setattr(tts, "decode_audio", lambda _: np.ones(SR * 2, dtype=np.float32))
    result = render.voice_lines(tmp_path)
    assert attempts == [1] and result["engines"] == {"b1": "say", "b2": "say"}
    assert result["durations"]["b1"] == result["durations"]["b2"] == 2.0
