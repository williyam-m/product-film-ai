"""Preview downstream changes before replacing a live film."""

from __future__ import annotations

import hashlib
import json

from django.db import connection
from rest_framework.exceptions import APIException

from . import dubs, guides, languages
from .models import Film, LanguageTrack, LearningPath, Version


class ReviewChanged(APIException):
    status_code = 409
    default_detail = "The publication impact changed. Review it again before publishing."
    default_code = "review_changed"


def _paths(film):
    if film.visibility == Film.PRIVATE:
        return []
    qs = LearningPath.objects.filter(brand_id=film.brand_id, published__isnull=False)
    if connection.features.supports_json_field_contains:
        qs = qs.filter(published__films__contains=[film.public_id])
    else:
        qs = qs.filter(published__films__icontains=film.public_id)
    result = []
    for key, data in qs.order_by("pk").values_list("public_id", "published").iterator():
        if film.public_id in data["films"]:
            result.append({"id": key, "title": data["title"], "lesson": data["films"].index(film.public_id) + 1})
    return result


def _summary(film, cut, title):
    lines = languages.lines(cut)
    return {
        "id": cut.pk, "number": cut.number, "title": title, "duration": cut.duration,
        "steps": len(lines), "tour": bool(guides.slides(film, cut, lines)), "action": cut.edits.get("cta"),
    }


def publication_title(film, cut):
    live = film.published_version
    if live and live.take_id == cut.take_id and live.edits.get("title") == cut.edits.get("title"):
        return film.title
    return cut.edits.get("title") or cut.take.manifest["title"]


def review(film: Film, cut: Version):
    live = film.published_version
    paths = _paths(film)
    tracks = LanguageTrack.objects.filter(version_id__in=[film.published_version_id, cut.id], published__isnull=False)
    released = {(vid, code): (content, dub) for vid, code, content, dub in tracks.values_list(
        "version_id", "code", "published", "published_dub",
    )}
    old_audio = {lang for (vid, lang), (_, dub) in released.items() if dub and vid == film.published_version_id}
    new_audio = {lang for (vid, lang), (_, dub) in released.items() if dub and vid == cut.id}
    missing = sorted(code for code in new_audio if not dubs.available(film, cut, released[cut.id, code][1]))
    before = {code for vid, code in released if vid == film.published_version_id}
    after = {code for vid, code in released if vid == cut.id}
    try:
        available = bool(cut.video and cut.video.size)
    except OSError:
        available = False
    report = {
        "film": film.public_id, "visibility": film.visibility,
        "live": _summary(film, live, film.title) if live else None,
        "candidate": _summary(film, cut, publication_title(film, cut)),
        "video_available": available and not missing, "missing_dubs": missing, "languages": sorted(after),
        "dubbed": sorted(new_audio), "lost_dubs": sorted(old_audio - new_audio),
        "lost_languages": sorted(before - after), "added_languages": sorted(after - before),
        "path_count": len(paths), "paths": paths[:8], "docs_sections": film.docs_sections.count(),
        "open_threads": film.comments.filter(version=cut, parent=None, resolved=False).count(),
    }
    # Use all currently affected paths and released translations, including rows beyond the preview.
    # An unrelated draft save must not invalidate a review.
    localized = [[vid, code, released[vid, code]] for vid, code in sorted(released)]
    report["review"] = hashlib.sha256(json.dumps([report, paths, localized], sort_keys=True).encode()).hexdigest()
    return report
