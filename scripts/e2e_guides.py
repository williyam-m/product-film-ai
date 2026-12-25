"""Review the Spanish draft created by e2e_mcp.py, then test live and offline reading."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def main(origin: str, film: str):
    if urlsplit(origin).hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("Use a disposable local server.")
    with sync_playwright() as pw, TemporaryDirectory() as work:
        browser = pw.chromium.launch()
        ctx = browser.new_context(base_url=origin, permissions=["clipboard-read", "clipboard-write"])
        p = ctx.new_page()
        p.set_default_timeout(12000)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        info = ctx.request.get(f"/api/v1/films/{film}").json()
        assert ctx.request.get("/api/v1/me").json()["localMode"]
        assert info["title"] == "Send your first invoice" and info["latest_version"]["number"] == 1
        share = info["share_url"]
        assert urlsplit(share).netloc == urlsplit(origin).netloc
        localized = share + "?lang=es"

        def click(name):
            p.get_by_role("button", name=name, exact=True).first.click()

        def width():
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), p.url

        p.goto(f"/studio/{film}?tab=languages")
        title = p.get_by_label("Translated title", exact=True)
        expect(title).to_have_value("Envía tu primera factura")
        click("Copy translation prompt")
        assert "film_save_translation" in p.evaluate("navigator.clipboard.readText()")
        title.fill("Facturas paso a paso")
        p.reload()
        expect(title).to_have_value("Facturas paso a paso")
        click("Save translation")
        p.get_by_text("Translation draft saved", exact=True).wait_for()
        assert "Facturas paso a paso" not in ctx.request.get(localized).text()
        click("Preview step 2")
        expect(p.locator(".caption-preview")).to_contain_text("Northwind")
        p.locator("video").evaluate("v => v.pause()")
        click("Publish translation")
        p.get_by_role("dialog").get_by_role("button", name="Publish", exact=True).click()
        click("Copy language link")
        assert p.evaluate("navigator.clipboard.readText()") == localized
        title.fill("Draft only")
        click("Save translation")
        click("Restore published text")
        p.get_by_role("dialog").get_by_role("button", name="Restore", exact=True).click()
        expect(title).to_have_value("Facturas paso a paso")
        with p.expect_download() as download:
            p.get_by_text("Guide ZIP · es", exact=True).click()
        with ZipFile(download.value.path()) as z:
            assert "Facturas paso a paso" in z.read("guide.md").decode()
            assert "Northwind" in z.read("captions.srt").decode()
            assert z.read("captions.vtt").startswith(b"WEBVTT")
            assert all(f"steps/{n}.jpg" in z.namelist() for n in range(1, 5))
            assert "tour.html" in z.namelist() and "steps/tour-1.jpg" in z.namelist()
            z.extractall(work)
        print("Translation preview, draft recovery, publication, revision restore and localized export passed.")
        p.set_viewport_size({"width": 375, "height": 815})
        width()
        p.goto(share + "?t=4")
        p.wait_for_function("video.currentTime > 3.9")
        p.get_by_label("Language", exact=True).select_option("es")
        p.wait_for_url("**lang=es*")
        expect(p.locator("h1")).to_have_text("Facturas paso a paso")
        p.wait_for_function("""video.currentTime > 3.9 && Array.from(video.textTracks).some(
            t => t.language === 'es' && t.mode === 'showing' && t.cues?.length >= 4)""")
        p.get_by_label("Search transcript").fill("artículo")
        expect(p.locator(".line:visible")).to_have_count(1)
        click("Copy link at time")
        p.get_by_text("Link copied", exact=True).wait_for()
        assert "lang=es" in p.evaluate("navigator.clipboard.readText()")
        width()
        p.get_by_text("Read guide", exact=False).click()
        expect(p.locator("article")).to_have_count(4)
        p.get_by_label("Mark step 1 done").check()
        expect(p.locator(".count")).to_have_text("1 of 4 done")
        click("Reset")
        expect(p.locator(".count")).to_have_text("0 of 4 done")
        p.wait_for_function("Array.from(document.images).every(i => i.naturalWidth > 0)")
        width()
        assert p.pdf(format="A4").startswith(b"%PDF-")
        p.locator("article a").first.click()
        p.wait_for_function("video.currentTime >= 2")
        assert "lang=es" in p.url
        p.goto(Path(work, "index.html").as_uri())
        p.wait_for_function("Array.from(document.images).every(i => i.naturalWidth > 0)")
        expect(p.locator("article img")).to_have_count(4)
        expect(p.locator("h1")).to_have_text("Facturas paso a paso")
        width()
        p.get_by_text("Try interactive tour", exact=True).click()
        expect(p.locator("#spot")).to_be_visible()
        p.keyboard.press("ArrowRight")
        expect(p.locator("#counter")).to_contain_text("Step 2")
        click("Back")
        expect(p.locator("#counter")).to_contain_text("Step 1")
        p.goto(localized + "&tour=1")
        expect(p.locator("#caption")).to_contain_text("Northwind")
        total = len(info["published_version"]["timeline"]["tour"])
        assert total > 1
        for step in range(total):
            expect(p.locator("#counter")).to_have_text(f"Step {step + 1} of {total}")
            p.locator("#spot").click()
        p.get_by_text("Tour complete", exact=True).wait_for()
        click("Replay")
        expect(p.locator("#counter")).to_contain_text("Step 1")
        width()
        p.goto(info["embed_url"] + "?tour=1&lang=es")
        p.set_viewport_size({"width": 375, "height": 211})
        expect(p.locator("#spot")).to_be_visible()
        width()
        stats = ctx.request.get(f"/api/v1/films/{film}/stats").json()
        assert stats["tours"] >= 2 and stats["toursFinished"] >= 1
        p.set_viewport_size({"width": 375, "height": 815})
        print("Interactive tour, keyboard controls, offline mode, embed and completion verified.")
        p.goto(f"/studio/{film}?tab=languages")
        click("Unpublish translation")
        p.get_by_role("dialog").get_by_role("button", name="Unpublish", exact=True).click()
        p.get_by_text("Translation hidden", exact=True).wait_for()
        assert ctx.request.get(share + "/captions.vtt?lang=es").status == 404
        click("Publish translation")
        p.get_by_role("dialog").get_by_role("button", name="Publish", exact=True).click()
        p.get_by_text("Translation published", exact=True).wait_for()
        assert ctx.request.get(share + "/captions.vtt?lang=es").ok
        assert not errors, errors
        browser.close()
        print("Localized playback, timed links, search, guide, PDF, offline ZIP and withdrawal passed.")


if __name__ == "__main__":
    main(os.environ.get("PFA_API_URL", "http://localhost:8010").rstrip("/"), sys.argv[1])
