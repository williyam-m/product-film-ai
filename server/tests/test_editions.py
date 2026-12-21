"""Localized playback, editor permissions and illustrated documentation exports."""

import json
import re
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import pytest
from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import ApiToken
from films.models import Film, Version, ViewEvent

from .conftest import TIMELINE, fake, film_with_take

SPANISH = {
    "title": "Envía una factura",
    "lines": {"b1": "Elige <una> & revisa.", "b2": "Envía la factura."},
    "chapters": {"b1": "Facturas", "b2": "Facturas"},
}


@pytest.fixture
def cut(owner, renders):
    film = film_with_take(owner, timeline=deepcopy(TIMELINE))
    v = film.published_version
    v.timeline["segments"][1].update(caption="Pick one.", say="Internal narration", url_path="/hidden")
    v.guide_images = {"1": v.video.storage.save(f"films/{film.public_id}/steps/1.jpg", ContentFile(b"step image"))}
    v.save()
    return v


def save(c, v, revision=0, content=SPANISH, action="publish", code="es"):
    return c.post(f"/api/v1/versions/{v.pk}/languages/{code}", {
        "revision": revision, "action": action, "content": content,
    }, format="json")


def test_translation_revision_guards_and_staged_release(owner, cut):
    c, anon = owner.client(), APIClient()
    path = f"/api/v1/versions/{cut.id}/languages"
    share = f"/f/{cut.film.slug}"
    assert c.get(path).json()["images"] == 1
    initial = c.get(path + "/es").json()
    assert initial["revision"] == 0 and initial["draft"] is None
    assert initial["source"]["lines"]["b1"] == "Pick one."
    assert "Internal" not in str(initial) and "/hidden" not in str(initial)
    assert save(c, cut, content={"title": "Hola"}, action="save").json()["revision"] == 1
    assert save(c, cut).status_code == 409
    assert save(c, cut, 1, content={"title": "Hola"}).status_code == 400
    assert anon.get(share + "/captions.vtt?lang=es").status_code == 404
    assert b"Hola" not in anon.get(share + "?lang=es").content
    assert save(c, cut, 1).json()["published"]
    other = {**SPANISH, "title": "Nuevo título"}
    assert save(c, cut, 2, other, "save").json()["changed"]
    html = anon.get(share + "?lang=es").content.decode()
    assert SPANISH["title"] in html and "Nuevo" not in html
    assert "Elige &lt;una&gt; &amp; revisa." in html and "Pick one." not in html
    assert 'srclang="es" label="Español" default' in html
    assert b"line:8%" in anon.get(share + "/captions.vtt?lang=es&player=1").content
    assert b"line:8%" not in anon.get(share + "/captions.vtt?lang=es").content
    assert b'lang=es' in anon.get(f"/embed/{cut.film.slug}?lang=es").content
    assert save(c, cut, 3, action="revert").json()["draft"] == SPANISH
    assert save(c, cut, 4, action="unpublish").json()["published"] is False
    assert anon.get(share + "/transcript.txt?lang=es").status_code == 404
    assert b"Pick one." in anon.get(share + "?lang=es").content


@pytest.mark.parametrize("bad", [
    None, [], {"lines": {"wrong": "abc"}}, {"lines": {"b1": [1]}}, {"title": "x" * 201},
    {"lines": {"b1": fake("ghp_", "a" * 36)}}, {"unknown": True}, {"chapters": "one"},
])
def test_translation_validation(owner, cut, bad):
    assert save(owner.client(), cut, content=bad, action="save").status_code == 400
    assert not cut.languages.exists()


