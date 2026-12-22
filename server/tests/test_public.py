"""What anyone with a link sees: share pages, embeds, oEmbed, media, embed.js, and the agent-facing files."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from rest_framework.test import APIClient

from accounts.models import ApiToken
from films.models import DocsSection, DocsSource, Film, ViewEvent

from .conftest import as_json, bearer, film_with_take

VIDEO = bytes(range(256)) * 40  # 10 KB stand-in for film.mp4


@pytest.fixture
def film(owner) -> Film:
    """A published film with a 'rendered' video and poster on disk."""
    f = film_with_take(owner)
    v = f.published_version
    v.video.save("film.mp4", ContentFile(VIDEO), save=False)
    v.poster.save("poster.jpg", ContentFile(b"\xff\xd8\xff poster"), save=False)
    v.captions.save("captions.vtt", ContentFile(b"WEBVTT\n\n1\n00:00:03.350 --> 00:00:05.000\nEvery invoice\n"), save=False)
    v.save()
    return f


def anon() -> APIClient:
    return APIClient()


# ---------------------------------------------------------------------------- share page and embed
def test_the_share_page_plays_the_film_and_counts_the_view(film):
    resp = anon().get(f"/f/{film.slug}", HTTP_REFERER="https://news.ycombinator.test/item?id=1")
    assert resp.status_code == 200
    html = resp.content.decode()
    assert f'<source src="/f/{film.slug}/film.mp4"' in html and "<h1>Send your first invoice</h1>" in html
    assert f'og:video" content="http://testserver/f/{film.slug}/film.mp4"' in html
    assert resp["X-Robots-Tag"] == "noindex"  # unlisted
    assert resp["X-Frame-Options"] == "DENY"
    ev = ViewEvent.objects.get(film=film)
    assert (ev.kind, ev.surface, ev.referrer_host) == ("view", "share", "news.ycombinator.test")
    anon().get(f"/f/{film.slug}")
    assert Film.objects.get(pk=film.pk).views == 2


def test_public_films_may_be_indexed(film):
    Film.objects.filter(pk=film.pk).update(visibility=Film.PUBLIC)
    assert "X-Robots-Tag" not in anon().get(f"/f/{film.slug}")


def test_the_embed_can_be_framed_anywhere(film):
    resp = anon().get(f"/embed/{film.slug}?t=4")
    assert resp.status_code == 200
    assert resp["Content-Security-Policy"] == "frame-ancestors *" and "X-Frame-Options" not in resp
    assert "const start = 4.0;" in resp.content.decode()


@pytest.mark.parametrize("t,start", [("inf", "0.0"), ("-inf", "0.0"), ("nan", "0.0"), ("1e309", "0.0"), ("-5", "0.0"),
                                     ("abc", "0.0"), ("99999999", "86400.0")])
def test_a_start_time_is_always_a_number_the_player_can_read(film, t, start):
    """?t= is written into the player's script: `const start = inf;` threw and broke chapters and play counts."""
    for page in (f"/f/{film.slug}", f"/embed/{film.slug}"):
        assert f"const start = {start};" in anon().get(page, {"t": t}).content.decode()


def test_a_docs_section_embed_starts_at_its_line(owner, film):
    src = DocsSource.objects.create(brand=owner.brand, url="https://docs.acme.test/")
    sec = DocsSection.objects.create(source=src, page_url="https://docs.acme.test/quickstart", page_title="Quickstart",
                                     heading="Send", text="Click Send.", text_hash="x")
    v = film.published_version
    v.timeline["segments"][2]["docs_section"] = sec.public_id
    v.save()
    assert "const start = 6.5;" in anon().get(f"/embed/{film.slug}?s={sec.public_id}").content.decode()
    assert "const start = 0.0;" in anon().get(f"/embed/{film.slug}?s=not-a-section").content.decode()


def test_private_films_need_a_signed_in_member(owner, stranger, film):
    Film.objects.filter(pk=film.pk).update(visibility=Film.PRIVATE)
    resp = anon().get(f"/f/{film.slug}")
    assert resp.status_code == 403 and b"This video is private." in resp.content
    assert anon().get(f"/f/{film.slug}/film.mp4").status_code == 404
    outsider = APIClient()
    outsider.force_login(stranger.user)
    assert outsider.get(f"/f/{film.slug}").status_code == 403
    member = APIClient()
    member.force_login(owner.user)
    assert member.get(f"/f/{film.slug}").status_code == 200
    # Not even a member gets a private film in an embed: embeds live on public pages.
    assert member.get(f"/embed/{film.slug}").status_code == 403


