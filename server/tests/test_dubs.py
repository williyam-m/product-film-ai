"""Local speech, revision boundaries, media permissions and release integrity."""

from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from django.core.files.base import ContentFile
from rest_framework.test import APIClient

from accounts.models import ApiToken
from films import dubs
from films.models import Film, LearningPath, Version
from rendering.engine import dubbing, motion, tts
from rendering.engine.media import SR
from rendering.engine.timeline import plan

from .conftest import TIMELINE, film_with_take, manifest

SCRIPT = {
    "title": "Enviar una factura", "chapters": {"b1": "Facturas", "b2": "Facturas"},
    "lines": {"b1": "Abre una factura.", "b2": "Envía el enlace."},
}
VOICE = "say:Mónica"


@pytest.fixture
def film(owner, renders, monkeypatch):
    item = film_with_take(owner, timeline=deepcopy(TIMELINE))
    item.published_version.video.save("film.mp4", ContentFile(b"original"))
    monkeypatch.setattr(dubs, "voices", lambda code: {VOICE: "Mónica"} if code == "es" else {})
    return item


def endpoint(film):
    return f"/api/v1/versions/{film.published_version_id}/languages/es"


def post(c, film, revision=0, action="dub", content=SCRIPT, **kw):
    return c.post(endpoint(film), {"revision": revision, "action": action, "content": content, "voice": VOICE, **kw}, format="json")


def ready(c, film, monkeypatch, revision=0):
    def render(**kwargs):
        kwargs["progress"](1)
        file = kwargs["work"] / "result.mp4"
        file.write_bytes(b"dubbed audio")
        return {}, file

    monkeypatch.setattr(dubs, "render_dub", render)
    result = post(c, film, revision).json()
    dub = result["dub"]["id"]
    track = film.published_version.languages.get()
    dubs.run(track.pk, dub)
    assert c.get(endpoint(film)).json()["dub"]["status"] == "ready"
    return dub


def test_draft_access_and_publication_validation(film, owner, editor, viewer, stranger, initech, monkeypatch):
    c = editor.client()
    api = endpoint(film)
    assert post(c, film, voice="say:Unknown").status_code == 400
    assert post(c, film, voice=[]).status_code == 400
    assert post(c, film, content={"title": "Incomplete"}).status_code == 400
    assert post(viewer.client(), film).status_code == 403
    assert post(stranger.client(), film).status_code == 404
    dub = ready(c, film, monkeypatch)
    url = f"{api}/{dub}.mp4"
    assert APIClient().get(url).status_code == 401
    assert stranger.client().get(url).status_code == 404
    assert owner.client(brand=initech).get(url).status_code == 404
    assert owner.client(ApiToken.CAPTURE).get(url).status_code == 403
    assert owner.client(ApiToken.CI).get(url).status_code == 403
    assert viewer.client().get(url, HTTP_RANGE="bytes=1-4").content == b"ubbe"
    assert c.get(url + "?released=1").status_code == 404
    path = dubs.filename(film, film.published_version_id, dub)
    assert c.get("/media/" + path).status_code == 404
    public = f"/f/{film.slug}/dub/es/{dub}.mp4"
    assert APIClient().get(public).status_code == 404
    assert post(c, film, 0, "publish", dubId=dub).status_code == 409
    assert post(c, film, 1, "publish", dubId="another").status_code == 400
    other = {**SCRIPT, "lines": {**SCRIPT["lines"], "b1": "Nuevo"}}
    assert post(c, film, 1, "publish", other, dubId=dub).status_code == 400
    assert post(c, film, 1, "publish").json()["published_dub"] == ""
    assert APIClient().get(public).status_code == 404
    assert post(c, film, 2, "publish", dubId=dub).json()["published_dub"] == dub
    assert c.get(url + "?released=1").status_code == 200
    assert APIClient().get(public, HTTP_RANGE="bytes=-5").content == b"audio"
    assert "attachment" in APIClient().get(public + "?download=1")["Content-Disposition"]
    assert public in APIClient().get(f"/embed/{film.slug}?lang=es").content.decode()
    assert public not in APIClient().get(f"/f/{film.slug}").content.decode()
    assert APIClient().get(public.replace("/es/", "/fr/")).status_code == 404
    Film.objects.filter(pk=film.pk).update(visibility=Film.PRIVATE)
    assert APIClient().get(public).status_code == 404
    session = APIClient()
    session.force_login(viewer.user)
    assert session.get(public).status_code == 200
    assert "Access-Control-Allow-Origin" not in session.get(public)
    assert APIClient().get(f"/embed/{film.slug}?lang=es").status_code == 403
    assert post(c, film, 3, "save", other).json()["dub"] is None
    assert post(c, film, 4, "publish", other).status_code == 400
    assert session.get(public).status_code == 200
    assert post(c, film, 4, "publish", other, removeDub=True).json()["published_dub"] == ""
    assert session.get(public).status_code == 404


