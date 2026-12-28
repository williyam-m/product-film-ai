"""Release checks, course archives and SCORM progress for the same published path."""

import json
import shutil
import subprocess
from copy import deepcopy
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from django.core.files.base import ContentFile
from rest_framework.test import APIClient

from accounts.models import ApiToken
from films import courses
from films.models import Film, LanguageTrack, LearningPath, Version
from pfa.check import chromium_available

from .conftest import TIMELINE, film_with_take, poster_jpeg


@pytest.fixture
def course(owner, renders):
    films = [film_with_take(owner, title=name, timeline=deepcopy(TIMELINE)) for name in ("Start", "Finish")]
    for n, film in enumerate(films, 1):
        v = film.published_version
        v.video.save("video.mp4", ContentFile(f"published {n}".encode()))
        image = v.video.storage.save(f"course-tests/{film.pk}.jpg", ContentFile(poster_jpeg()))
        v.guide_images = {"1": image, "tour-1": image, "2": image}
        v.timeline["segments"][1].update(say="PRIVATE NARRATION", caption="Click <Enter>", url_path="/unreleased")
        v.timeline["tour"] = [{"step": 1, "x": 25, "y": 60}]
        v.save()
        LanguageTrack.objects.create(version=v, code="es", draft={"title": "DO NOT EXPORT"}, published={
            "title": f"Parte {n}", "lines": {"b1": "Hola & adiós", "b2": "Siguiente"}, "chapters": {}})
    path = LearningPath.objects.create(brand=owner.brand, draft={"title": "DRAFT TITLE", "description": "", "films": [films[0].public_id]},
                                       published={"title": "Invoice & pay </script>", "description": "<img src=x>",
                                                  "films": [f.public_id for f in films[::-1]]})
    return f"/api/v1/paths/{path.public_id}", path, films


def archive(client, api, lang=""):
    report = client.get(api + "/check", {"lang": lang}).json()
    response = client.get(api + "/course.zip", {"release": report["release"], "lang": lang})
    assert response.status_code == 200 and response["Content-Type"] == "application/zip"
    assert response["Cache-Control"] == "private, no-store"
    assert report["release"][:12] in response["Content-Disposition"]
    return ZipFile(BytesIO(b"".join(response.streaming_content)))


def test_one_manifest_includes_every_resource_and_only_released_content(editor, course):
    api, path, films = course
    with archive(editor.client(), api, "es") as bundle:
        assert bundle.testzip() is None
        root = ET.fromstring(bundle.read("imsmanifest.xml"))
        assert root.findtext(".//{*}schemaversion") == "1.2"
        assert root.findtext(".//{*}item/{*}title") == path.published["title"]
        resource = root.find(".//{*}resource")
        assert resource.get("{http://www.adlnet.org/xsd/adlcp_rootv1p2}scormtype") == "sco"
        assert resource.get("href") == "index.html"
        assert {node.get("href") for node in resource} == set(bundle.namelist()) - {"imsmanifest.xml"}
        assert bundle.read("lessons/01/film.mp4") == b"published 2"
        assert bundle.read("lessons/02/film.mp4") == b"published 1"
        assert b"Hola &amp;" in bundle.read("lessons/01/captions.vtt")
        assert bundle.read("lessons/02/steps/tour-1.jpg") == poster_jpeg()
        assert b"practice.html" in bundle.read("index.html")
        assert b"steps/tour-1.jpg" in bundle.read("lessons/01/practice.html")
        assert b"<img src=x>" not in bundle.read("index.html")
        release = json.loads(bundle.read("release.json"))
        assert [i["title"] for i in release["lessons"]] == ["Parte 2", "Parte 1"]
        all_files = b"".join(bundle.read(name) for name in bundle.namelist())
        for secret in ("PRIVATE NARRATION", "DRAFT TITLE", "DO NOT EXPORT", "/unreleased", "http://testserver",
                       path.public_id, films[0].slug, "sendBeacon", "git@github"):
            assert secret.encode() not in all_files