def test_deleted_and_unknown_films_are_not_found(film):
    assert anon().get("/f/nosuchfilm").status_code == 404
    Film.objects.filter(pk=film.pk).update(deleted_at="2026-12-01T00:00:00Z")
    assert anon().get(f"/f/{film.slug}").status_code == 404
    assert anon().get(f"/embed/{film.slug}").status_code == 404


def test_play_and_complete_events_are_counted(owner, film):
    assert anon().post(f"/f/{film.slug}/event?k=play&s=embed").status_code == 204
    assert anon().post(f"/f/{film.slug}/event?k=complete").status_code == 204
    anon().post(f"/f/{film.slug}/event?k=bogus")
    anon().get(f"/f/{film.slug}")
    stats = as_json(owner.client().get(f"/api/v1/films/{film.public_id}/stats"))
    assert (stats["views"], stats["plays"], stats["completes"], stats["completionRate"], stats["embeds"]) == (1, 1, 1, 1.0, 0)


# ---------------------------------------------------------------------------- film files
def test_the_film_streams_with_byte_ranges(film):
    whole = anon().get(f"/f/{film.slug}/film.mp4")
    assert whole.status_code == 200 and b"".join(whole.streaming_content) == VIDEO
    assert whole["Accept-Ranges"] == "bytes" and whole["Content-Type"] == "video/mp4"
    part = anon().get(f"/f/{film.slug}/film.mp4", HTTP_RANGE="bytes=100-199")
    assert part.status_code == 206 and part.content == VIDEO[100:200]
    assert part["Content-Range"] == f"bytes 100-199/{len(VIDEO)}"
    tail = anon().get(f"/f/{film.slug}/film.mp4", HTTP_RANGE="bytes=-10")
    assert tail.content == VIDEO[-10:]
    assert anon().get(f"/f/{film.slug}/film.mp4", HTTP_RANGE=f"bytes={len(VIDEO)}-").status_code == 416
    assert anon().get(f"/f/{film.slug}/film.mp4", HTTP_IF_NONE_MATCH=whole["ETag"]).status_code == 304
    download = anon().get(f"/f/{film.slug}/film.mp4?download=1")
    assert download["Content-Disposition"] == f'attachment; filename="{film.slug}.mp4"'


def test_captions_and_posters_and_nothing_else(film):
    assert anon().get(f"/f/{film.slug}/captions.vtt")["Content-Type"] == "text/vtt"
    assert anon().get(f"/f/{film.slug}/poster.jpg")["Content-Type"] == "image/jpeg"
    assert anon().get(f"/f/{film.slug}/social.mp4").status_code == 404  # not rendered
    assert anon().get(f"/f/{film.slug}/manifest.json").status_code == 404


def test_a_film_still_rendering_shows_its_take_poster(owner):
    f = film_with_take(owner, ready=False)
    assert anon().get(f"/f/{f.slug}/poster.jpg").status_code == 200
    assert anon().get(f"/f/{f.slug}/film.mp4").status_code == 404
    assert b"still being made" in anon().get(f"/f/{f.slug}").content


def test_missing_live_artwork_never_shows_a_newer_take(owner):
    f = film_with_take(owner)
    live = f.published_version.take
    draft = f.takes.create(number=2, manifest=live.manifest)
    draft.poster.save("poster.jpg", ContentFile(b"under review"))
    response = anon().get(f"/f/{f.slug}/poster.jpg")
    assert b"".join(response.streaming_content) == live.poster.read()


def test_seeking_does_not_load_the_script_or_timeline(film, django_assert_num_queries):
    with django_assert_num_queries(1) as queries:
        response = anon().get(f"/f/{film.slug}/film.mp4", HTTP_RANGE="bytes=0-4")
    assert response.content == VIDEO[:5]
    sql = queries.captured_queries[0]["sql"]
    assert "timeline" not in sql and "transcript_text" not in sql and "guide_images" not in sql


# ---------------------------------------------------------------------------- /media (members only)
def test_media_is_for_members_of_the_films_workspace(owner, stranger, initech, film):
    path = "/media/" + film.latest_take.footage.name
    assert anon().get(path).status_code == 404
    assert owner.client().get(path).status_code == 200
    assert stranger.client().get(path).status_code == 404
    assert owner.client(ApiToken.CAPTURE, brand=initech).get(path).status_code == 404  # another brand's prompt
    assert bearer("pfa_" + "z" * 40).get(path).status_code == 404  # an unknown token is a 404, never a 500
    member = APIClient()
    member.force_login(owner.user)
    assert member.get(path).status_code == 200