def test_course_export_and_review_follow_released_voice(film, owner, monkeypatch, django_capture_on_commit_callbacks):
    c = owner.client()
    path = LearningPath.objects.create(brand=film.brand, draft={}, published={
        "title": "Course", "description": "", "films": [film.public_id],
    })
    api = f"/api/v1/paths/{path.public_id}"
    newer = Version.objects.create(take=film.latest_take, status="ready", number=2, timeline=TIMELINE)
    newer.languages.create(code="es", published=SCRIPT, draft=SCRIPT)
    impact = f"/api/v1/versions/{newer.pk}/impact"

    def release():
        return c.get(api + "/check?lang=es").json()["release"]

    assert post(c, film, action="publish").status_code == 200
    before = release()
    report = c.get(impact).json()
    dub = ready(c, film, monkeypatch, 1)
    assert release() == before and c.get(impact).json()["review"] == report["review"]
    assert post(c, film, 2, "publish", dubId=dub).status_code == 200
    changed = c.get(impact).json()
    assert changed["review"] != report["review"] and changed["lost_dubs"] == ["es"] and changed["lost_languages"] == []
    assert release() != before
    assert c.get(api + "/course.zip?lang=es&release=" + before).status_code == 409
    response = c.get(api + "/course.zip?lang=es&release=" + release())
    with ZipFile(BytesIO(b"".join(response.streaming_content))) as archive:
        assert archive.read("lessons/01/film.mp4") == b"dubbed audio"
    first = release()
    new_id = ready(c, film, monkeypatch, 3)
    assert first == release()
    name = dubs.filename(film, film.published_version_id, dub)
    assert film.published_version.video.storage.exists(name)
    with django_capture_on_commit_callbacks(execute=True):
        assert post(c, film, 4, "publish", dubId=new_id).status_code == 200
    assert first != release()  # same size, different job
    assert not film.published_version.video.storage.exists(name)
    film.published_version.video.storage.delete(dubs.filename(film, film.published_version_id, new_id))
    assert c.get(api + "/check?lang=es").json()["lessons"][0]["issues"] == ["video_missing"]
    assert post(c, film, 5, "publish", dubId=new_id).status_code == 400
    report = c.get(f"/api/v1/versions/{film.published_version_id}/impact").json()
    assert not report["video_available"] and report["missing_dubs"] == ["es"]
    page = APIClient().get(f"/f/{film.slug}?lang=es").content.decode()
    assert "translated voice is unavailable" in page and SCRIPT["title"] in page and "/film.mp4" in page


def test_duplicate_delivery_cancellation_and_worker_failure(film, owner, monkeypatch):
    c = owner.client()
    job = post(c, film).json()["dub"]
    track = film.published_version.languages.get()
    assert job["status"] == "queued"
    assert post(c, film, 1).status_code == 409
    assert post(c, film, 1, "save").status_code == 409
    attempts = []

    def late_result(**kwargs):
        attempts.append(1)
        dubs.run(track.pk, job["id"])
        kwargs["progress"](1)
        assert post(c, film, 1, "cancelDub").json()["dub"] is None
        file = kwargs["work"] / "late.mp4"
        file.write_bytes(b"late")
        return {}, file

    monkeypatch.setattr(dubs, "render_dub", late_result)
    dubs.run(track.pk, job["id"])
    dubs.run(track.pk, job["id"])
    assert attempts == [1] and c.get(endpoint(film)).json()["dub"] is None
    assert not film.published_version.video.storage.exists(dubs.filename(film, film.published_version_id, job["id"]))

    def failed(**kwargs):
        raise tts.TTSError("internal details")

    monkeypatch.setattr(dubs, "render_dub", failed)
    dubs.run(track.pk, post(c, film, 2).json()["dub"]["id"])
    state = c.get(endpoint(film)).json()
    assert state["dub"]["status"] == "failed" and "internal details" not in str(state)
    assert post(c, film, 3, "publish", dubId=state["dub"]["id"]).status_code == 400
    assert post(c, film, 3, "save").status_code == 200


