"""Check a full author and viewer session against two published films on a disposable local server."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def check_search_layout(page):
    field = page.get_by_role("searchbox")
    expect(field).to_be_visible()
    offset, gap = field.evaluate("""input => {
        const box = input.getBoundingClientRect();
        const icon = input.labels[0].querySelector('svg').getBoundingClientRect();
        const style = getComputedStyle(input);
        const text = box.left + parseFloat(style.borderLeftWidth) + parseFloat(style.paddingLeft);
        return [icon.y + icon.height / 2 - (box.y + box.height / 2), text - icon.right];
    }""")
    assert abs(offset) <= 1 and gap >= 6, (page.url, offset, gap)


def main(origin: str, first: str, second: str):
    if urlsplit(origin).hostname not in {"127.0.0.1", "localhost"} or first == second:
        raise ValueError("Use a disposable local server with two distinct Acme films.")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(base_url=origin, permissions=["clipboard-read", "clipboard-write"])
        assert ctx.request.get("/api/v1/me").json()["localMode"]
        films = [ctx.request.get(f"/api/v1/films/{film}").json() for film in (first, second)]
        a, b = (film["title"] for film in films)
        assert a == "Send your first invoice" and b == "Find and share the payment link"
        p = ctx.new_page()
        errors = []
        p.on("pageerror", lambda error: errors.append(str(error)))
        p.set_default_timeout(10000)
        p.set_viewport_size({"width": 1366, "height": 940})

        def click(label):
            p.get_by_role("button", name=label, exact=True).click()

        def width():
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), p.url

        def shot(name):
            if location := os.environ.get("PFA_PATH_SCREENSHOTS"):
                p.evaluate("document.fonts.ready")
                p.screenshot(path=str(Path(location) / f"{name}.jpg"), quality=90)

        p.goto("/films")
        check_search_layout(p)
        p.goto("/paths/new")
        check_search_layout(p)
        title = p.get_by_label("Path title")
        title.fill("Get paid with Acme Invoices")
        p.get_by_label("Introduction (optional)").fill("Create an invoice, check the total and share a payment link with your customer.")
        p.get_by_text("Task notes for AI", exact=True).click()
        p.get_by_label("Required inputs").fill("Customer and invoice amount")
        p.get_by_label("Side effects").fill("Send invoice shares the payment link")
        click("Add " + b)
        click("Add " + a)
        click("Move " + a + " up")
        p.reload()
        expect(title).to_have_value("Get paid with Acme Invoices")
        expect(p.locator(".path-lesson a")).to_have_text([a, b])
        click("Save draft")
        p.wait_for_url("**/paths/path_*")
        path_id = urlsplit(p.url).path.split("/")[-1]
        api = f"/api/v1/paths/{path_id}"
        public = f"/learn/{path_id}"
        assert ctx.request.get(public).status == 404
        assert ctx.request.get(public + "/guide.md").status == 404
        assert ctx.request.get(public + "/guide.json").status == 404
        click("Publish path")
        p.get_by_role("dialog").get_by_role("button", name="Publish", exact=True).click()
        click("Copy link")
        link = p.evaluate("navigator.clipboard.readText()")
        assert link == origin + public
        click("Copy embed")
        assert link + "/embed" in p.evaluate("navigator.clipboard.readText()")
        title.fill("Private edit")
        click("Save draft")
        p.get_by_text("Unpublished changes").wait_for()
        assert "Private edit" not in ctx.request.get(public).text()
        click("Copy for AI")
        dialog = p.get_by_role("dialog")
        preview = dialog.get_by_label("Markdown preview")
        md = ctx.request.get(public + "/guide.md").text()
        expect(preview).to_have_value(md)
        assert "Private edit" not in md and "Customer and invoice amount" in md
        click("Copy guide")
        expect(dialog.get_by_role("status")).to_have_text("Guide copied")
        assert p.evaluate("navigator.clipboard.readText()") == md
        dialog.get_by_label("Guide language").select_option("es")
        click("Copy JSON link")
        expect(dialog.get_by_role("status")).to_have_text("JSON link copied")
        guide_url = p.evaluate("navigator.clipboard.readText()")
        assert guide_url == link + "/guide.json?lang=es"
        guide = ctx.request.get(guide_url).json()
        assert guide["lessons"][0]["title"] == "Facturas paso a paso" and guide["lessons"][1]["fallback"]
        dialog.get_by_label("Include lessons").select_option(films[1]["slug"])
        click("Copy Markdown link")
        expect(dialog.get_by_role("status")).to_have_text("Markdown link copied")
        single = p.evaluate("navigator.clipboard.readText()")
        assert single == link + "/guide.md?lang=es&film=" + films[1]["slug"]
        expect(preview).to_have_value(ctx.request.get(single).text())
        assert not ctx.request.get(api).json()["stats"]
        p.keyboard.press("Escape")
        print("Task notes, published guide, translated JSON, single lesson, clipboard and zero player activity passed.")
        click("Restore published version")
        p.get_by_role("dialog").get_by_role("button", name="Restore", exact=True).click()
        expect(title).to_have_value("Get paid with Acme Invoices")
        p.get_by_text("All lessons are ready.").wait_for()
        click("Copy CLI command")
        command = p.evaluate("navigator.clipboard.readText()")
        assert command.startswith(f"pfa paths export {path_id} --release ")
        with p.expect_download() as download:
            click("Download course ZIP")
        with ZipFile(download.value.path()) as course, TemporaryDirectory() as folder:
            assert command.split()[-1].encode() in course.read("release.json")
            course.extractall(folder)
            offline = browser.new_context(offline=True, viewport={"width": 1366, "height": 900})
            local = offline.new_page()
            local.set_default_timeout(8000)
            local.on("pageerror", lambda e: errors.append(str(e)))
            local.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") else None)
            local.goto((Path(folder) / "index.html").as_uri())
            check_search_layout(local)
            local.wait_for_function("document.querySelector('video').readyState >= 1")
            local.locator("#movie").evaluate("v => { v.currentTime = v.duration - 0.2; return v.play(); }")
            expect(local.locator("#count")).to_have_text("1 of 2 complete")
            local.locator("#next").click()
            expect(local.locator("#title")).to_have_text(b)
            local.locator("#tour").click()
            practice = local.frame_locator("#player")
            expect(practice.locator("#spot")).to_be_visible()
            if location := os.environ.get("PFA_PATH_SCREENSHOTS"):
                local.screenshot(path=str(Path(location) / "offline-course.jpg"), quality=90)
            for _ in range(practice.locator("#steps span").count()):
                practice.locator("#spot").click()
            expect(local.locator("#count")).to_have_text("Path complete")
            offline.close()
        print("Browser download, released metadata, real MP4 and offline interactive course passed.")
        p.get_by_label("Required language").select_option("es")
        p.get_by_text("Translation missing").wait_for()
        expect(p.get_by_text("Download course ZIP")).to_have_count(0)
        click("Copy review prompt for agent")
        prompt = p.evaluate("navigator.clipboard.readText()")
        assert "film_save_translation" in prompt and "language=es" in prompt and path_id in prompt
        p.get_by_label("Search titles and scripts").fill("Northwind")
        expect(p.locator(".pick-lesson")).to_have_count(1)
        check_search_layout(p)
        p.get_by_label("Search titles and scripts").fill("")
        expect(p.locator(".pick-lesson")).to_have_count(2)
        width()
        p.get_by_label("Search titles and scripts").blur()
        p.locator(".toast").wait_for(state="hidden")
        p.evaluate("window.scrollTo(0,0)")
        shot("path-editor")
        p.set_viewport_size({"width": 360, "height": 820})
        check_search_layout(p)
        width()
        p.goto("/paths")
        p.locator(".path-item").first.wait_for()
        check_search_layout(p)
        width()
        print("Draft recovery, ordering, publication, copying, draft isolation and rollback passed.")
        p.set_viewport_size({"width": 1366, "height": 940})
        p.goto(link)
        player = p.frame_locator("#player")
        video = player.locator("video")
        expect(p.locator("#title")).to_have_text(a)
        expect(video).to_be_visible()
        click("Try tour")
        expect(player.locator("#spot")).to_be_visible()
        width()
        shot("learning-path")
        click("Watch")
        expect(video).to_be_visible()
        p.get_by_label("Search lessons and steps").fill("payment link")
        expect(p.locator(".match")).to_have_count(2)
        check_search_layout(p)
        p.locator(".match").last.click()
        expect(p.locator("#title")).to_have_text(b)
        p.wait_for_function("document.querySelector('iframe').contentDocument?.querySelector('video')?.currentTime > 3")
        click("Copy lesson link")
        copied = p.evaluate("navigator.clipboard.readText()")
        assert films[1]["slug"] in copied and "&t=" in copied, copied
        p.goto(copied)
        expect(p.locator("#title")).to_have_text(b)
        video.evaluate("v => { v.currentTime = v.duration - 0.3; return v.play(); }")
        expect(p.locator("#count")).to_have_text("1 of 2 complete")
        p.goto(link)
        expect(p.locator("#count")).to_have_text("1 of 2 complete")
        click("Continue →")
        p.get_by_label("Language", exact=True).select_option("es")
        expect(p.locator("#title")).to_have_text("Facturas paso a paso")
        click("Copy for AI")
        expect(preview).to_have_value(ctx.request.get(public + "/guide.md?lang=es").text())
        expect(dialog.get_by_label("Guide language")).to_have_value("es")
        width()
        dialog.get_by_role("button", name="Close", exact=True).click()
        expect(p.locator("#contents")).to_contain_text("Original")
        assert "?lang=es" in p.locator("#guide").get_attribute("href")
        click("Try tour")
        spot = player.locator("#spot")
        expect(spot).to_be_visible()
        for _ in range(player.locator("#steps span").count()):
            spot.click()
        expect(p.locator("#count")).to_have_text("Path complete")
        p.reload()
        expect(p.locator("#count")).to_have_text("Path complete")
        width()
        p.set_viewport_size({"width": 360, "height": 820})
        width()
        click("Reset")
        p.get_by_role("dialog").get_by_role("button", name="Reset progress", exact=True).click()
        expect(p.locator("#count")).to_have_text("0 of 2 complete")
        width()
        print("Timed search, deep links, progress, fallback languages, tour completion and reset passed.")
        p.goto(link + "/embed")
        expect(video).to_be_visible()
        check_search_layout(p)
        width()
        stats = ctx.request.get(api).json()["stats"]
        assert stats["tour_end"] >= 1 and stats["complete"] == 1
        p.goto("/paths/" + path_id)
        expect(p.locator(".lesson-breakdown")).to_contain_text("100%")
        click("Tour")
        # The viewer opened the tour, switched to the localized tour, then reloaded it.
        expect(p.locator(".lesson-breakdown")).to_contain_text("1 of 3")
        width()
        p.set_viewport_size({"width": 1366, "height": 920})
        p.locator(".path-stats").scroll_into_view_if_needed()
        shot("path-activity")
        click("Withdraw path")
        p.get_by_role("dialog").get_by_role("button", name="Withdraw", exact=True).click()
        expect(p.get_by_text("Publish path", exact=True)).to_be_visible()
        assert ctx.request.get(link + "/embed").status == ctx.request.get(link).status == 404
        assert ctx.request.get(guide_url).status == ctx.request.get(single).status == 404
        click("Delete path")
        p.get_by_role("dialog").get_by_role("button", name="Delete", exact=True).click()
        p.wait_for_url("**/paths")
        assert ctx.request.get(api).status == 404
        p.goto("/f/" + films[0]["slug"])
        check_search_layout(p)
        assert not errors, errors
        browser.close()
        print("Mobile layouts, embedded viewer, activity, withdrawal and deletion passed.")


if __name__ == "__main__":
    main(os.environ["PFA_API_URL"].rstrip("/"), sys.argv[1], sys.argv[2])
