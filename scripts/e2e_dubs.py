"""Use only on an empty, disposable local.sh instance. Exercises real render, speech and playback."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

import httpx
from mcp import Client, StdioServerParameters
from playwright.sync_api import expect, sync_playwright

from pfa.manifest import Manifest

DEMO = Path(__file__).resolve().parents[1] / "docs/film"
TITLE = "Send an invoice with Acme"


def fixture(client):
    assert client.get("/api/v1/me").json()["localMode"]
    assert client.get("/api/v1/films").json() == [], "Use an empty local test workspace."
    take = Manifest.model_validate({
        "title": TITLE, "app_name": "Acme Invoices", "frame": "none", "viewport": {"width": 1920, "height": 1080},
        "beats": [
            {"id": "b1", "say": "Open a new invoice.", "chapter": "Invoices", "footage_start": 0, "footage_end": 4.7},
            {"id": "b2", "say": "Choose Northwind and check the total.", "footage_start": 4.7, "footage_end": 10.5},
            {"id": "b3", "say": "Send the payment link.", "payoff": True, "footage_start": 10.5, "footage_end": 13.9},
        ],
    })
    take.confirmation_code = take.compute_confirmation_code()
    uploaded = client.post("/api/v1/takes", files={
        "footage": ("demo.mp4", (DEMO / "acme-launch.mp4").read_bytes()),
        "poster": ("demo.jpg", (DEMO / "poster.jpg").read_bytes()),
        "manifest": ("manifest.json", take.model_dump_json()),
    }).raise_for_status().json()
    api = "/api/v1/films/" + uploaded["film"]
    print("Uploaded fixture", uploaded["film"], flush=True)
    for _ in range(240):
        info = client.get(api).raise_for_status().json()
        latest = info["latest_version"]
        if latest["status"] == "ready":
            return info
        assert latest["status"] != "failed", latest["error"]
        time.sleep(1)
    raise TimeoutError("Film render")


def stream_hash(path, stream):
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-map", "0:" + stream, "-c", "copy", "-f", "hash", "-",
    ])


async def agent_voice(env, cut):
    params = StdioServerParameters(command=sys.executable, args=["-m", "pfa", "serve"], env=env)
    async with Client(params, read_timeout_seconds=45) as agent:
        query = {"versionId": cut["id"], "language": "es"}

        async def call(tool, args):
            res = await agent.call_tool(tool, args)
            assert not res.is_error, res
            return res.content[0].text

        track = json.loads(await call("film_translation", query))
        assert set(track["seconds"]) == {"b1", "b2", "b3"}
        result = await call("film_save_translation", {
            **query, **track["draft"], "revision": track["revision"], "voice": next(iter(track["voices"])),
        })
        assert "private dub" in result
        for _ in range(60):
            state = json.loads(await call("film_translation", query))
            if state["dub"]["status"] not in ("queued", "rendering"):
                assert state["dub"]["status"] == "ready" and not state["published"]
                print("MCP private dub and timing report passed.")
                return
            await asyncio.sleep(0.5)
        raise TimeoutError("Agent dub")


def verify(client, info):
    assert info["title"] == TITLE and info["latest_version"]["number"] == 1
    cut = info["latest_version"]
    api = f"/api/v1/versions/{cut['id']}/languages/es"
    share = info["share_url"]
    track = client.get(api).raise_for_status().json()
    assert track["voices"], "Install a Spanish system voice or eSpeak NG."
    with sync_playwright() as pw, TemporaryDirectory() as folder:
        browser = pw.chromium.launch()
        ctx = browser.new_context(base_url=str(client.base_url), viewport={"width": 1440, "height": 960})
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(15000)

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        def shot(label):
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if location := os.environ.get("PFA_DUB_SCREENSHOTS"):
                page.screenshot(path=Path(location) / f"{label}.jpg", quality=90)

        def play():
            page.locator("video").evaluate("v => { v.currentTime=3.4; v.playbackRate=3; return v.play(); }")
            page.wait_for_function("document.querySelector('video').currentTime > 4.1 && document.querySelector('video').videoWidth > 0")

        page.goto(info["studio_url"] + "?tab=languages")
        page.get_by_label("Translation language").select_option("es")
        page.get_by_label("Translated title", exact=True).fill("Envía una factura")
        page.get_by_label("Translate chapter b1").fill("Facturas")
        first = page.get_by_label("Translate step 1", exact=True)
        first.fill("Abre una factura.")
        page.get_by_label("Translate step 2", exact=True).fill("Elige Northwind y revisa el total.")
        last = page.get_by_label("Translate step 3", exact=True)
        last.fill("Comparte el enlace de pago. " * 8)
        click("Render dub" if not track["dub"] else "Render new dub")
        click("Go to step 3")
        expect(last).to_be_focused()
        last.fill("Envía el enlace.")
        before = time.monotonic()
        click("Render new dub")
        page.get_by_role("button", name="Play dub").wait_for()
        print(f"Private dub visible in {time.monotonic() - before:.2f}s for {cut['duration']}s master")
        data = client.get(api).raise_for_status().json()
        assert data["dub"]["status"] == "ready"
        dub = data["dub"]["id"]
        public = f"{share}/dub/es/{dub}.mp4"
        assert client.get(public).status_code == 404
        click("Play dub")
        page.wait_for_function("document.querySelector('video').currentSrc.includes('/languages/es/') && !document.querySelector('video').paused")
        click("Preview step 2")
        page.wait_for_function("document.querySelector('video').currentTime > 7.6")
        page.locator("video").evaluate("v=>v.pause()")
        page.evaluate("window.scrollTo(0,0)")
        shot("dub-studio")
        click("Use original audio")
        page.wait_for_function("!document.querySelector('video').currentSrc.includes('/languages/') && document.querySelector('video').currentTime > 7.6")
        with page.expect_download() as downloaded:
            page.get_by_text("Dubbed MP4", exact=True).click()
        master = Path(folder) / "master.mp4"
        master.write_bytes(client.get(share + "/film.mp4").raise_for_status().content)
        preview = downloaded.value.path()
        assert stream_hash(preview, "v") == stream_hash(master, "v")
        assert stream_hash(preview, "a") != stream_hash(master, "a")
        page.set_viewport_size({"width": 375, "height": 812})
        page.locator(".dub-panel").scroll_into_view_if_needed()
        shot("dub-mobile")
        click("Publish with voice")
        page.get_by_role("dialog").get_by_role("button", name="Publish", exact=True).click()
        page.get_by_text("Voice published", exact=True).wait_for()
        env = {**os.environ, "PFA_HOME": folder, "PFA_API_URL": str(client.base_url).rstrip("/"), "PFA_TOKEN": "", "PFA_BRAND_ID": ""}
        subprocess.run([sys.executable, "-m", "pfa", "films", "download", info["id"], "--lang", "es", "--to", folder],
                       check=True, env=env)
        assert (Path(folder) / f"{info['slug']}.es.v1.mp4").read_bytes() == preview.read_bytes()
        assert client.get(public, headers={"Range": "bytes=3-11"}).content == preview.read_bytes()[3:12]
        page.goto(share + "?t=4")
        page.wait_for_function("video.currentTime >= 3.9")
        page.get_by_label("Language", exact=True).select_option("es")
        page.wait_for_function("video.currentTime >= 3.9 && video.currentSrc.includes('/dub/es/')")
        play()
        shot("dub-share")
        page.get_by_label("Original audio").check()
        page.wait_for_function("video.currentTime >= 3.9 && video.currentSrc.endsWith('/film.mp4')")
        expect(page.locator("h1")).to_have_text("Envía una factura")
        page.get_by_label("Original audio").uncheck()
        page.wait_for_function("video.currentTime >= 3.9 && video.currentSrc.includes('/dub/es/')")
        with page.expect_download() as released:
            page.get_by_text("MP4 · es", exact=True).click()
        assert released.value.path().read_bytes() == preview.read_bytes()
        page.goto(info["embed_url"] + "?lang=es")
        play()
        assert page.locator("video").evaluate("v=>v.currentSrc") == public
        print("Overflow repair, private preview, audio switch, lossless video copy, published seek, download and embed passed.")
        path = {"title": "Spanish billing course", "films": [info["id"]]}
        draft = client.post("/api/v1/paths", json=path).raise_for_status().json()
        resource = "/api/v1/paths/" + draft["id"]
        live = client.post(resource, json={**path, "revision": draft["revision"], "action": "publish"}).raise_for_status().json()
        check = client.get(resource + "/check?lang=es").raise_for_status().json()
        archive = resource + "/course.zip?lang=es&release=" + check["release"]
        dest = Path(folder) / "course.zip"
        dest.write_bytes(client.get(archive).raise_for_status().content)
        with ZipFile(dest) as bundle:
            assert bundle.read("lessons/01/film.mp4") == preview.read_bytes()
            bundle.extractall(folder)
        page.goto(live["url"] + "?lang=es")
        player = page.frame_locator("#player").locator("video")
        player.evaluate("v=>v.play()")
        assert player.evaluate("v=>v.currentSrc") == public
        page.goto((Path(folder) / "index.html").as_uri())
        play()
        print("Learning path, course media and offline playback passed.")
        page.goto(info["studio_url"] + "?tab=languages")
        first.fill("Crea una factura.")
        click("Save translation")
        page.get_by_text("Published · newer draft", exact=True).wait_for()
        assert client.get(public).status_code == 200
        click("Render dub")
        click("Cancel dub")
        page.get_by_text("Dub cancelled", exact=True).wait_for()
        click("Restore published text")
        page.get_by_role("dialog").get_by_role("button", name="Restore", exact=True).click()
        expect(first).to_have_value("Abre una factura.")
        click("Publish with original audio")
        page.get_by_role("dialog").get_by_role("button", name="Publish", exact=True).click()
        page.get_by_text("Translation published", exact=True).wait_for()
        assert client.get(public).status_code == 404 and client.get(archive).status_code == 409
        click("Unpublish translation")
        page.get_by_role("dialog").get_by_role("button", name="Unpublish", exact=True).click()
        page.get_by_text("Translation hidden", exact=True).wait_for()
        assert client.get(share + "/captions.vtt?lang=es").status_code == 404
        assert not errors, errors
        print("Draft isolation, cancellation, restore, withdrawal, stale archive and browser console passed.")
        browser.close()
    # Run the async MCP client after leaving Playwright's synchronous event loop.
    with TemporaryDirectory() as home:
        asyncio.run(agent_voice({**env, "PFA_HOME": home}, cut))


if __name__ == "__main__":
    origin = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8010"
    if urlsplit(origin).hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("Use a disposable loopback server.")
    with httpx.Client(base_url=origin, timeout=45, trust_env=False) as client:
        verify(client, fixture(client))