def test_editor_access_and_private_media(owner, editor, viewer, stranger, cut):
    path = f"/api/v1/versions/{cut.id}"
    for route in ("/languages", "/languages/es", "/guide.zip"):
        assert stranger.client().get(path + route).status_code == 404
        assert owner.client(ApiToken.CAPTURE).get(path + route).status_code == 403
        assert viewer.client().get(path + route).status_code == 200
    assert save(viewer.client(), cut).status_code == 403
    assert save(editor.client(), cut).status_code == 200
    film = cut.film
    share = f"/f/{film.slug}"
    anon = APIClient()
    picture = f"/steps/{cut.pk}/1.jpg"
    assert b"step image" == b"".join(anon.get(share + picture).streaming_content)
    assert anon.get(share + f"/steps/{cut.pk}/2.jpg").status_code == 404
    Film.objects.filter(pk=film.pk).update(visibility="private")
    member = APIClient()
    member.force_login(owner.user)
    for route in (picture, "/captions.srt?lang=es", "/captions.vtt?lang=es", "/transcript.txt?lang=es", "/guide?lang=es"):
        assert anon.get(share + route).status_code in (403, 404)
        resp = member.get(share + route)
        assert resp.status_code == 200 and "private" in resp["Cache-Control"]
        assert "Access-Control-Allow-Origin" not in resp
    Film.objects.filter(pk=film.pk).update(deleted_at=timezone.now())
    assert member.get(share + "/guide").status_code == 404
    assert member.get(path + "/guide.zip").status_code == 404


def test_guide_bundle_has_only_selected_cut_and_no_untrusted_markup(owner, cut):
    c = owner.client()
    assert save(c, cut).status_code == 200
    share = f"/f/{cut.film.slug}"
    guide = APIClient().get(share + "/guide?lang=es")
    assert b"Elige &lt;una&gt;" in guide.content
    assert f"/steps/{cut.pk}/1.jpg" in guide.content.decode()
    stats = c.get(f"/api/v1/films/{cut.film.public_id}/stats").json()
    assert stats["guides"] == 1 and stats["published"]["guides"] == 1 and stats["views"] == 0
    resp = c.get(f"/api/v1/versions/{cut.pk}/guide.zip?lang=es")
    with ZipFile(BytesIO(b"".join(resp.streaming_content))) as z:
        assert set(z.namelist()) == {"index.html", "guide.md", "steps/1.jpg", "captions.srt", "captions.vtt", "transcript.txt"}
        assert z.read("steps/1.jpg") == b"step image"
        assert b'src="steps/1.jpg"' in z.read("index.html") and b"http://" not in z.read("index.html")
        assert b"Elige \\<una\\>" in z.read("guide.md")
        assert b"00:00:03,000 --> 00:00:06,500" in z.read("captions.srt")
        assert b"Elige &lt;una&gt; &amp; revisa." in z.read("captions.vtt")
        assert b"Internal" not in z.read("transcript.txt")
    assert APIClient().get(share + "/captions.srt").content.startswith(b"1\n00:00:03,000")
    assert b"Internal" not in APIClient().get(share + "/captions.srt").content


def test_cut_switch_excludes_old_assets_and_suggests_only_exact_matches(owner, cut):
    c, anon = owner.client(), APIClient()
    assert save(c, cut).status_code == 200
    film = cut.film
    timeline = deepcopy(cut.timeline)
    timeline["segments"][2]["say"] = "New step."
    nxt = Version.objects.create(take=cut.take, number=2, timeline=timeline, status=Version.READY)
    suggestion = c.get(f"/api/v1/versions/{nxt.id}/languages/es").json()["suggestions"]
    assert suggestion["content"]["lines"] == {"b1": SPANISH["lines"]["b1"]}
    share = f"/f/{film.slug}"
    Film.objects.filter(pk=film.pk).update(published_version=nxt)
    assert anon.get(f"{share}/steps/{cut.pk}/1.jpg").status_code == 404
    assert anon.get(share + "/captions.srt?lang=es").status_code == 404
    assert b"New step." in anon.get(share + "/guide?lang=es").content
    assert b"Elige" not in anon.get(share + "/guide?lang=es").content
    Film.objects.filter(pk=film.pk).update(published_version=cut)
    assert b"Elige" in anon.get(share + "/guide?lang=es").content


