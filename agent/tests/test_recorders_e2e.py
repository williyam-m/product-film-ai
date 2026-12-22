"""Real takes, start to review: a shell in a pty, and a web page in headless Chromium."""

from __future__ import annotations

import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from pfa.check import chromium_available
from pfa.session import SessionError, SessionManager

from .conftest import fake

pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")]


async def test_terminal_take_reviews_clean_and_signs_its_manifest(repo: Path):
    sm = SessionManager()
    sess, warnings = await sm.start({"kind": "terminal", "title": "Greet from the CLI", "repoDir": str(repo),
                                     "terminal": {"cwd": str(repo), "title": "acme"}, "watchPaths": ["cli/"]})
    try:
        assert any("film_check did not run" in w for w in warnings)
        rb, notes = await sm.beat({"say": "Run the greeting and it answers right away.",
                                   "do": [{"action": "run", "value": "echo hello-from-pfa"}],
                                   "focus": {"match": "hello-from-pfa"}, "payoff": True})
        assert rb.beat.footage_duration > 0.5
        assert rb.beat.focus is not None  # the regex was found on screen
        assert "hello-from-pfa" in rb.beat.screen_text
        assert rb.beat.steps[0].action == "run" and rb.beat.steps[0].keystrokes

        with pytest.raises(SessionError, match="secret"):
            await sm.beat({"say": "The key is " + fake("AKIA", "ABCDEFGHIJKLMNOP")})

        review = await sm.review()
        assert review["blocking"] == [] and len(review["code"]) == 12
        m = review["manifest"]
        assert (m.kind, m.frame) == ("terminal", "terminal")
        assert m.confirmation_code == m.compute_confirmation_code()
        assert m.watch_paths == ["cli/"]
        assert review["changed_files"] == []  # the review folder in .pfa is not a repo change
        folder = Path(review["dir"])
        assert {"footage.mp4", "poster.jpg", "manifest.json", "index.html"} <= {p.name for p in folder.iterdir()}
        assert m.footage_sha256 and (folder / "footage.mp4").stat().st_size > 1000
    finally:
        out = await sm.finish()
    assert out["closed"] and out["repo_changes"] == []


async def test_a_secret_on_screen_blocks_the_upload(repo: Path):
    sm = SessionManager()
    await sm.start({"kind": "terminal", "title": "Leaky", "repoDir": str(repo), "terminal": {"cwd": str(repo)}})
    try:
        key = fake("AKIA", "QRSTUVWXYZ234567")
        await sm.beat({"say": "Print the settings.", "do": [{"action": "run", "value": "echo " + key}]})
        review = await sm.review()
        assert review["code"] == "" and review["blocking"]
        assert review["findings"][0]["kind"] == "aws_access_key"
        assert key not in str(review["findings"])
    finally:
        await sm.finish()


PAGE = """<!doctype html><html><head><title>Acme</title></head><body style="font-family:sans-serif">
<h1>Invoices</h1><button id="send">Send invoice</button><p id="out" role="status"></p>
<script>
document.getElementById('send').onclick = async () => {
  try { await fetch('https://analytics.acme-cloud.example/collect', {method: 'POST', body: 'x'}); } catch (e) {}
  document.getElementById('out').textContent = 'Sent to Northwind';
};
</script></body></html>"""


@pytest.fixture
def site(tmp_path: Path):
    root = tmp_path / "site"
    root.mkdir()
    (root / "index.html").write_text(PAGE)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.mark.skipif(not chromium_available(), reason="needs Playwright Chromium (pfa install-browser)")
async def test_web_take_blocks_outbound_writes(repo: Path, site: str):
    sm = SessionManager()
    await sm.start({"kind": "web", "title": "Send an invoice", "repoDir": str(repo),
                    "web": {"appUrl": site, "displayHost": "app.acme.test"}})
    try:
        rb, _ = await sm.beat({"say": "Send it, and Northwind hears about it at once.", "payoff": True,
                               "do": [{"action": "click", "target": {"role": "button", "name": "Send invoice"}}],
                               "focus": {"role": "status"}})
        step = rb.beat.steps[0]
        assert step.action == "click" and step.box is not None and step.t_act is not None
        assert "Sent to Northwind" in rb.beat.screen_text
        review = await sm.review()
        m = review["manifest"]
        assert review["blocking"] == []
        assert m.guard.blocked == 1 and m.guard.hosts == ["analytics.acme-cloud.example"]
        assert m.display_host == "app.acme.test" and m.frame == "browser"
    finally:
        await sm.finish()


