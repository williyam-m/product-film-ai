"""Docs films (crawl, plan, embeds), the brand's look, launch posts and the jobs Celery runs."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from django.core import mail
from django.core.files.base import ContentFile
from django.utils import timezone

from accounts.models import ApiToken
from films.models import DocsSection, DocsSource, Film, Post
from integrations import docs_crawler, fetch, tasks
from integrations.brand_reader import pick_colors, pick_fonts

from .conftest import as_json, film_with_take

DOCS = "https://docs.acme.test/"

QUICKSTART = """<html><head><title>Quickstart · Acme Docs</title>{head}</head><body>
<nav>Home Pricing</nav>
<main>
<h1>Quickstart</h1><p>Acme sends invoices for you.</p>
<h2 id="send-your-first-invoice">Send your first invoice</h2>
<ol><li>Click New invoice on the Invoices page.</li><li>Select a customer and type a line item.</li>
<li>Press Send. Your customer gets a payment link by email.</li></ol>
<h2>Pricing</h2><p>Acme is free for your first 5 invoices every month, then a small fee per invoice.</p>
</main></body></html>"""


def _respond(pages: dict[str, str]):
    """A stand-in for integrations.fetch.get that serves ``pages`` and 404s everything else."""

    def get(url, timeout=15.0, max_redirects=5):
        req = httpx.Request("GET", url)
        if url in pages:
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=pages[url], request=req)
        return httpx.Response(404, text="not found", request=req)

    return get


# ---------------------------------------------------------------------------- the crawler (no network)
def test_sections_split_at_headings_and_know_which_show_an_action():
    secs = docs_crawler.split_sections(DOCS, QUICKSTART.format(head=""))
    assert [s.heading for s in secs] == ["Quickstart", "Send your first invoice", "Pricing"]
    send = secs[1]
    assert send.anchor == "send-your-first-invoice" and send.page_title == "Quickstart · Acme Docs"
    assert send.text.startswith("- Click New invoice") and send.shows_action
    assert not secs[2].shows_action and "Home Pricing" not in send.text  # nav is not content


@pytest.mark.parametrize("head,body,platform", [
    ('<meta name="generator" content="Docusaurus v3.5.2">', "", "docusaurus"),
    ('<meta name="generator" content="GitBook (11.2)">', "", "gitbook"),
    ('<link rel="stylesheet" href="https://mintlify.s3.us-west-1.amazonaws.com/acme/style.css">', "", "mintlify"),
    ("", '<div id="__docusaurus"></div>', "docusaurus"),
    ("", "<p>Hand-written docs.</p>", "website"),
])
def test_the_docs_platform_is_read_from_the_site(head, body, platform):
    assert docs_crawler.detect_platform(f"<html><head>{head}</head><body>{body}</body></html>") == platform


def test_a_crawl_follows_links_inside_the_docs_only(monkeypatch):
    pages = {
        DOCS: '<html><body><main><h1>Acme docs</h1><p>Start with the guides.</p><a href="/guides/send">Send</a>'
              '<a href="https://elsewhere.test/x">x</a><a href="/logo.png">logo</a></main></body></html>',
        "https://docs.acme.test/guides/send": QUICKSTART.format(head='<meta name="generator" content="Docusaurus">'),
    }
    monkeypatch.setattr(fetch, "get", _respond(pages))
    result = docs_crawler.crawl_site(DOCS)
    assert {s.page_url for s in result.sections} == set(pages)
    assert result.platform == "website"  # read from the first page


# ---------------------------------------------------------------------------- crawl task: sections, changes, staleness
def _source(owner) -> DocsSource:
    return DocsSource.objects.create(brand=owner.brand, url=DOCS)


def test_crawling_docs_stores_sections_and_detects_the_platform(owner, monkeypatch):
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head='<meta name="generator" content="Mintlify">')}))
    assert tasks.crawl_docs(src.id) == {"sections": 3, "changed": 0}
    src.refresh_from_db()
    assert (src.status, src.pages_read, src.platform) == ("done", 1, "mintlify")
    assert DocsSection.objects.filter(source=src, shows_action=True).count() == 1


def test_disconnect_while_crawl_in_flight_discards_results(owner, monkeypatch):
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="")}))
    crawl = docs_crawler.crawl_site

    def disconnect(url):
        result = crawl(url)
        assert result.sections
        src.delete()
        return result

    monkeypatch.setattr(docs_crawler, "crawl_site", disconnect)
    assert tasks.crawl_docs(src.id) == {"skipped": True}
    assert not DocsSource.objects.filter(brand=owner.brand).exists()
    assert not DocsSection.objects.filter(source__brand=owner.brand).exists()


def test_docs_with_no_sections_fail_with_a_reason(owner, monkeypatch):
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({}))
    tasks.crawl_docs(src.id)
    src.refresh_from_db()
    assert src.status == "failed" and "No pages with headings" in src.error


def test_changed_docs_flag_their_films(owner, monkeypatch):
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="")}))
    tasks.crawl_docs(src.id)
    send = DocsSection.objects.get(heading="Send your first invoice")
    film = film_with_take(owner, docs_section_ids=[send.public_id])
    changed = QUICKSTART.format(head="").replace("Press Send.", "Press Send now.")
    monkeypatch.setattr(fetch, "get", _respond({DOCS: changed}))
    assert tasks.crawl_docs(src.id)["changed"] == 1
    film.refresh_from_db()
    send.refresh_from_db()
    assert film.stale and film.stale_reasons[-1]["type"] == "docs"
    assert "Press Send." in send.previous_text and "Press Send now." in send.text


def test_docs_are_read_again_every_day_so_changes_flag_their_films(owner, monkeypatch, settings):
    """A docs change is only seen when the docs are read: films went stale only after someone pressed Read again."""
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="")}))
    tasks.crawl_docs(src.id)
    send = DocsSection.objects.get(heading="Send your first invoice")
    film = film_with_take(owner, docs_section_ids=[send.public_id])
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="").replace("Press Send.", "Press Send now.")}))
    assert tasks.refresh_docs() == 0  # read just now: not due yet
    DocsSource.objects.filter(pk=src.pk).update(last_read_at=timezone.now() - timedelta(hours=25))
    assert tasks.refresh_docs() == 1
    film.refresh_from_db()
    src.refresh_from_db()
    assert film.stale and film.stale_reasons[-1]["type"] == "docs"
    assert src.status == "done" and timezone.now() - src.last_read_at < timedelta(minutes=1)
    settings.PFA_DOCS_REFRESH_HOURS = 0
    DocsSource.objects.filter(pk=src.pk).update(last_read_at=timezone.now() - timedelta(days=9))
    assert tasks.refresh_docs() == 0  # turned off


def test_a_docs_read_in_progress_is_not_started_twice(owner, monkeypatch):
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="")}))
    DocsSource.objects.filter(pk=src.pk).update(status="reading", last_read_at=timezone.now() - timedelta(hours=30))
    assert tasks.refresh_docs() == 0  # someone pressed Read again and that read is still going
    DocsSource.objects.filter(pk=src.pk).update(last_read_at=timezone.now() - timedelta(hours=49))
    assert tasks.refresh_docs() == 1  # stuck for two days: read again
    src.refresh_from_db()
    assert src.status == "done"


def test_sections_gone_from_the_docs_are_marked_removed(owner, monkeypatch):
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="")}))
    tasks.crawl_docs(src.id)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="").split("<h2>Pricing")[0]}))
    tasks.crawl_docs(src.id)
    assert DocsSection.objects.get(heading="Pricing").removed


# ---------------------------------------------------------------------------- docs API: plan, sections, embeds
@pytest.fixture
def docs(owner, monkeypatch) -> DocsSource:
    src = _source(owner)
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="")}))
    tasks.crawl_docs(src.id)
    return src


def test_connecting_docs_reads_them_in_the_background(owner, monkeypatch):
    monkeypatch.setattr(fetch, "get", _respond({DOCS: QUICKSTART.format(head="")}))
    c = owner.client()
    assert c.post("/api/v1/docs/sources", {"url": "docs.acme.test"}, format="json").status_code == 400
    assert c.post("/api/v1/docs/sources", {"url": DOCS, "platform": "wordpress"}, format="json").status_code == 400
    resp = c.post("/api/v1/docs/sources", {"url": DOCS}, format="json")
    assert resp.status_code == 201
    listed = as_json(c.get("/api/v1/docs/sources"))
    assert listed[0]["status"] == "done" and listed[0]["sections"] == {"total": 3, "show_action": 1, "with_film": 0}


def test_the_docs_plan_lists_films_to_record_and_then_retakes(owner, docs):
    agent = owner.client(ApiToken.CAPTURE)
    todo = as_json(agent.get("/api/v1/docs/todo"))
    assert todo["counts"]["no_video"] == 1 and todo["reading"] is False
    item = todo["toRecord"][0]
    send = DocsSection.objects.get(heading="Send your first invoice")
    assert item["kind"] == "new" and item["start"] == {"title": "Quickstart · Acme Docs", "docsSectionIds": [send.public_id]}
    film = film_with_take(owner, docs_section_ids=[send.public_id])
    assert as_json(agent.get("/api/v1/docs/todo"))["counts"]["covered"] == 1
    DocsSection.objects.filter(pk=send.pk).update(changed_at=timezone.now() + timedelta(minutes=1))
    retake = as_json(agent.get("/api/v1/docs/todo"))["toRecord"][0]
    assert retake["kind"] == "retake" and retake["start"]["filmId"] == film.public_id


def test_a_person_overrides_whether_a_section_needs_a_film(owner, viewer, docs):
    pricing = DocsSection.objects.get(heading="Pricing")
    path = f"/api/v1/docs/sections/{pricing.public_id}"
    assert owner.client(ApiToken.CAPTURE).patch(path, {"shows_action": True}, format="json").status_code == 403
    assert viewer.client().patch(path, {"shows_action": True}, format="json").status_code == 403
    assert owner.client().patch(path, {"shows_action": "yes"}, format="json").status_code == 400
    assert as_json(owner.client().patch(path, {"shows_action": True}, format="json"))["overridden"] is True
    rows = {s["heading"]: s for s in as_json(owner.client().get("/api/v1/docs/sections"))}
    assert rows["Pricing"]["state"] == "no_video" and rows["Pricing"]["detected"] is False
    assert as_json(owner.client().get("/api/v1/docs/todo"))["counts"]["no_video"] == 2
    assert as_json(owner.client().patch(path, {"shows_action": None}, format="json"))["overridden"] is False


def test_embeds_come_in_the_docs_own_form_and_skip_private_films(owner, docs):
    send = DocsSection.objects.get(heading="Send your first invoice")
    film = film_with_take(owner, docs_section_ids=[send.public_id])
    c = owner.client()
    page = as_json(c.get("/api/v1/docs/embeds"))["pages"][0]
    embed = page["embeds"][0]
    assert page["page"] == DOCS and embed["format"] == "html"  # a plain website gets HTML
    assert embed["snippet"].startswith(f'<iframe src="http://testserver/embed/{film.slug}?s={send.public_id}"')
    DocsSource.objects.filter(pk=docs.pk).update(platform="docusaurus")
    mdx = as_json(c.get("/api/v1/docs/embeds"))["pages"][0]["embeds"][0]
    assert mdx["format"] == "mdx" and 'aspectRatio: "16 / 9"' in mdx["snippet"]
    # ?format= is the embed form (DRF must not take it as a renderer switch and answer 404).
    assert as_json(c.get("/api/v1/docs/embeds?format=gitbook"))["pages"][0]["embeds"][0]["snippet"].startswith("{% embed")
    assert as_json(c.get("/api/v1/docs/embeds?format=html"))["format"] == "html"
    resp = c.get("/api/v1/docs/embeds?format=pdf")
    assert resp.status_code == 400 and "mdx" in as_json(resp)["format"]
    Film.objects.filter(pk=film.pk).update(visibility=Film.PRIVATE)
    out = as_json(c.get("/api/v1/docs/embeds"))
    assert out["pages"] == [] and out["private"] == [film.public_id]
    assert f'data-key="{owner.brand.embed_key}"' in out["script"]


# ---------------------------------------------------------------------------- brand look
def test_colours_and_fonts_are_read_from_a_sites_css():
    css = """body { color: #16140f; background: #fafaf7; font-family: "DM Sans", sans-serif; }
             h1 { font-family: 'Fraunces', serif; } .btn { background: #2f6fed; } .btn:hover { background: #2f6fed; }
             a { color: #e8590c; }"""
    colors = pick_colors(css)
    assert colors["primary"] == "#2f6fed" and colors["text"] == "#16140f" and colors["background"] == "#fafaf7"
    assert pick_colors(css, "#123456")["primary"] == "#123456"  # the theme-color meta wins
    assert pick_fonts(css) == {"heading": "DM Sans", "body": "Fraunces"}


def test_a_brands_look_is_validated(owner, viewer):
    path = f"/api/v1/brands/{owner.brand.id}"
    c = owner.client()
    assert c.patch(path, {"colors": {"primary": "orange"}}, format="json").status_code == 400
    assert c.patch(path, {"style": {"music": "metal"}}, format="json").status_code == 400
    assert c.patch(path, {"style": {"sparkles": True}}, format="json").status_code == 400
    data = as_json(c.patch(path, {"colors": {"primary": "#2f6fed"}, "style": {"music": "upbeat"}}, format="json"))
    assert data["colors"]["primary"] == "#2f6fed"
    assert data["style"]["music"] == "upbeat" and data["style"]["voice"] == "en-US-AndrewNeural"  # merged, not replaced
    assert viewer.client().patch(path, {"name": "Mine"}, format="json").status_code == 403
    assert c.delete(path).status_code == 400  # a workspace keeps one brand


def test_reading_a_brand_needs_its_website(owner):
    resp = owner.client().post(f"/api/v1/brands/{owner.brand.id}/read")
    assert resp.status_code == 400 and "website" in as_json(resp)


# ---------------------------------------------------------------------------- launch posts
def test_agents_draft_posts_and_people_schedule_them(owner, viewer):
    film = film_with_take(owner)
    agent = owner.client(ApiToken.CAPTURE)
    postable = as_json(agent.get("/api/v1/posts/postable"))
    assert postable["films"][0]["lines"] == ["Every invoice you send lives here.", "Send it, and Northwind gets a payment link."]
    too_long = {"film": film.public_id, "platform": "x", "text": "x" * 281}
    assert agent.post("/api/v1/posts", {"posts": [too_long]}, format="json").status_code == 400
    soon = (timezone.now() + timedelta(hours=1)).isoformat()
    post = {"film": film.public_id, "platform": "x", "text": "Invoices in 30 seconds.", "scheduled_at": soon}
    assert agent.post("/api/v1/posts", {"posts": [post], "schedule": True}, format="json").status_code == 403
    resp = agent.post("/api/v1/posts", {"posts": [post], "agent": "claude-code"}, format="json")
    assert resp.status_code == 201
    draft = as_json(resp)["posts"][0]
    assert (draft["status"], draft["written_by"]) == ("draft", "claude-code")
    assert viewer.client().post("/api/v1/posts", {"posts": [post]}, format="json").status_code == 403
    path = f"/api/v1/posts/{draft['id']}"
    assert agent.patch(path, {"status": "scheduled"}, format="json").status_code == 403
    assert as_json(owner.client().patch(path, {"status": "scheduled"}, format="json"))["status"] == "scheduled"


def test_a_batch_of_posts_saves_all_or_nothing(owner):
    film = film_with_take(owner)
    good = {"film": film.public_id, "platform": "x", "text": "Out now."}
    too_long = {"film": film.public_id, "platform": "x", "text": "x" * 281}
    resp = owner.client().post("/api/v1/posts", {"posts": [good, too_long]}, format="json")
    assert resp.status_code == 400 and not Post.objects.exists()
    assert owner.client().post("/api/v1/posts", {"posts": ["not a post"]}, format="json").status_code == 400
    assert owner.client().post("/api/v1/posts", {"posts": [good, good]}, format="json").status_code == 201
    assert Post.objects.count() == 2


def test_due_posts_go_to_the_brands_webhook(owner, monkeypatch):
    film = film_with_take(owner)
    due = Post.objects.create(film=film, platform="linkedin", text="Out now.", status=Post.SCHEDULED,
                              scheduled_at=timezone.now() - timedelta(minutes=1))
    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(fetch, "post_json", lambda url, payload, timeout=10.0: sent.append((url, payload)) or 200)
    assert tasks.dispatch_due_posts() == 0  # nothing went out...
    due.refresh_from_db()
    assert due.status == Post.FAILED and "No post webhook" in due.error  # ...and the post says why
    owner.brand.post_webhook_url = "https://hooks.zapier.test/catch/1"
    owner.brand.save()
    due.status = Post.SCHEDULED
    due.save()
    assert tasks.dispatch_due_posts() == 1
    due.refresh_from_db()
    assert due.status == Post.SENT and sent[0][0] == "https://hooks.zapier.test/catch/1"
    assert sent[0][1]["shareUrl"] == film.share_url and sent[0][1]["platform"] == "linkedin"


# ---------------------------------------------------------------------------- background jobs
def test_a_ready_film_pings_the_brands_webhook(owner, monkeypatch):
    film = film_with_take(owner)
    sent = []
    monkeypatch.setattr(fetch, "post_json", lambda url, payload, timeout=10.0: sent.append(payload) or 200)
    tasks.notify_film_ready(film.published_version_id)
    assert sent == []  # no webhook set
    owner.brand.notify_webhook_url = "https://hooks.slack.test/x"
    owner.brand.save()
    tasks.notify_film_ready(film.published_version_id)
    assert sent[0]["text"] == f"*{film.title}* is ready: {film.share_url}"


def test_the_trash_empties_after_thirty_days_with_every_file(owner, settings):
    old = film_with_take(owner)
    v = old.published_version
    v.video.save("film.mp4", ContentFile(b"rendered film"), save=True)
    folder = Path(settings.MEDIA_ROOT) / "films" / old.public_id
    assert (folder / "takes").is_dir() and Path(v.video.path).exists()
    recent = film_with_take(owner, title="Recent")
    Film.objects.filter(pk=old.pk).update(deleted_at=timezone.now() - timedelta(days=31))
    Film.objects.filter(pk=recent.pk).update(deleted_at=timezone.now() - timedelta(days=29))
    assert tasks.purge_trash() == 1
    assert not Film.objects.filter(pk=old.pk).exists()
    assert not folder.exists()  # the render and the take, not only the database rows
    assert Film.objects.filter(pk=recent.pk).exists()


def test_outbound_fetches_refuse_private_addresses(settings):
    settings.PFA_ALLOW_PRIVATE_FETCH = False
    for url in ("http://127.0.0.1:8010/", "http://169.254.169.254/latest/meta-data/", "file:///etc/passwd"):
        with pytest.raises(fetch.FetchError):
            fetch.get(url)
    assert not mail.outbox