def test_tour_uses_composed_images_and_counts_completion_once_per_tour(owner, cut):
    c, anon = owner.client(), APIClient()
    film = cut.film
    share = f"/f/{film.slug}"
    still = f"{share}/tour/{cut.pk}/1.jpg"
    assert save(c, cut).status_code == 200
    # Older recordings without action coordinates still have a working player.
    assert b"<video" in anon.get(share + "?tour=1").content
    regular = ViewEvent.objects.get(kind="view", version=cut)
    cut.guide_images.update({"2": cut.guide_images["1"], "tour-1": cut.guide_images["1"]})
    cut.timeline["tour"] = [{"step": 1, "frame": 90, "x": 25, "y": 60}]
    cut.save()
    html = anon.get(share + "?tour=1&lang=es").content.decode()
    assert "Internal narration" not in html and "/hidden" not in html
    slides = json.loads(re.search(r'<script id="slides" type="application/json">(.*?)</script>', html)[1])
    assert len(slides) == 2 and slides[0]["text"] == SPANISH["lines"]["b1"]
    assert slides[0]["x"] == 25 and slides[0]["y"] == 60 and slides[0]["image"] == still
    assert b"".join(anon.get(still).streaming_content) == b"step image"
    tour = ViewEvent.objects.get(kind="tour", version=cut)
    for key in (regular.page_key, tour.page_key, tour.page_key):
        assert anon.post(f"{share}/event?k=tour_end&page={key}").status_code == 204
    stats = c.get(f"/api/v1/films/{film.public_id}/stats").json()
    assert stats["tours"] == stats["toursFinished"] == stats["published"]["toursFinished"] == 1
    assert stats["views"] == 2 and stats["plays"] == 0
    resp = c.get(f"/api/v1/versions/{cut.pk}/guide.zip?lang=es")
    with ZipFile(BytesIO(b"".join(resp.streaming_content))) as bundle:
        offline = bundle.read("tour.html")
        assert b"steps/tour-1.jpg" in offline and b"sendBeacon" not in offline and b"http://" not in offline
        assert bundle.read("steps/tour-1.jpg") == b"step image"
    Film.objects.filter(pk=film.pk).update(visibility="private")
    assert anon.get(share + "?tour=1").status_code == 403
    assert anon.get(still).status_code in (403, 404)
    Film.objects.filter(pk=film.pk).update(deleted_at=timezone.now())
    assert anon.get(still).status_code == 404


def test_social_subtitles_follow_clip_boundaries_language_and_visibility(owner, stranger, cut):
    c, public = owner.client(), APIClient()
    api = f"/api/v1/versions/{cut.pk}/social.vtt"
    share = f"/f/{cut.film.slug}/social.srt"
    assert c.get(api).status_code == public.get(share).status_code == 404
    cut.social_clip = "social.mp4"
    cut.timeline["social"] = {"first": 120, "end": 196, "fps": 30, "beats": ["b1"]}
    cut.timeline["captions"] = [
        {"start": 2.5, "end": 4.0, "text": "Omitted"},
        {"start": 3.5, "end": 4.5, "text": "Begin <here>"},
        {"start": 5.0, "end": 7.0, "text": "Done"},
        {"start": 7.0, "end": 8.0, "text": "After"},
    ]
    cut.save()
    assert stranger.client().get(api).status_code == 404
    vtt = c.get(api).content
    assert b"1\n00:00:00.000 --> 00:00:00.500\nBegin &lt;here&gt;" in vtt
    assert b"2\n00:00:01.000 --> 00:00:02.533\nDone" in vtt
    assert b"Omitted" not in vtt and b"After" not in vtt
    assert save(c, cut, action="save").status_code == 200
    assert public.get(share + "?lang=es").status_code == 404
    assert save(c, cut, 1).status_code == 200
    srt = public.get(share + "?lang=es")
    assert srt.content.startswith(b"1\n00:00:00,000 --> 00:00:02,500\nElige &lt;una&gt;")
    assert b"factura" not in srt.content
    assert srt["Cache-Control"] == "private, no-store"
    assert c.get(api.replace(".vtt", ".srt") + "?lang=es").content == srt.content
    cut.film.visibility = Film.PRIVATE
    cut.film.save()
    assert public.get(share).status_code == 404