def test_media_paths_cannot_climb_out_of_their_brand(owner, stranger, film, settings):
    # A stranger's own brand logo is theirs to fetch, but "brands/../films/<someone else's film>" is not.
    stranger.brand.logo.save("logo.png", ContentFile(b"\x89PNG logo"), save=True)
    assert stranger.client().get("/media/" + stranger.brand.logo.name).status_code == 200
    assert owner.client().get("/media/" + stranger.brand.logo.name).status_code == 404
    footage = film.latest_take.footage.name
    for sneaky in (f"brands/../{footage}", f"brands/%2E%2E/{footage}"):
        assert stranger.client().get("/media/" + sneaky).status_code == 404, sneaky
    outside = Path(settings.MEDIA_ROOT).parent / "secret.txt"
    outside.write_text("top secret")
    assert owner.client().get("/media/brands/../../secret.txt").status_code == 404
    os.remove(outside)


# ---------------------------------------------------------------------------- oEmbed, unfurl, embed.js
def test_oembed_describes_a_player(film):
    data = as_json(anon().get(f"/oembed?url=http://testserver/f/{film.slug}&maxwidth=640"))
    assert (data["type"], data["width"], data["height"], data["provider_name"]) == ("video", 640, 360, "product-film-ai")
    assert f'src="http://testserver/embed/{film.slug}"' in data["html"]
    assert anon().get("/oembed?url=https://youtube.test/watch").status_code == 404
    Film.objects.filter(pk=film.pk).update(visibility=Film.PRIVATE)
    assert anon().get(f"/oembed?url=http://testserver/f/{film.slug}").status_code == 404


def test_unfurl_gives_pasted_links_a_player(film):
    data = as_json(anon().get(f"/unfurl?url=http://testserver/f/{film.slug}"))
    assert data["playable"] is True and data["mp4"] == f"http://testserver/f/{film.slug}/film.mp4"
    assert anon().get("/unfurl?url=http://testserver/f/nope1234").status_code == 404


def test_embed_js_places_films_under_their_headings(owner, film):
    src = DocsSource.objects.create(brand=owner.brand, url="https://docs.acme.test/")
    sec = DocsSection.objects.create(source=src, page_url="https://docs.acme.test/quickstart/", page_title="Quickstart",
                                     heading="Send your first invoice", anchor="send", text="Click Send.", text_hash="x")
    film.docs_sections.add(sec)
    js = anon().get("/embed.js")
    assert js["Content-Type"].startswith("application/javascript") and b"data-key" in js.content
    key = owner.brand.embed_key
    out = as_json(anon().get(f"/embed/placements?key={key}&url=https://docs.acme.test/quickstart#top"))
    assert out["placements"] == [{"heading": "Send your first invoice", "anchor": "send", "section": sec.public_id,
                                  "film": film.public_id, "title": film.title,
                                  "embed": f"http://testserver/embed/{film.slug}?s={sec.public_id}"}]
    assert as_json(anon().get(f"/embed/placements?key={key}&url=https://docs.acme.test/other"))["placements"] == []
    assert anon().get("/embed/placements?key=pk_wrongwrongwrong&url=x").status_code == 404


# ---------------------------------------------------------------------------- site files
def test_health(db):
    assert as_json(anon().get("/api/v1/health")) == {"ok": True, "db": True, "cache": True, "render": "sync"}


def test_example_uses_the_bundled_offline_export_without_creating_activity(db):
    from io import BytesIO
    from zipfile import ZipFile

    c = anon()
    archive = c.get("/example/acme-guide.zip")
    assert "attachment" in archive["Content-Disposition"]
    with ZipFile(BytesIO(b"".join(archive.streaming_content))) as bundle:
        for name in ("tour.html", "index.html", "steps/1.jpg", "steps/tour-1.jpg"):
            response = c.get("/example/" + name)
            assert response.content == bundle.read(name)
            assert "default-src 'none'" in response["Content-Security-Policy"]
    for name in ("../api.md", "guide.md", "steps/58.jpg", "acme-guide.zip/../tour.html"):
        assert c.get("/example/" + name).status_code == 404
    assert not Film.objects.exists() and not ViewEvent.objects.exists()


def test_the_agent_files_carry_this_servers_address(db):
    skill = anon().get("/skill.md").content.decode()
    assert "curl -fsSL http://testserver/install.sh | bash" in skill and "{{" not in skill
    llms = anon().get("/llms.txt").content.decode()
    assert "http://testserver/skill.md" in llms and "{{" not in llms
    install = anon().get("/install.sh")
    assert install["Content-Type"].startswith("text/x-shellscript")
    assert 'API_URL="${PFA_API_URL:-http://testserver}"' in install.content.decode()


def test_install_sh_hands_out_this_servers_own_agent(db, settings, tmp_path):
    settings.PFA_DIST_DIR = tmp_path
    assert 'PKG="${PFA_PACKAGE:-product-film-ai[agent]}"' in anon().get("/install.sh").content.decode()
    wheel = tmp_path / "product_film_ai-0.1.0-py3-none-any.whl"
    wheel.write_bytes(b"PK zip")
    body = anon().get("/install.sh").content.decode()
    assert f"product-film-ai[agent] @ http://testserver/dist/{wheel.name}" in body
    assert b"".join(anon().get(f"/dist/{wheel.name}").streaming_content) == b"PK zip"
    assert anon().get("/dist/other-1.0-py3-none-any.whl").status_code == 404


