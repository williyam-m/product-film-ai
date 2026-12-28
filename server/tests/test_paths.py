"""Publication boundaries, current cuts and analytics for learning paths."""

import json
from copy import deepcopy

import pytest
from bs4 import BeautifulSoup
from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import ApiToken
from films.models import Film, LanguageTrack, LearningPath, Version
from pfa.check import chromium_available

from .conftest import TIMELINE, fake, film_with_take

API = "/api/v1/paths"


def post(client, url, **data):
    return client.post(url, data, format="json")


def playlist(response):
    return json.loads(BeautifulSoup(response.content, "html.parser").select_one("#playlist").string)


@pytest.fixture
def films(owner, renders):
    return [film_with_take(owner, title=title, timeline=deepcopy(TIMELINE)) for title in ("First", "Second")]


@pytest.fixture
def live(films, owner):
    client = owner.client()
    body = {"title": "Onboarding", "films": [f.public_id for f in films]}
    created = post(client, API, **body)
    assert created.status_code == 201 and not created.json()["url"]
    key = created.json()["id"]
    assert APIClient().get(f"/learn/{key}").status_code == 404
    res = post(client, f"{API}/{key}", **body, revision=1, action="publish")
    assert res.status_code == 200 and res.json()["changed"] is False
    assert res.json()["url"] == f"http://testserver/learn/{key}"
    return key


def test_revisions_and_separate_publication(owner, editor, live, films):
    c, visitor = editor.client(), APIClient()
    page, api = f"/learn/{live}", f"{API}/{live}"
    data = {"title": 'New "title" <script>test()</script>', "description": "</script><img src=x>", "films": [films[1].public_id]}
    res = post(c, api, revision=2, **data).json()
    assert res["changed"] and res["revision"] == 3 and res["published"]["title"] == "Onboarding"
    assert post(c, api, revision=2, action="publish", **data).json()["code"] == "path_changed"
    assert c.delete(api, {"revision": 1}, format="json").status_code == 409
    assert len(playlist(visitor.get(page))) == 2
    assert "New " not in visitor.get(page).content.decode()
    assert post(c, api, revision=3, action="revert").json()["changed"] is False
    updated = post(c, api, revision=4, action="publish", **data).json()
    assert updated["url"] == f"http://testserver{page}" and "&quot;title&quot;" in updated["embed_html"]
    response = visitor.get(page)
    assert b"<script>test()" not in response.content and b"<img src=x>" not in response.content
    assert response["X-Frame-Options"] == "DENY" and response["X-Robots-Tag"] == "noindex"
    assert response["Cache-Control"] == "private, no-store" and response["Referrer-Policy"] == "same-origin"
    assert [f["title"] for f in playlist(response)] == ["Second"]
    embed = visitor.get(page + "/embed")
    assert embed["Content-Security-Policy"] == "frame-ancestors *" and "X-Frame-Options" not in embed
    assert post(c, api, revision=5, action="withdraw").json()["url"] is None
    assert visitor.get(page).status_code == visitor.get(page + "/embed").status_code == 404
    assert c.delete(api, {"revision": 6}, format="json").status_code == 204
    assert c.get(api).status_code == 404 and Film.objects.count() == 2


def test_permissions_and_brand_isolation(owner, viewer, stranger, live, films, initech):
    api = f"{API}/{live}"
    assert APIClient().get(API).status_code in (401, 403)
    assert viewer.client().get(api).status_code == 200
    assert post(viewer.client(), api, action="withdraw", revision=2).status_code == 403
    assert post(viewer.client(), API).status_code == 403
    assert viewer.client().delete(api, {"revision": 2}, format="json").status_code == 403
    assert stranger.client().get(api).status_code == 404
    assert owner.client(brand=initech).get(api).status_code == 404
    assert owner.client(ApiToken.CAPTURE).get(api).status_code == 403
    assert owner.client(ApiToken.CAPTURE).get(API).status_code == 403
    assert post(owner.client(), API, brand=initech.id, title="Other", films=[films[0].public_id]).status_code == 400
    assert owner.client().get(API, {"brand": initech.id}).json()["items"] == []