def test_local_voice_matching_cannot_fall_back_to_wrong_language(monkeypatch):
    monkeypatch.setattr(dubbing, "_installed", lambda: (
        [("Mónica", "es-ES"), ("Paulina", "es-MX"), ("Daniel", "en-GB")], {"es", "es-419", "en-us", "fr-fr"}))
    assert set(dubbing.voices("es")) == {"say:Mónica", "espeak:es"}
    assert set(dubbing.voices("es-MX")) == {"say:Paulina", "espeak:es-419"}
    assert not dubbing.voices("fr-CA") and not dubbing.voices("ja")


def test_timing_report_exposes_all_overflows_without_truncating(tmp_path, monkeypatch):
    monkeypatch.setattr(dubbing, "voices", lambda code: {VOICE: "Mónica"})
    recorded = []

    def speech(self, text, voice):
        recorded.append(text)
        return tts.Line(np.ones(6 * SR, dtype=np.float32), "say")

    monkeypatch.setattr(tts.Narrator, "voice_line", speech)
    report, result = dubbing.render_dub(work=tmp_path, video="unused", timeline=TIMELINE, style={}, manifest={},
        lines={"b1": "[[rate 10]] Hola", "b2": "Listo"}, code="es", voice=VOICE, cache=tmp_path, progress=lambda _: None)
    assert not result and all(step["speed"] is None for step in report.values())
    assert list(report) == ["b1", "b2"] and "[" not in recorded[0]


def test_mixed_sound_events_match_the_master():
    m = manifest()
    step = m.beats[1].steps[0]
    step.point = (15, 30)
    step.keystrokes = [0.2, 0.6]
    tl = plan(m, {"b1": 1, "b2": 1})
    clicks, keys = motion.sound_events(m, tl)
    base = tl.beats()[1].out_start
    assert clicks == [(base + 0.4, 15, 30)]
    assert keys == [base + 0.2, base + 0.6]


@pytest.mark.e2e
def test_bounded_pitch_preserving_fit():
    sample = np.sin(np.arange(SR) * 2 * np.pi * 440 / SR).astype(np.float32)
    assert dubbing._fit(sample, 1.2)[0] is sample
    out, speed = dubbing._fit(sample, 1)
    assert 1 < speed <= 1.25 and 0.75 * SR < len(out) < 0.89 * SR
    assert np.argmax(np.abs(np.fft.rfft(out))) * SR / len(out) == pytest.approx(440, abs=2)
    assert dubbing._fit(sample, 0.8) == (None, None)
    with pytest.raises(tts.TTSError):
        dubbing._fit(np.zeros(SR), 1.5)


@pytest.mark.e2e
def test_remux_keeps_every_frame_even_when_the_video_outlasts_the_plan(tmp_path, monkeypatch):
    import subprocess
    from pathlib import Path

    from rendering.engine.media import decode_audio, ffmpeg

    master = Path(__file__).parents[2] / "docs/film/acme-launch.mp4"
    monkeypatch.setattr(dubbing, "voices", lambda code: {VOICE: "Mónica"})
    tone = np.sin(np.arange(SR) * 2 * np.pi * 440 / SR).astype(np.float32)
    monkeypatch.setattr(tts.Narrator, "voice_line", lambda *args: tts.Line(tone, "say"))
    report, result = dubbing.render_dub(work=tmp_path, video=master, timeline=TIMELINE, style={"music": "none"},
        manifest=manifest().model_dump(), lines=SCRIPT["lines"], code="es", voice=VOICE, cache=tmp_path, progress=lambda _: None)

    def stream(path):
        return subprocess.check_output([ffmpeg(), "-v", "error", "-i", str(path), "-map", "0:v", "-c", "copy", "-f", "hash", "-"])

    assert report["b1"]["speed"] == 1 and stream(master) == stream(result)
    samples = decode_audio(result)
    assert np.abs(samples[:2 * SR]).max() < 0.001 and np.abs(samples[3 * SR:4 * SR]).max() > 0.5
    assert np.abs(samples[7 * SR:8 * SR]).max() > 0.5 and np.abs(samples[10 * SR:]).max() < 0.001