def test_export_requires_an_editor_and_matching_workspace(owner, viewer, stranger, initech, course):
    api, _, _ = course
    url = api + "/course.zip"
    params = {"release": owner.client().get(api + "/check").json()["release"]}
    assert APIClient().get(url, params).status_code == 401
    assert viewer.client().get(url, params).status_code == 403
    assert owner.client(ApiToken.CAPTURE).get(url, params).status_code == 403
    assert owner.client(ApiToken.CI).get(url, params).status_code == 403
    assert stranger.client().get(url, params).status_code == 404
    assert owner.client(brand=initech).get(url, params).status_code == 404
    assert owner.client().get(url).status_code == 400


def test_release_identity_survives_draft_edits_and_tracks_live_translations(owner, course):
    api, path, films = course
    c = owner.client()
    check, export = api + "/check", api + "/course.zip"
    original = c.get(check).json()
    es = c.get(check, {"lang": "es"}).json()
    assert original["release"] != es["release"] and original["video_bytes"] == 22
    assert "release" not in c.get(check, {"draft": 1}).json()
    assert "release" not in c.get(check, {"lang": "de"}).json()
    path.draft["title"] = "Other draft"
    path.revision += 1
    path.save()
    LanguageTrack.objects.update(draft={"title": "new draft"})
    assert es["release"] == c.get(check, {"lang": "es"}).json()["release"]
    path.published.update(task={"inputs": "Customer"}, task_cuts=[film.published_version_id for film in films[::-1]])
    path.save()
    assert es["release"] == c.get(check, {"lang": "es"}).json()["release"]
    LanguageTrack.objects.update(published=None)
    assert c.get(export, {"release": es["release"], "lang": "es"}).status_code == 409
    assert c.get(check).json()["release"] == original["release"]
    Film.objects.filter(pk=films[0].pk).update(stale=True)
    assert c.get(export, {"release": original["release"]}).status_code == 409
    Film.objects.filter(pk=films[0].pk).update(stale=False, visibility=Film.PRIVATE)
    assert c.get(export, {"release": original["release"]}).status_code == 409
    path.published = None
    path.save()
    assert c.get(export, {"release": original["release"]}).status_code == 409


def test_release_is_checked_again_after_copying_assets(owner, monkeypatch, course):
    api, _, films = course
    c = owner.client()
    release = c.get(api + "/check").json()["release"]
    build = courses._build

    def change_mid_export(*args):
        build(*args)
        Film.objects.filter(pk=films[1].pk).update(visibility=Film.PRIVATE)

    monkeypatch.setattr(courses, "_build", change_mid_export)
    response = c.get(api + "/course.zip", {"release": release})
    assert response.status_code == 409 and response.json()["code"] == "release_changed"


def test_archive_limits_and_missing_files_fail_without_partial_zip(owner, settings, course):
    api, _, films = course
    c = owner.client()
    url = api + "/course.zip"
    params = {"release": c.get(api + "/check").json()["release"]}
    for limit in (10, 1000):
        settings.PFA_MAX_COURSE_BYTES = limit
        response = c.get(url, params)
        assert response.status_code == 413 and response.json()["code"] == "course_too_large"
    settings.PFA_MAX_COURSE_BYTES = 1_000_000
    cut = films[0].published_version
    cut.video.storage.delete(cut.guide_images["1"])
    assert c.get(url, params).status_code == 503
    cut.video.save("empty.mp4", ContentFile(b""))
    report = c.get(api + "/check").json()
    assert not report["ready"] and report["lessons"][-1]["issues"] == ["video_missing"]


def test_activity_follows_live_lesson_order_and_current_cut(owner, course):
    api, path, films = course
    c = owner.client()
    first = films[1]
    for kind in ("play", "view", "complete"):
        first.view_events.create(learning_path=path, kind=kind, version=first.published_version)
    data = c.get(api).json()
    assert [row["id"] for row in data["activity"]] == path.published["films"]
    assert data["activity"][0]["stats"] == {"view": 1, "play": 1, "complete": 1}
    assert data["activity"][1]["stats"] == {}
    replacement = Version.objects.create(take=first.latest_take, status=Version.READY, number=2)
    Film.objects.filter(pk=first.pk).update(published_version=replacement)
    data = c.get(api).json()
    assert data["stats"]["play"] == 1 and data["activity"][0]["stats"] == {}
    Film.objects.filter(pk=first.pk).update(visibility=Film.PRIVATE)
    assert len(c.get(api).json()["activity"]) == 1


