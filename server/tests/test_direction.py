"""Exercise direction through the real request/edits boundary and the render engine."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from accounts.models import ApiToken, default_style
from films.models import RecordRequest, Version, ViewEvent
from pfa.direction import HOOKS
from rendering.engine import audio, motion, render, timeline
from rendering.engine.compositor import Compositor
from rendering.engine.graphics import fit
from rendering.engine.style import contrast, on_color

from .conftest import as_json, fake, film_with_take, manifest, upload
from .test_render import _probe, needs_ffmpeg


def test_request_drives_agent_and_first_cut(owner, renders):
    c = owner.client()
    options = as_json(c.get("/api/v1/record/direction"))
    assert len(options["hooks"]) == 16
    brief = {"audience": "accountants", "outcome": "send an invoice", "hook": "comparison",
             "profile": "launch", "format": "9:16", "seconds": 30}
    created = c.post("/api/v1/record/prompt", {"brief": brief, "ownLogin": True}, format="json")
    assert created.status_code == 201
    result = as_json(created)
    for phrase in ("accountants", "send an invoice", HOOKS["comparison"], "30 seconds", "payoff=true", "film_check"):
        assert phrase in result["prompt"]
    resp = upload(c, manifest(request_id=result["requestId"]))
    cut = Version.objects.get(pk=as_json(resp)["version"])
    assert cut.edits["style"] == {**options["profiles"]["launch"]["style"], "social_format": "9:16"}
    assert owner.brand.resolved_style["social_format"] == "4:5"
    assert "accountants" not in str(cut.edits)


@pytest.mark.parametrize("brief", [
    [], {"seconds": True}, {"seconds": 33}, {"format": []}, {"hook": "hype"}, {"profile": {}},
    {"audience": "a" * 121}, {"outcome": fake("ghp_", "X" * 36)}, {"style": {"voice": "none"}},
])
def test_bad_brief_never_mints_a_capture_token(owner, brief):
    r = owner.client().post("/api/v1/record/prompt", {"brief": brief}, format="json")
    assert r.status_code == 400 and as_json(r)["code"] == "invalid_brief"
    assert not RecordRequest.objects.exists() and not ApiToken.objects.filter(kind=ApiToken.CAPTURE).exists()


@pytest.mark.parametrize("edits", [
    {"style": {"show_labels": "false"}},
    {"product_name": "A" * 81}, {"product_name": "bad\nlabel"}, {"palette": "other"},
    {"beats": {"b2": {"framing": {"x": 0.9, "y": 0, "w": 0.2, "h": 0.1}}}},
    {"beats": {"b1": {"framing": {"x": 0, "y": False, "w": 0.1, "h": 0.1}}}},
    {"beats": {"b1": {"framing": []}}}, {"beats": {"b2": {"trim_end": 1.2}}},
    {"beats": {"b2": {"trim_end": True}}}, {"beats": {"b1": {"trim_end": -0.3}}},
    {"payoff": []}, {"payoff": "absent"}, {"headline": "a" * 91}, {"headline": fake("ghp_", "X" * 36)},
    {"style": {"social_format": "2:1"}}, {"style": {"spotlight": 1}}, {"style": {"opening": False}},
    {"style": {"pace": "hyper"}}, {"style": {"caption_mode": "words"}}, {"style": {"progress": "off"}},
])
def test_plan_and_render_validate_the_same_things(owner, renders, edits):
    film = film_with_take(owner)
    c = owner.client()
    for path in ("plan", "versions"):
        assert c.post(f"/api/v1/films/{film.public_id}/{path}", {"edits": edits}, format="json").status_code == 400
    assert len(renders) == 1


def test_storyboard_uses_existing_edits_without_writing(owner, viewer, stranger, renders):
    film = film_with_take(owner)
    base = film.latest_version
    base.edits = {"beats": {"b2": {"hidden": True}}, "style": {"social_format": "1:1"}}
    base.save()
    url = f"/api/v1/films/{film.public_id}/plan"
    body = {"edits": {"beats": {"b1": {"say": "Now we see change."}}, "style": {"pace": "brisk"}}, "baseVersion": base.id}
    for c, status in [(viewer.client(), 403), (stranger.client(), 404), (owner.client(ApiToken.CAPTURE), 403)]:
        assert c.post(url, body, format="json").status_code == status
    c = owner.client()
    report = as_json(c.post(url, body, format="json"))
    assert report["payoff"] == "b1"
    assert report["social"]["beats"] == ["b1"] and report["social"]["format"] == "1:1"
    assert report["beats"][0]["say"] == "Now we see change." and "filler" in report["beats"][0]["notes"][0]
    assert c.post(url, {"edits": {"beats": {"b1": {"hidden": True}}}}, format="json").status_code == 400
    body["baseVersion"] += 1
    assert as_json(c.post(url, body, format="json"))["code"] == "version_changed"
    assert len(renders) == Version.objects.count() == 1
    assert film.latest_version.edits == base.edits


def test_overlay_copy_is_checked_and_out_of_order_beats_are_rejected(owner, renders):
    m = manifest()
    key = fake("AKIA", "ABCDEFGHIJKLMNOP")
    m.beats[1].callout = key
    resp = upload(owner.client(), m)
    assert as_json(resp)["code"] == "secret_found" and key.encode() not in resp.content
    m.beats[1].callout = None
    m.beats[1].footage_start = 1
    assert as_json(upload(owner.client(), m))["code"] == "invalid_footage_range"
    assert not renders


def test_stats_compare_only_played_versions_and_keep_the_live_counts_separate(owner, renders):
    film = film_with_take(owner)
    live = film.published_version
    previous = Version.objects.create(take=live.take, number=2, status="ready")
    Version.objects.create(take=live.take, number=3, awaiting_publish=True)
    for version, kind in [(previous, "play"), (previous, "action"), (live, "play"), (live, "play"), (live, "complete")]:
        ViewEvent.objects.create(film=film, version=version, kind=kind)
    report = as_json(owner.client().get(f"/api/v1/films/{film.public_id}/stats"))
    assert report["published"]["plays"] == 2
    assert report["comparison"] == [
        {"version_id": previous.pk, "number": 2, "plays": 1, "finishes": 0, "clicks": 1},
        {"version_id": live.pk, "number": 1, "plays": 2, "finishes": 1, "clicks": 0},
    ]


def test_pacing_retimes_audio_captions_and_selected_result_without_losing_actions():
    m = manifest()
    m.beats[0].caption = "Original"
    style = {"pace": "brisk", "opening": "result", "caption_mode": "phrase"}
    tl = timeline.plan(m, {"b1": 3, "b2": 0.5}, {"payoff": "b1", "beats": {"b1": {"caption": ""}}}, style)
    first, second = tl.beats()
    assert tl.payoff() == first and first.highlight and not second.highlight
    assert first.voice_start == pytest.approx(2.55) and first.duration == pytest.approx(3.4)
    assert second.duration == pytest.approx(1.5) and second.voice_start == pytest.approx(second.out_start + 0.15)
    assert tl.captions[0].start == first.voice_start and first.caption == first.say
    assert all(len(cue.text) <= 30 and cue.start < cue.end for cue in tl.captions)
    assert tl.social(m.fps, style)["beats"] == ["b1"]
    assert timeline.plan(m, {}, {"payoff": "b1", "beats": {"b1": {"hidden": True}}}).payoff().beat_id == "b2"


def test_social_window_preserves_whole_lines_and_warns_on_a_single_oversize_result():
    m = manifest()
    tl = timeline.plan(m, {"b1": 23, "b2": 12})
    clip = tl.social(30, {})
    assert clip["beats"] == ["b2"] and not clip["partial"] and clip["seconds"] < 14
    clip = timeline.plan(m, {"b2": 43}).social(30, {"social_format": "9:16"})
    assert clip["partial"] and clip["seconds"] == 30 and clip["end"] - clip["first"] == 900


def test_typography_handles_identifiers_and_vtt_preserves_literal_markup():
    face, lines, leading = fit("W" * 120, "serif", 92, 800, 330, 4)
    assert all(face.getlength(line) <= 800 for line in lines)
    assert leading * len(lines) <= 330
    tl = timeline.plan(manifest(), {}, {"beats": {"b1": {"caption": "One <tag> & you", "chapter": "One\n\nTwo"}}})
    assert "One &lt;tag&gt; &amp; you" in timeline.captions_vtt(tl)
    assert "One Two" in timeline.chapters_vtt(tl)
    assert timeline._ts(59.9999) == "00:01:00.000"
    for k in range(256):
        assert contrast((k, k, k), on_color((k, k, k))) >= 4.5


def test_phrase_cues_keep_clauses_together_and_do_not_flash():
    assert timeline.phrase_caption("Choose a customer, then send the invoice.") == [
        "Choose a customer,", "then send the invoice."
    ]
    assert timeline.phrase_caption("Send it, and Northwind gets a payment link right away.")[1] == "a payment link right away."
    tl = timeline.plan(manifest(), {"b1": 2}, {"beats": {"b1": {"caption": "Go. " + "w" * 30}}}, {"caption_mode": "phrase"})
    assert tl.captions[0].end - tl.captions[0].start >= 0.5
    assert tl.captions[1].end == pytest.approx(tl.beats()[0].voice_start + 2)


def test_dense_captures_are_scaled_proportionally_before_compositing(monkeypatch):
    monkeypatch.setattr("rendering.engine.media.probe_video_size", lambda _: (7680, 4320))
    assert render._probe_footage(Path("8k.mp4")) == (4096, 2304)


def test_cursor_hits_close_clicks_and_audio_accents_obey_mute():
    m = manifest()
    step = m.beats[1].steps[0]
    step.point = (40, 50)
    m.beats[1].steps.append(step.model_copy(update={"t_act": 0.8, "point": (420, 70)}))
    tl = timeline.plan(m, {"b1": 1})
    layout = motion.make_layout((1280, 720), (640, 400), "browser")
    plan = motion.build(m, tl, layout, 30, {})
    for t, x, y in plan.clicks:
        assert plan.cursor[math.ceil(t * 30)] == pytest.approx((x, y))
    for style, volume in (("none", 1), ("upbeat", 0)):
        assert not np.any(audio.mix(1, [], [], [], music_style=style, music_volume=volume, accents=(0.1,)))


@pytest.mark.e2e
@needs_ffmpeg
def test_held_source_and_reveal_never_sample_the_cut_next_step(tmp_path):
    # 29/30 rounds up to .9667. The next frame is deliberately a different colour.
    path = tmp_path / "source.mp4"
    frames = bytes([224, 0, 0]) * (64 * 64 * 30) + bytes([0, 224, 0]) * (64 * 64 * 30)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "64x64", "-r", "30",
                    "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], input=frames, check=True)
    m = manifest()
    m.beats[0].footage_end = m.beats[1].footage_start = 1
    m.beats[1].footage_end = 2
    beat = timeline.plan(m, {"b1": 8}).beats()[0]
    idx = beat.source_frame(beat.out_end - 0.1, 30)
    assert idx == 29
    r = render._SeekReader(path, 30, (64, 64), idx)
    try:
        assert r.get(idx)[0] > 180 and r.get(idx + 1)[1] > 180
    finally:
        r.close()
    assert render._single_frame(path, render._seek_time(idx, 30), (64, 64))[0] > 180


@pytest.mark.e2e
@needs_ffmpeg
@pytest.mark.parametrize(("shape", "height"), [("9:16", 1920), ("1:1", 1080)])
def test_real_social_render_in_an_oddly_named_folder(shape, height, tmp_path):
    from .test_render import _footage

    work = tmp_path / "A team's cut"
    path = tmp_path / "source.mp4"
    _footage(path)
    m = manifest(fps=12)
    m.beats[1].focus = m.beats[1].steps[0].box
    render.write_spec(work, {
        "footage": str(path), "manifest": m.model_dump(), "edits": {"headline": "What's new? 50% [A:B] \\ WOW"},
        "style": {"opening": "result", "pace": "brisk", "quality": "720p", "progress": True, "caption_mode": "phrase",
                  "social_format": shape, "spotlight": True, "music": "none", "end_card": False},
    })
    out = render.render_all(work, "silent", 2)
    clip = out["timeline"]["social"]
    media = _probe(out["social"])
    assert media["size"] == (1080, height) and media["audio"]
    assert media["duration"] == pytest.approx(clip["seconds"], abs=0.1)
    assert Path(out["film"]).stat().st_size > 0 and len(out["guide"]) == 2
    with Image.open(out["poster"]) as poster:
        assert poster.size == (1280, 720)


def test_directed_shot_holds_trimmed_frame_through_speech_and_resets():
    from pfa.manifest import max_trim

    m = manifest()
    raw = m.beats[1].model_dump()
    assert max_trim(raw, 30) == 0.866
    raw["steps"][0]["action"] = "press"
    assert max_trim(raw, 30) == 1.066
    box = {"x": 0.45, "y": 0.3, "w": 0.35, "h": 0.2}
    edit = {"framing": box, "trim_end": 0.85}
    layout = motion.make_layout((1280, 720), (640, 400), "none")
    style = {"zoom": "off"}
    for framing in (box, None):
        edit["framing"] = framing
        tl = timeline.plan(m, {"b2": 4}, {"beats": {"b2": edit}}, style)
        result = tl.payoff()
        assert result.duration >= 4 and result.footage_end == pytest.approx(2.15)
        assert result.source_frame(result.out_end, 30) < 65
        camera = motion.build(m, tl, layout, 30, style).camera
        first, last = math.ceil(result.out_start * 30), math.ceil(result.out_end * 30) - 1
        if framing:
            assert 1.8 < camera[first][0] < camera[last][0] <= 2.65
        else:
            assert camera[first][0] == camera[last][0] == 1


def test_trailing_wait_does_not_delay_the_result():
    from pfa.manifest import Box, StepEvent

    m = manifest()
    m.beats[1].focus = Box(x=130, y=125, w=280, h=55)
    m.beats[1].steps = [StepEvent(index=0, action="wait", t_start=0, t_end=1.5)]
    tl = timeline.plan(m, {"b2": 3.0})
    layout = motion.make_layout((1280, 720), (640, 400), "none")
    camera = motion.build(m, tl, layout, 30, {}).camera
    assert camera[round((tl.payoff().out_start + 0.5) * 30)][0] > 1.6
    assert camera[round((tl.payoff().out_end - 0.1) * 30)][0] > 1.8


def test_product_labels_are_opt_in_and_do_not_change_sounds_or_chapters():
    m = manifest()
    m.beats[1].steps[0].key_display = "Enter"
    m.beats[1].callout = "Sent"
    style = default_style()
    assert not style["show_labels"] and not style["burn_captions"]
    tl = timeline.plan(m, {})
    layout = motion.make_layout((640, 360), (640, 400), "browser")
    clean = motion.build(m, tl, layout, m.fps, style)
    assert not clean.callouts and not clean.keycaps
    assert tl.captions and tl.beats()[0].chapter == "Invoices"
    assert motion.sound_events(m, tl)[1]
    labeled = motion.build(m, tl, layout, m.fps, {"show_labels": True})
    assert labeled.callouts[0][2] == "Sent" and labeled.keycaps[0][2] == "Enter"


def test_captions_never_cover_the_product_or_change_its_size_between_cues():
    m = manifest()
    tl = timeline.plan(m, {"b1": 2.2, "b2": 2.2})
    seg = tl.beats()[0]
    size = (640, 360)
    layout = motion.make_layout(size, (640, 400), "browser")
    style = {"cursor": False, "zoom": "off", "caption_mode": "phrase"}
    plan = motion.build(m, tl, layout, m.fps, style)
    assets = render._assets({"style": style}, m, layout, size, (640, 400))
    frame = Image.new("RGB", size, "magenta")
    during = round((tl.captions[0].start + 0.5) * m.fps)
    before = round((seg.out_start + 0.1) * m.fps)

    def pixels(comp, i):
        return np.asarray(comp._overlays(frame.copy(), i, plan.camera[i], seg, None))

    # A chapter is active but no label is painted over the product.
    clean = Compositor(assets, tl, plan, m.fps, False)
    assert np.array_equal(pixels(clean, during), np.asarray(frame))
    assets.look.style["show_labels"] = True
    assert not np.array_equal(pixels(clean, during), np.asarray(frame))
    assets.look.style["show_labels"] = False
    burned = Compositor(assets, tl, plan, m.fps, True)
    start = size[1] - burned.caption_band
    gap, cue = pixels(burned, before), pixels(burned, during)
    assert np.all(cue[:start, size[0] // 2] == [255, 0, 255])
    assert np.array_equal(cue[:start], gap[:start])
    assert not np.array_equal(cue[start:], gap[start:])