STYLED = """<!doctype html><html><head><title>Acme</title><style>
@font-face { font-family: 'Brand Mono'; src: url(/mono.ttf); }
:root { --brand: #4f46e5; }
body { margin: 0; background: #f9fafb; color: #111827; font-family: 'Brand Mono', sans-serif; }
main { padding: 20px; }
h1 { font-weight: 700; }
button.primary { background: var(--brand); color: #fff; border: 0; border-radius: 8px; padding: 10px 18px; }
a { color: #e8590c; }
</style></head><body><main><h1>Invoices</h1><button class="primary">New invoice</button>
<a href="#">Help</a></main><script>document.fonts.load('16px "Brand Mono"');</script></body></html>"""


@pytest.fixture
def styled_site(tmp_path: Path):
    root = tmp_path / "styled"
    root.mkdir()
    (root / "index.html").write_text(STYLED)
    (root / "mono.ttf").write_bytes((Path(__file__).parents[1] / "pfa" / "assets" / "JetBrainsMono-Regular.ttf").read_bytes())
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.mark.skipif(not chromium_available(), reason="needs Playwright Chromium (pfa install-browser)")
async def test_a_web_take_learns_the_products_look(repo: Path, styled_site: str):
    sm = SessionManager()
    await sm.start({"kind": "web", "title": "New invoice", "repoDir": str(repo), "web": {"appUrl": styled_site}})
    try:
        await sm.beat({"say": "Start a new invoice from here.", "payoff": True,
                       "do": [{"action": "click", "target": {"role": "button", "name": "New invoice"}}]})
        look = (await sm.review())["manifest"].look
        assert look is not None
        assert (look.primary, look.accent, look.background, look.text) == ("#4f46e5", "#e8590c", "#f9fafb", "#111827")
        assert look.heading_font == "Brand Mono" and look.body_font == "Brand Mono"
        assert look.heading_weight == 700 and look.radius == 8
    finally:
        await sm.finish()


async def test_a_terminal_take_has_no_look(repo: Path):
    sm = SessionManager()
    sess, _ = await sm.start({"kind": "terminal", "title": "CLI", "repoDir": str(repo), "terminal": {"cwd": str(repo)}})
    try:
        assert sess.look == {}
    finally:
        await sm.finish()


async def test_electron_take_captures_a_local_task_with_a_scratch_profile(repo: Path):
    from pfa.check import electron_binary

    app = Path(__file__).resolve().parents[2] / "examples" / "acme-desktop"
    if not electron_binary(app):
        pytest.skip("needs the example Electron app (npm ci in examples/acme-desktop)")
    sm = SessionManager()
    try:
        await sm.start({"kind": "electron", "title": "Plan your day", "repoDir": str(repo),
                        "electron": {"appDir": str(app), "waitFor": {"label": "New task"}}})
        beat, _ = await sm.beat({"say": "Create a task for today.", "do": [
            {"action": "type", "target": {"label": "New task"}, "value": "Send the demo"},
            {"action": "click", "target": {"role": "button", "name": "Add task"}},
        ]})
        assert "Send the demo" in beat.beat.screen_text
        await sm.beat({"say": "Mark it done to update your progress.", "payoff": True, "do": [
            {"action": "click", "target": {"role": "checkbox", "name": "Send the demo"}},
        ]})
        review = await sm.review()
        assert review["code"] and not review["blocking"]
        assert review["manifest"].kind == "electron" and review["manifest"].frame == "window"
    finally:
        await sm.finish()


@pytest.mark.skipif(not chromium_available(), reason="needs Chromium")
async def test_neutral_primary_actions_are_brand_evidence():
    from playwright.async_api import async_playwright

    from pfa.recorder.web import LOOK_SCRIPT

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        try:
            for ink, paper in [("#111111", "#ffffff"), ("#fafafa", "#000000")]:
                for tag in ("button", "a"):
                    await page.set_content(f'<main style="background:{paper};color:{ink}">'
                                           f'<{tag} href="#go" style="background:{ink};color:{paper}">Send</{tag}>'
                                           '<a href="#help">Help</a></main>')
                    look = await page.evaluate(LOOK_SCRIPT)
                    assert look["primary"] == ink and look["accent"] is None
        finally:
            await browser.close()