@pytest.mark.parametrize("change", [
    {"title": []}, {"title": " "}, {"title": "a" * 121}, {"description": False}, {"description": "a" * 601},
    {"description": fake("ghp_", "x" * 36)}, {"films": []}, {"films": [None]}, {"films": [{}]}, {"films": "a"},
    {"films": ["unknown"]}, {"films": ["a", "a"]}, {"films": [str(i) for i in range(25)]}, {"action": "publish"},
])
def test_invalid_draft_input(owner, change):
    assert post(owner.client(), API, **({"title": "A", "films": ["a"]} | change)).status_code == 400
    assert not LearningPath.objects.exists()


def test_visibility_is_rechecked_for_members_and_visitors(owner, films, live):
    page = f"/learn/{live}"
    member = APIClient()
    member.force_login(owner.user)
    client = owner.client()
    Film.objects.filter(pk=films[0].id).update(visibility=Film.PRIVATE)
    res = member.get(page)
    assert films[0].slug.encode() not in res.content and len(playlist(res)) == 1
    assert [f["id"] for f in client.get("/api/v1/films?shareable=1").json()] == [films[1].public_id]
    assert client.get(API).json()["items"][0]["hidden"] == 1
    assert post(client, API, title="Private", films=[films[0].public_id]).json()["code"] == "film_unavailable"
    Film.objects.filter(pk=films[1].id).update(deleted_at=timezone.now())
    assert APIClient().get(page).status_code == member.get(page + "/embed").status_code == 404
    assert post(client, f"{API}/{live}", action="withdraw", revision=2).status_code == 200


def test_only_public_text_and_current_cuts_are_searchable(owner, films, live, django_assert_max_num_queries):
    page = f"/learn/{live}"
    cut = films[1].published_version
    cut.timeline["segments"][1].update(say="hidden narration", caption="Public </script>", url_path="/hidden")
    cut.save()
    LanguageTrack.objects.create(version=cut, code="es", draft={"title": "Draft"},
                                 published={"title": "Nueva", "lines": {"b1": "Uno", "b2": "Dos"}, "chapters": {}})
    LanguageTrack.objects.create(version=cut, code="de", draft={"title": "Draft"})
    visitor = APIClient()
    result = visitor.get(page)
    assert b"hidden narration" not in result.content and b"/hidden" not in result.content and b"Public </script>" not in result.content
    assert playlist(result)[1]["lines"][0]["text"] == "Public </script>"
    with django_assert_max_num_queries(4):
        translated = visitor.get(page + "?lang=es")
    assert [f["title"] for f in playlist(translated)] == ["First", "Nueva"]
    assert b"Draft" not in translated.content and b"Deutsch" not in translated.content
    latest = Version.objects.create(take=cut.take, number=2, status=Version.READY, timeline=deepcopy(TIMELINE))
    Film.objects.filter(pk=films[1].id).update(published_version=latest)
    current = playlist(visitor.get(page + "?lang=es"))[1]
    assert current["cut"] == latest.id and current["lang"] == "" and current["title"] == "Second"


def test_path_stats_require_a_current_member_film(owner, films, live):
    f = films[0]
    api, visitor, c = f"{API}/{live}", APIClient(), owner.client()
    url = f"/embed/{f.slug}?pfa_path={live}&cut="
    assert visitor.get(url + "0").status_code == 404
    url += str(f.published_version_id)
    assert visitor.get(url).status_code == 200
    key = f.view_events.get().page_key
    for _ in range(2):
        visitor.post(f"/f/{f.slug}/event?page={key}&k=complete")
    visitor.get(f"/embed/{f.slug}")
    assert c.get(api).json()["stats"] == {"view": 1, "play": 1, "complete": 1}
    assert post(c, api, revision=2, action="publish", title="Revised", films=[films[1].public_id]).status_code == 200
    assert visitor.get(url).status_code == 404
    assert c.delete(api, {"revision": 3}, format="json").status_code == 204
    assert f.view_events.count() == 4