def test_unknown_paths_fall_back_to_the_web_app(db):
    resp = anon().get("/studio/film_x")
    assert resp.status_code == 200 and resp["Content-Type"].startswith("text/html")


def test_searchable_transcript_only_uses_live_captions(film):
    v = film.published_version
    v.timeline["segments"][1].update(caption="Pick <one> invoice.", say="Hidden narration", url_path="/secret/internal")
    v.edits = {"cta": {"label": "Try it", "url": "https://example.org/"}}
    v.save()
    resp = anon().get(f"/f/{film.slug}")
    assert "no-store" in resp["Cache-Control"]
    assert b"Pick &lt;one&gt; invoice." in resp.content and b'href="https://example.org/"' in resp.content
    assert b"Hidden narration" not in resp.content and b"/secret/internal" not in resp.content
    txt = anon().get(f"/f/{film.slug}/transcript.txt")
    assert txt.content.startswith(b"0:03  Pick <one> invoice.\n0:06  Send it")
    assert "attachment" in txt["Content-Disposition"]
    Film.objects.filter(pk=film.pk).update(visibility=Film.PRIVATE)
    assert anon().get(f"/f/{film.slug}/transcript.txt").status_code == 404
    assert anon().post(f"/f/{film.slug}/event?k=play").status_code == 404


def test_per_page_events_are_idempotent_and_cut_specific(owner, film):
    from films.models import Version

    v = film.published_version
    v.edits = {"cta": {"label": "Try it", "url": "https://example.org/"}}
    v.save()
    anon().get(f"/embed/{film.slug}", HTTP_REFERER="https://docs.example.org/getting-started")
    key = film.view_events.get().page_key
    for kind in ("reach&beat=b2", "reach&beat=b2", "reach&beat=b7", "play", "play", "complete", "action", "action"):
        anon().post(f"/f/{film.slug}/event?page={key}&k={kind}")
    anon().post(f"/f/{film.slug}/event?page={'f' * 32}&k=reach&beat=b1")
    path = f"/api/v1/films/{film.public_id}/stats"
    s = as_json(owner.client().get(path))
    assert [s[k] for k in ("views", "embeds", "plays", "completes", "actions")] == [1] * 5
    assert s["topReferrers"] == [["docs.example.org", 1]]
    assert [b["reached"] for b in s["published"]["beats"]] == [0, 1]
    assert film.view_events.count() == 5
    film.published_version = Version.objects.create(take=v.take, number=2, status="ready", timeline=v.timeline)
    film.save()
    anon().post(f"/f/{film.slug}/event?page={key}&k=reach&beat=b1")
    s = as_json(owner.client().get(path))
    assert s["plays"] == 1 and s["published"]["plays"] == 0 and s["published"]["number"] == 2
    assert film.view_events.count() == 5


def test_media_revalidates_membership_and_streams_large_ranges(owner, film):
    resp = owner.client().get("/media/" + film.latest_take.footage.name)
    assert "private" in resp["Cache-Control"] and "Access-Control-Allow-Origin" not in resp
    video = VIDEO * 100
    film.published_version.video.save("long.mp4", ContentFile(video))
    path = f"/f/{film.slug}/film.mp4"
    part = anon().get(path, HTTP_RANGE="bytes=5-")
    assert part.streaming and part.status_code == 206 and b"".join(part.streaming_content) == video[5:]
    assert anon().get(path, HTTP_RANGE="bytes=" + "9" * 5000 + "-").status_code == 416


def test_published_identity_survives_workspace_changes(film):
    v = film.published_version
    v.timeline["identity"] = {"name": "North", "primary": "#111111", "monochrome": True}
    v.style = {"title_card": True, "opening": "result"}
    v.save()
    film.brand.name = "Other company"
    film.brand.website = "https://other.test"
    film.brand.save()
    slug = film.slug
    page = anon().get(f"/f/{slug}").content.decode()
    assert 'og:site_name" content="North"' in page and 'id="cover-play"' in page
    assert "Other company" not in page and "https://other.test" not in page
    assert 'id="cover-play"' not in anon().get(f"/f/{slug}?t=5").content.decode()
    assert "North" in anon().get(f"/f/{slug}/guide").content.decode()
    assert as_json(anon().get(f"/oembed?url=http://testserver/f/{slug}"))["author_name"] == "North"
    assert as_json(anon().get(f"/unfurl?url=http://testserver/f/{slug}"))["brand"] == "North"
