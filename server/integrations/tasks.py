"""Celery tasks: short background jobs on RabbitMQ."""

from __future__ import annotations

import logging

from celery import shared_task
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from . import brand_reader, docs_crawler, fetch

log = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=2, default_retry_delay=20)
def read_brand(self, brand_id: int) -> dict:
    from accounts.models import Brand

    brand = Brand.objects.filter(pk=brand_id).first()
    if not brand or not brand.website:
        return {"skipped": True}
    Brand.objects.filter(pk=brand_id).update(read_status="reading", read_error="")
    try:
        found = brand_reader.read_site(brand.website)
    except fetch.FetchError as exc:
        Brand.objects.filter(pk=brand_id).update(read_status="failed", read_error=str(exc)[:300])
        return {"error": str(exc)}
    except Exception as exc:  # network flake: retry, then record it
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc)
        Brand.objects.filter(pk=brand_id).update(read_status="failed", read_error=str(exc)[:300])
        return {"error": str(exc)}
    brand.refresh_from_db()
    # A colour or font set by hand stays: the website only fills in the rest.
    locked = set(brand.locked or [])
    brand.colors = {**found["colors"], **{k: v for k, v in (brand.colors or {}).items() if f"colors.{k}" in locked}}
    brand.fonts = {**found["fonts"], **{k: v for k, v in (brand.fonts or {}).items() if f"fonts.{k}" in locked}}
    if found["name"] and brand.name in ("", brand.website):
        brand.name = found["name"]
    if found["logo_png"] and not brand.logo:
        brand.logo.save(f"logo-{brand.id}.png", ContentFile(found["logo_png"]), save=False)
    brand.read_status = "done"
    brand.save()
    return {"colors": found["colors"], "fonts": found["fonts"], "logo": bool(found["logo_png"])}


@shared_task(bind=True, max_retries=1, default_retry_delay=30)
def crawl_docs(self, source_id: int) -> dict:
    from films.models import DocsSection, DocsSource

    src = DocsSource.objects.filter(pk=source_id).first()
    if not src:
        return {"skipped": True}
    DocsSource.objects.filter(pk=source_id).update(status="reading", error="")
    try:
        result = docs_crawler.crawl_site(src.url)
    except fetch.FetchError as exc:
        DocsSource.objects.filter(pk=source_id).update(status="failed", error=str(exc)[:300])
        return {"error": str(exc)}
    sections = result.sections
    if not sections:
        DocsSource.objects.filter(pk=source_id).update(
            status="failed", error="No pages with headings were found at this address (is it the docs' home page?)."
        )
        return {"sections": 0}
    now = timezone.now()
    changed = 0
    stale_films: dict[int, list[str]] = {}
    page_index: dict[str, int] = {}
    for sec in sections:  # the docs' own order: the order pages were discovered in
        page_index.setdefault(sec.page_url, len(page_index))
    with transaction.atomic():
        # A disconnect may have finished during the network fetch. Claim the source before
        # reading any sections (a write lock works on SQLite as well as PostgreSQL).
        source = DocsSource.objects.filter(pk=source_id, public_id=src.public_id)
        if not source.update(status="reading"):
            return {"skipped": True}
        if src.platform in ("", "website") and result.platform != "website":
            source.update(platform=result.platform)
        existing = {(s.page_url, s.anchor or s.heading): s for s in DocsSection.objects.filter(source=src)}
        seen = set()
        for sec in sections:
            key = (sec.page_url, sec.anchor or sec.heading)
            if key in seen:
                continue
            seen.add(key)
            row = existing.get(key)
            if row is None:
                DocsSection.objects.create(
                    source=src, page_url=sec.page_url, page_title=sec.page_title, heading=sec.heading, anchor=sec.anchor,
                    text=sec.text, text_hash=sec.text_hash, shows_action=sec.shows_action, order=sec.order,
                    page_index=page_index[sec.page_url], changed_at=now,
                )
            elif row.text_hash != sec.text_hash or row.removed:
                row.previous_text = row.text
                row.text, row.text_hash = sec.text, sec.text_hash
                row.shows_action = sec.shows_action
                row.changed_at = now
                row.removed = False
                row.order = sec.order
                row.page_index = page_index[sec.page_url]
                row.save()
                changed += 1
                # A film whose section changed may be out of date.
                for film in row.films.filter(deleted_at__isnull=True):
                    film.stale = True
                    film.stale_reasons = ((film.stale_reasons or []) + [
                        {"type": "docs", "section": row.public_id, "heading": row.heading, "at": now.isoformat()}
                    ])[-50:]
                    film.save(update_fields=["stale", "stale_reasons"])
                    stale_films.setdefault(film.id, []).append(row.heading)
            elif row.order != sec.order or row.page_index != page_index[sec.page_url]:
                row.order, row.page_index = sec.order, page_index[sec.page_url]
                row.save(update_fields=["order", "page_index"])
        for key, row in existing.items():
            if key not in seen and not row.removed:
                row.removed = True
                row.save(update_fields=["removed"])
        pages = len(page_index)
        DocsSource.objects.filter(pk=source_id).update(status="done", pages_read=pages, last_read_at=now)
    # Auto-refresh: a runner records a new take of each film whose docs changed (when the brand turned it on).
    from films.models import Film
    from films.services import maybe_auto_refresh

    for film in Film.objects.filter(pk__in=list(stale_films)).select_related("brand"):
        maybe_auto_refresh(film, "the docs changed under " + ", ".join(f'"{h}"' for h in stale_films[film.id][:3]))
    return {"sections": len(sections), "changed": changed}