def test_library_pagination_secret_scan_and_filtering(owner, films):
    c = owner.client()
    f = films[0]
    assert c.patch(f"/api/v1/films/{f.public_id}", {"title": fake("ghp_", "x" * 36)}, format="json").status_code == 400
    for i in range(13):
        assert post(c, API, title=f"Course {i}", films=[f.public_id]).status_code == 201
    assert len(c.get(API + "?page=2").json()["items"]) == 1
    assert c.get(API, {"search": "course 12"}).json()["total"] == 1
    assert c.get(API, {"search": "not found"}).json()["total"] == 0


def test_release_checks_follow_current_cuts_without_exposing_hidden_titles(owner, stranger, live, films):
    c, api = owner.client(), f"{API}/{live}"
    check = api + "/check"
    assert owner.client(ApiToken.CAPTURE).get(check).status_code == 403
    assert stranger.client().get(check).status_code == 404
    assert c.get(check + "?lang=bad").status_code == 400
    assert c.get(check).json()["lessons"][0]["issues"] == ["video_missing"]
    for film in films:
        film.published_version.video.save("video.mp4", ContentFile(b"video"))
    assert c.get(check).json()["ready"]
    track = LanguageTrack.objects.create(version=films[0].published_version, code="es", draft={"title": "Draft"})
    Film.objects.filter(pk=films[1].pk).update(stale=True)
    issues = c.get(check + "?lang=es").json()["lessons"]
    assert [f["issues"] for f in issues] == [["translation_missing"], ["stale", "translation_missing"]]
    track.published = track.draft
    track.save()
    assert post(c, api, title="One", films=[films[0].public_id], revision=2).status_code == 200
    assert c.get(check + "?lang=es&draft=1").json()["ready"]
    assert not c.get(check + "?lang=es").json()["ready"]
    Film.objects.filter(pk=films[1].pk).update(visibility=Film.PRIVATE)
    assert c.get(check).json()["lessons"][1] == {"id": films[1].public_id, "issues": ["unavailable"]}
    films[0].published_version.video.delete(save=False)
    assert not c.get(check + "?draft=1").json()["ready"]
    assert post(c, api, revision=3, action="withdraw").status_code == 200
    assert c.get(check).json()["code"] == "unpublished"


@pytest.mark.e2e
@pytest.mark.skipif(not chromium_available(), reason="needs Playwright Chromium")
def test_browser_progress_is_per_cut_and_storage_is_optional(live_server, films, live, owner):
    from playwright.sync_api import expect, sync_playwright

    first = films[0]
    replacement = Version.objects.create(take=first.latest_take, status=Version.READY, number=2, timeline=deepcopy(TIMELINE))
    publish = f"/api/v1/films/{first.public_id}/versions/{replacement.id}/publish"
    auth = {"Authorization": f"Bearer {owner.token()}"}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(base_url=live_server.url, viewport={"width": 360, "height": 800})
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(f"/learn/{live}")
        page.locator("#done").click()
        page.locator("#next").click()
        page.locator("#done").click()
        expect(page.locator("#count")).to_have_text("Path complete")
        assert ctx.request.post(publish, headers=auth).ok
        page.reload()
        expect(page.locator("#count")).to_have_text("1 of 2 complete")
        expect(page.locator("#title")).to_have_text("Second")
        page.locator("#find").fill("Northwind")
        expect(page.locator(".match")).to_have_count(2)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.add_init_script("Object.defineProperty(window, 'localStorage', {get() {throw Error('disabled')}})")
        page.goto(f"/learn/{live}/embed")
        page.locator("#done").click()
        expect(page.locator("#saved")).to_contain_text("until you leave")
        page.goto("/example/tour.html")
        page.locator("#spot").click()
        expect(page.locator("#counter")).to_contain_text("Step 2")
        page.get_by_text("Read guide").click()
        page.get_by_role("checkbox").first.check()
        expect(page.get_by_role("status")).to_have_text("1 of 4 done")
        assert not errors
        browser.close()