@pytest.mark.e2e
@pytest.mark.skipif(not chromium_available() or not shutil.which("ffmpeg"), reason="needs Chromium and ffmpeg")
def test_offline_course_and_scorm_resume(tmp_path, owner, course):
    from playwright.sync_api import expect, sync_playwright

    api, _, films = course
    clip = subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=navy:s=320x180:d=13.1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1",
    ])
    for film in films:
        film.published_version.video.save("video.mp4", ContentFile(clip))
    with archive(owner.client(), api, "es") as bundle:
        bundle.extractall(tmp_path)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(offline=True, viewport={"width": 360, "height": 740})
        page = ctx.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") else None)
        url = (tmp_path / "index.html").as_uri()
        page.goto(url)
        page.wait_for_function("document.querySelector('video').readyState >= 1")
        page.wait_for_function("document.querySelector('video').textTracks[0]?.cues?.length > 0")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#find").fill("siguiente")
        page.locator(".match").first.click()
        page.wait_for_function("document.querySelector('video').currentTime > 6")
        page.locator("#next").click()
        page.locator("#contents [data-index='0']").click()
        page.wait_for_function("document.querySelector('video').currentTime > 6")
        page.locator("#tour").click()
        practice = page.frame_locator("#player")
        caption = practice.locator("#caption")
        expect(caption).to_have_attribute("tabindex", "0")
        caption.focus()
        caption.press("ArrowRight")
        previous = practice.get_by_role("button", name="Back", exact=True)
        expect(previous).to_have_text("← Back")
        previous.click()
        expect(practice.locator("#counter")).to_contain_text("Step 1")
        practice.locator("#spot").click()
        expect(page.locator("#count")).to_have_text("1 of 2 complete")
        page.reload()
        expect(page.locator("#count")).to_have_text("1 of 2 complete")

        # A simulated LMS has its own learner record, independent of the file's local position.
        page.add_init_script("""
          window.data = JSON.parse(sessionStorage.getItem("lms") || "{}");
          window.API = {
            LMSInitialize: () => "true", LMSGetValue: key => data[key] || "",
            LMSSetValue: (key, value) => { data[key] = value; return "true"; },
            LMSCommit: () => { sessionStorage.setItem("lms", JSON.stringify(data)); return !window.fail; },
            LMSFinish: () => { sessionStorage.setItem("finished", "yes"); return "true"; }
          };
        """)
        page.reload()
        expect(page.locator("#count")).to_have_text("0 of 2 complete")
        page.locator("#done").click()
        page.locator("#next").click()
        assert page.evaluate("data['cmi.core.lesson_status']") == "incomplete"
        assert page.evaluate("data['cmi.core.exit']") == "suspend"
        assert page.evaluate("data['cmi.core.lesson_location']") == "2"
        page.reload()
        assert page.evaluate("sessionStorage.getItem('finished')") == "yes"
        assert page.evaluate("data['cmi.core.session_time']").count(":") == 2
        expect(page.locator("#title")).to_have_text("Parte 1")
        expect(page.locator("#count")).to_have_text("1 of 2 complete")
        page.evaluate("window.fail = true")
        page.locator("#done").click()
        expect(page.locator("#saved")).to_contain_text("save failed")
        page.evaluate("window.fail = false")
        page.locator("#retry").click()
        expect(page.locator("#saved")).to_have_text("Completion sent to LMS")
        expect(page.locator("#retry")).to_be_hidden()
        assert page.evaluate("data['cmi.core.lesson_status']") == "completed"
        page.reload()
        expect(page.locator("#saved")).to_contain_text("Review mode")
        page.evaluate("""sessionStorage.setItem("lms", JSON.stringify({"cmi.core.credit": "no-credit"}))""")
        page.reload()
        expect(page.locator("#saved")).to_contain_text("Review mode")
        page.locator("#done").click()
        assert page.evaluate("Object.keys(data)") == ["cmi.core.credit"]
        page.evaluate("""sessionStorage.setItem("lms", JSON.stringify({"cmi.suspend_data": "unreadable"}))""")
        page.reload()
        expect(page.locator("#saved")).to_contain_text("Could not load LMS progress")
        page.locator("#done").click()
        assert page.evaluate("data['cmi.suspend_data']") == "unreadable"
        assert not errors, errors
        browser.close()