@shared_task
def refresh_docs(limit: int = 25) -> int:
    """Read connected docs sites again once their last read is PFA_DOCS_REFRESH_HOURS old (24 by default).

    A docs change is only seen when the docs are read: without this, a changed section flagged its
    films (and auto-refresh re-recorded them) only after someone pressed Read again. A read still in
    progress is left alone, unless it has been stuck for twice the interval.
    """
    from datetime import timedelta

    from django.db.models import Q
    from django.db.models.functions import Coalesce

    from films.models import DocsSource

    from .queue import enqueue

    hours = settings.PFA_DOCS_REFRESH_HOURS
    if hours <= 0:
        return 0
    now = timezone.now()
    ids = list(
        DocsSource.objects.annotate(last=Coalesce("last_read_at", "created_at"))
        .filter(Q(status__in=("done", "failed"), last__lt=now - timedelta(hours=hours)) | Q(last__lt=now - timedelta(hours=2 * hours)))
        .order_by("last").values_list("pk", flat=True)[:limit]
    )
    DocsSource.objects.filter(pk__in=ids).update(status="queued")
    for pk in ids:
        enqueue(crawl_docs, pk)
    return len(ids)


@shared_task
def expire_runner_jobs() -> int:
    from films.services import expire_jobs

    return expire_jobs()


@shared_task
def notify_film_ready(version_id: int) -> None:
    from films.models import Version

    v = Version.objects.select_related("take__film__brand").filter(pk=version_id).first()
    if not v:
        return
    film = v.take.film
    url = film.brand.notify_webhook_url
    if not url:
        return
    text = (
        f"*{film.title}* is ready: {film.share_url}"
        if not v.awaiting_publish
        else f"A new take of *{film.title}* is ready to review: {film.studio_url}"
    )
    try:
        fetch.post_json(url, {"text": text, "film": film.public_id, "shareUrl": film.share_url, "studioUrl": film.studio_url,
                              "awaitingPublish": v.awaiting_publish, "duration": v.duration})
    except Exception as exc:
        log.warning("notify webhook failed: %s", exc)


@shared_task
def dispatch_due_posts() -> int:
    """Send scheduled posts whose time has come to the brand's post webhook."""
    from films.models import Post

    n = 0
    due = Post.objects.select_related("film__brand", "film__published_version").filter(status=Post.SCHEDULED, scheduled_at__lte=timezone.now())[:50]
    for p in due:
        brand = p.film.brand
        if not brand.post_webhook_url:
            p.status, p.error = Post.FAILED, "No post webhook is set for this brand (Brand & look > Integrations)."
            p.save(update_fields=["status", "error"])
            continue
        v = p.film.published_version
        payload = {
            "platform": p.platform, "account": p.account, "text": p.text, "film": p.film.public_id,
            "shareUrl": p.film.share_url,
            "clipUrl": f"{settings.PFA_PUBLIC_URL}/f/{p.film.slug}/social.mp4" if v and v.social_clip else None,
            "posterUrl": f"{settings.PFA_PUBLIC_URL}/f/{p.film.slug}/poster.jpg",
        }
        try:
            code = fetch.post_json(brand.post_webhook_url, payload)
            ok = 200 <= code < 300
            p.status = Post.SENT if ok else Post.FAILED
            p.error = "" if ok else f"Webhook answered {code}"
            p.sent_at = timezone.now() if ok else None
        except Exception as exc:
            p.status, p.error = Post.FAILED, str(exc)[:300]
        p.save(update_fields=["status", "error", "sent_at"])
        n += 1
    return n


@shared_task
def purge_trash() -> int:
    """Delete films that sat in the trash for 30 days, with every file they had.

    Takes, renders and booth recordings all live under ``films/<film id>/`` in the media root, so the
    whole folder goes (deleting the take files alone left the rendered films on disk).
    """
    import shutil
    from pathlib import Path

    from films.models import Film
    from films.services import purge_cutoff

    n = 0
    for f in Film.objects.filter(deleted_at__lt=purge_cutoff()):
        folder = Path(settings.MEDIA_ROOT) / "films" / f.public_id
        f.delete()
        shutil.rmtree(folder, ignore_errors=True)
        n += 1
    return n


@shared_task
def expire_stale_requests() -> int:
    from datetime import timedelta

    from accounts.models import AgentSignupRequest, DeviceAuthorization

    now = timezone.now()
    a = AgentSignupRequest.objects.filter(status="pending", expires_at__lt=now).update(status="expired")
    b = DeviceAuthorization.objects.filter(status="pending", expires_at__lt=now).update(status="expired")
    DeviceAuthorization.objects.filter(created_at__lt=now - timedelta(days=2)).delete()
    return a + b


@shared_task(ignore_result=True)
def dub_translation(track_id: int, dub_id: str):
    from films.dubs import run

    run(track_id, dub_id)