def test_guides_follow_only_the_live_playlist_without_events(owner, films, live, django_assert_max_num_queries):
    base = f"/learn/{live}"
    first, second = films
    v = first.published_version
    v.timeline["segments"][1].update(say="hidden speech", caption="Click </script> ![x](https://example.org)",
                                      url_path="/internal", steps=[{"intent": "private intent"}])
    v.guide_images = {"1": "not/a/public/path.jpg"}
    v.save()
    Film.objects.filter(pk=second.pk).update(stale=True)
    LanguageTrack.objects.create(version=v, code="es", draft={"title": "DRAFT LANGUAGE"}, published={
        "title": "Primero", "lines": {"b1": "Hola", "b2": "Siguiente"}, "chapters": {"b1": "Inicio"}})
    LanguageTrack.objects.create(version=v, code="de", draft={"title": "DRAFT LANGUAGE"})
    member = APIClient()
    member.force_login(owner.user)
    visitor = APIClient()
    with django_assert_max_num_queries(4):
        response = visitor.get(base + "/guide.json?lang=es")
    doc = response.json()
    assert doc["languages"] == {"es": "Español"}
    a, b = doc["lessons"]
    assert a["title"] == "Primero" and not a["fallback"] and a["language"] == "es"
    assert a["guide_url"] == f"http://testserver/f/{first.slug}/guide?lang=es"
    assert a["steps"][0] == {
        "id": "b1", "number": 1, "text": "Hola", "chapter": "Inicio", "time": "0:03", "start": 3, "end": 6.5,
        "url": f"http://testserver{base}?film={first.slug}&lang=es&t=3.0",
        "image_url": f"http://testserver/f/{first.slug}/steps/{v.pk}/1.jpg",
    }
    assert b["language"] == "original" and b["fallback"] and b["stale"] and "?" not in b["guide_url"]
    md = visitor.get(base + "/guide.md?lang=es")
    assert md["Content-Type"].startswith("text/markdown") and a["steps"][0]["url"].encode() in md.content
    assert b"translation unavailable" in md.content and b"out of date" in md.content
    assert visitor.get(base + "/guide.json").json()["content_id"] != doc["content_id"]
    post(owner.client(), f"{API}/{live}", revision=2, title="DRAFT TITLE", films=[second.public_id], task={"success": "DRAFT NOTE"})
    assert visitor.get(base + "/guide.json?lang=es").json() == doc
    assert b"![x](" not in visitor.get(base + "/guide.md").content
    for suffix in ("guide.md", "guide.json"):
        raw = member.get(base + "/" + suffix)
        assert raw["Cache-Control"] == "private, no-store" and raw["X-Robots-Tag"] == "noindex"
        assert raw["Referrer-Policy"] == "same-origin"
        for secret in ("hidden speech", "/internal", "private intent", "not/a/public", "DRAFT", first.public_id, "stats"):
            assert secret.encode() not in raw.content
    assert not first.view_events.exists() and not second.view_events.exists()


