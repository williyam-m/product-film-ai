"""Exercise the browser workflow on the disposable Acme film created by e2e_mcp.py."""

from __future__ import annotations

import os
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main(origin: str, film_id: str) -> None:
    if urlsplit(origin).hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("Use a disposable local server.")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
        ctx = browser.new_context(base_url=origin, permissions=["clipboard-read", "clipboard-write"])
        # Exercise the action without opening any external site.
        ctx.route("https://acme.test/**", lambda route: route.fulfill(body="Demo"))
        page = ctx.new_page()
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        path = f"/api/v1/films/{film_id}"

        def film():
            return ctx.request.get(path).json()

        def click(label):
            page.get_by_role("button", name=label, exact=True).first.click()

        def field(label):
            return page.get_by_label(label, exact=True).first

        def check_width():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url

        initial = film()
        baseline = ctx.request.get(path + "/stats").json()
        assert ctx.request.get("/api/v1/me").json()["localMode"]
        assert initial["title"] == "Send your first invoice" and initial["latest_version"]["number"] == 1
        for url in (initial["share_url"], initial["embed_url"], initial["studio_url"]):
            assert urlsplit(url).netloc == urlsplit(origin).netloc, "Use the configured local origin."
        share = initial["share_url"]
        page.goto("/films")
        field("Search films").fill("payment link")
        page.wait_for_url("**search=payment+link*")
        page.locator(f'a.title[href="/studio/{film_id}"]').click()
        field("Title").fill("Acme walkthrough")
        click("Undo")
        expect(field("Title")).to_have_value(initial["title"])
        click("Redo")
        field("Line b1").fill("Track invoices from draft to payment.")
        field("Action button").check()
        field("Button label").fill("Try invoicing")
        field("Destination URL").fill("https://acme.test/new")
        page.reload()
        expect(field("Title")).to_have_value("Acme walkthrough")
        click("Direct")
        click("Launch")
        page.get_by_role("button", name="Shorts").click()
        field("Opening and social headline").fill("From draft to payment link")
        page.get_by_role("combobox", name="Payoff shot").click()
        page.get_by_role("listbox").get_by_role("option", name="b5 ·").click()
        page.locator(".plan-summary").wait_for()
        expect(page.locator(".storyboard .in-clip")).to_have_count(4)
        page.get_by_role("button", name="Edit line b1").click()
        expect(field("Line b1")).to_be_focused()
        click("Look")
        page.get_by_role("combobox", name="Quality").select_option("720p")
        click("Booth")
        expect(page.locator(".prompter")).to_contain_text("Track invoices")
        click("Record this line")
        page.get_by_text("Stop", exact=True).wait_for()
        page.wait_for_timeout(800)  # collect actual media samples
        click("Stop")
        page.get_by_text("b1 ✓").click()
        recording = page.locator(".media-frame").filter(has=page.locator("audio"))
        recording.get_by_role("button", name="Play", exact=True).click()
        page.wait_for_function("document.querySelector('audio').currentTime > 0.1")
        click("Use the AI voice for this line again")
        page.locator("audio").wait_for(state="detached")
        click("Render draft")
        expect(page.get_by_role("button", name="Publish v2")).to_be_visible(timeout=300000)
        assert film()["published_version"]["number"] == 1
        assert "Try invoicing" not in ctx.request.get(share).text()
        cut = film()["latest_version"]
        assert cut["timeline"]["social"]["format"] == "9:16"
        assert cut["timeline"]["segments"][0]["out_end"] == 2.4
        click("Preview 9:16")
        preview = page.get_by_role("dialog", name="Social cut · v2")
        expect(preview).to_be_visible()
        page.wait_for_function("document.querySelector('dialog video').videoHeight === 1920")
        for label in ("SRT", "VTT"):
            response = ctx.request.get(preview.get_by_role("link", name=label).get_attribute("href"))
            assert response.ok and "Track invoices" in response.text()
        page.keyboard.press("Escape")
        expect(preview).not_to_be_visible()
        click("Versions")
        comparison = page.locator(".comparison")
        for change in ("Live v1 → v2", "Acme walkthrough", "Track invoices", "https://acme.test/new"):
            expect(comparison).to_contain_text(change)
        print("Draft rendered and compared. The live film is unchanged.")
        source = initial["latest_version"]["id"]
        if ctx.request.get(f"/api/v1/versions/{source}/languages/es").json()["published"]:
            click("Languages")
            page.get_by_text("Reuse 3 matching steps from v1").click()
            expect(field("Translate step 1")).to_have_value("")
            expect(field("Translate step 2")).to_have_value("Crea una factura para Northwind.")
        click("Comments")
        page.locator(".timeline").press("Home")
        page.locator(".timeline").press("ArrowRight")
        field("Comment").fill("Review the opening.")
        click("Comment")
        page.locator(".comment").get_by_text("Review the opening.", exact=True).wait_for()
        assert ctx.request.get(path + "/comments").json()["comments"][0]["version"] == film()["latest_version"]["id"]
        click("Resolve")
        page.get_by_text("resolved", exact=True).wait_for()
        click("Versions")
        click("Watch")
        click("Comments")
        page.get_by_role("button", name="Switch version", exact=False).click()
        page.get_by_text("Take 1 · v2", exact=True).wait_for()
        click("Publish v2")
        page.get_by_role("dialog", name="Publish version 2?").wait_for()
        click("Confirm publication")
        page.get_by_text("Live v2", exact=True).wait_for()
        click("Share")
        click("Copy Share link")
        assert page.evaluate("navigator.clipboard.readText()") == share
        for link in page.locator(".downloads a").all():
            assert ctx.request.get(link.get_attribute("href")).ok
        page.goto(share + "?t=4")
        page.wait_for_function("video.currentTime >= 3.9")
        field("Search transcript").fill("total")
        expect(page.locator(".line:visible")).to_have_count(1)
        field("Search transcript").fill("")
        field("Pause after each step").check()
        page.evaluate("video.playbackRate = 2")
        page.locator(".line").first.click()
        page.wait_for_function("video.paused && video.currentTime > 4")
        click("Copy link at time")
        page.get_by_text("Link copied").wait_for()
        assert page.evaluate("navigator.clipboard.readText()").startswith(share + "?t=")
        field("Pause after each step").uncheck()
        click("Next step")
        page.wait_for_function("video.ended", timeout=30000)
        with page.expect_popup() as popup:
            page.locator(".action").click()
        popup.value.close()
        with page.expect_download() as download:
            page.get_by_text("Download transcript").click()
        assert "Track invoices" in download.value.path().read_text()
        page.goto(initial["embed_url"])
        page.evaluate("video.playbackRate=3;video.play()")
        page.wait_for_function("video.ended", timeout=30000)
        expect(page.locator(".action")).to_be_visible()
        page.goto(initial["studio_url"])
        click("Stats")
        page.locator(".reach").first.wait_for()
        stats = ctx.request.get(path + "/stats").json()
        assert stats["actions"] == baseline["actions"] + 1 and stats["embeds"] == baseline["embeds"] + 1, stats
        assert stats["published"]["plays"] == 2 and stats["published"]["completes"] == 2, stats
        assert all(b["reached"] == 2 for b in stats["published"]["beats"]), stats
        page.locator(".reach").last.click()
        page.wait_for_function("document.querySelector('video').currentTime > 6")
        print("Comments, publishing, timed links, exports, embeds, actions and step counts verified.")
        page.set_viewport_size({"width": 375, "height": 812})
        for tab in ["Direct", "Share", "Stats", "Script", "Look", "Booth", "Languages", "Comments", "Versions"]:
            click(tab)
            check_width()
        click("Watch")
        click("Publish v1")
        page.get_by_role("dialog", name="Restore version 1?").wait_for()
        click("Confirm publication")
        page.get_by_text("Live v1", exact=True).wait_for()
        assert "Try invoicing" not in ctx.request.get(share).text()
        click("Move to Trash")
        page.get_by_role("dialog").get_by_role("button", name="Move to trash", exact=True).click()
        page.wait_for_url("**/films")
        assert ctx.request.get(share).status == 404
        click("Trash")
        page.locator("article").filter(has_text=initial["title"]).get_by_text("Restore").click()
        page.get_by_text("Restored", exact=True).wait_for()
        assert ctx.request.get(share).ok
        for route in ["films", "features", "docs", "planner", "runners", "brand", "settings", "connect"]:
            page.goto("/" + route, wait_until="networkidle")
            check_width()
        assert not errors, errors
        browser.close()
        print("Mobile layout, version rollback, trash and restore verified.")


if __name__ == "__main__":
    main(os.environ.get("PFA_API_URL", "http://localhost:8010").rstrip("/"), sys.argv[1])