def test_guide_filters_language_updates_and_disappearing_lessons(owner, films, live):
    a, b = films
    c = APIClient()
    url = f"/learn/{live}/guide.json"
    full = c.get(url).json()
    outline = c.get(url, {"outline": 1}).json()
    assert outline["content_id"] == full["content_id"] and all("steps" not in f for f in outline["lessons"])
    filtered = c.get(url, {"film": b.slug, "q": "PAYMENT link"}).json()
    lesson, = filtered["lessons"]
    assert lesson["number"] == 2 and lesson["steps"] == full["lessons"][1]["steps"][1:]
    assert filtered["content_id"] == full["content_id"] and filtered["filtered"]
    assert c.get(url + "?q=SECOND").json()["lessons"] == full["lessons"][1:]
    Film.objects.filter(pk=b.pk).update(title="Share the payment link")
    result = c.get(url, {"q": "payment link", "film": b.slug}).json()
    assert [s["number"] for s in result["lessons"][0]["steps"]] == [2]
    assert c.get(url + "?q=absent").json()["lessons"] == []
    assert c.get(url + "?lang=x").status_code == c.get(url, {"q": "x" * 121}).status_code == 400
    assert c.get(url + "?film=unknown").status_code == 404
    assert c.post(url).status_code == 405
    es = {"title": "Uno", "lines": {"b1": "Primero", "b2": "Segundo"}, "chapters": {}}
    track = LanguageTrack.objects.create(version=a.published_version, code="es", draft=es, published=es)
    before = c.get(url + "?lang=es").json()["content_id"]
    track.published["lines"]["b1"] = "Nuevo"
    track.save()
    assert c.get(url + "?lang=es").json()["content_id"] != before
    c.force_login(owner.user)
    Film.objects.filter(pk=a.pk).update(visibility=Film.PRIVATE)
    assert c.get(url, {"film": a.slug}).status_code == 404
    assert c.get(url).json()["incomplete"]
    for suffix in ("json", "md"):
        response = c.get(f"/learn/{live}/guide.{suffix}?lang=es")
        assert a.slug.encode() not in response.content and b"Nuevo" not in response.content
    Film.objects.filter(pk=b.pk).update(deleted_at=timezone.now())
    assert c.get(url).status_code == 404


def test_task_notes_review_and_withdrawal(owner, films, live):
    c, visitor = owner.client(), APIClient()
    api, url = f"{API}/{live}", f"/learn/{live}/guide."
    data = {"title": "Send invoices", "films": [f.public_id for f in films]}
    for invalid in (None, [], {"actions": "bad field"}, {"success": 1}, {"inputs": "x" * 601}, {"inputs": fake("ghp_", "x" * 36)}):
        assert post(c, api, revision=2, task=invalid, **data).status_code == 400
    task = {"prerequisites": "Signed in", "inputs": "Customer", "decisions": "Save or send",
            "side_effects": "Sends email", "success": "Check the draft row"}
    draft = post(c, api, revision=2, task=task, **data).json()
    assert draft["task"] == task and visitor.get(url + "json").json()["task"] == {}
    assert post(c, api, revision=3, **data).json()["task"] == task
    cuts = [f["cut"] for f in draft["films"]]
    assert post(c, api, revision=4, action="publish", reviewed_cuts=cuts[::-1], **data).status_code == 409
    assert post(c, api, revision=4, action="publish", **data).status_code == 409
    published = post(c, api, revision=4, action="publish", reviewed_cuts=cuts, **data).json()
    assert not published["changed"] and not published["task_needs_review"]
    assert visitor.get(url + "json").json()["task"] == task
    assert b"Check the draft row" in visitor.get(url + "md").content
    assert post(c, api, revision=5, task={}, **data).json()["task"] == {}
    assert post(c, api, revision=6, action="revert").json()["task"] == task
    fresh = Version.objects.create(take=films[0].latest_take, status=Version.READY, number=2, timeline=deepcopy(TIMELINE))
    Film.objects.filter(pk=films[0].pk).update(published_version=fresh)
    assert c.get(api).json()["task_needs_review"]
    doc = visitor.get(url + "json").json()
    assert doc["task_needs_review"] and doc["task"] == {} and b"Check the draft row" not in visitor.get(url + "md").content
    cuts[0] = fresh.pk
    assert post(c, api, revision=7, action="publish", reviewed_cuts=cuts, **data).status_code == 200
    assert visitor.get(url + "json").json()["task"] == task
    Film.objects.filter(pk=films[0].pk).update(visibility=Film.PRIVATE)
    assert visitor.get(url + "json").json()["task"] == {}
    assert post(c, api, revision=8, action="withdraw").status_code == 200
    for suffix in ("md", "json"):
        gone = visitor.get(url + suffix)
        assert gone.status_code == 404 and gone["Cache-Control"] == "private, no-store"
