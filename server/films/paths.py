"""Ordered, shareable learning paths. Membership follows the current public cut of each film."""

from __future__ import annotations

import hashlib
import json
from html import escape

from django.conf import settings
from django.db import transaction
from django.db.models import Count, F
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.services import brand_for, brands_for, require_publisher
from pfa.secrets import SecretScanner

from . import dubs, guides, languages
from .models import Film, LanguageTrack, LearningPath, Version
from .views import _deny_capture, _int

MAX_FILMS = 24
PAGE_SIZE = 12
TASK_FIELDS = {
    "prerequisites": "Prerequisites", "inputs": "Required inputs", "decisions": "Decision points",
    "side_effects": "Side effects", "success": "How to verify success",
}


def _available(brand_id, ids):
    return Film.objects.filter(brand_id=brand_id, public_id__in=ids, deleted_at__isnull=True,
                               visibility__in=(Film.UNLISTED, Film.PUBLIC), published_version__status=Version.READY)


def _content(data, brand_id, previous=None):
    title = data.get("title")
    description = data.get("description", "")
    ids = data.get("films")
    if not isinstance(title, str) or not title.strip() or len(title) > 120:
        raise ValidationError({"title": "Give the path a title of 1–120 characters."})
    if not isinstance(description, str) or len(description) > 600:
        raise ValidationError({"description": "Use up to 600 characters."})
    if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_FILMS or not all(isinstance(i, str) and 1 <= len(i) <= 24 for i in ids):
        raise ValidationError({"films": f"Choose 1–{MAX_FILMS} film IDs in playback order."})
    if len(set(ids)) != len(ids):
        raise ValidationError({"films": "Choose each film only once."})
    cuts = dict(_available(brand_id, ids).values_list("public_id", "published_version_id"))
    if len(cuts) != len(ids):
        raise ValidationError({"detail": "Choose published, public or unlisted films from this brand. Check for removed films.",
                               "code": "film_unavailable"})
    title, description = " ".join(title.split()), description.strip()
    # Older clients may edit a draft without knowing about task notes. An explicit {} clears them.
    task = data.get("task", (previous or {}).get("task", {}))
    if not isinstance(task, dict) or task.keys() - TASK_FIELDS.keys() or any(
        not isinstance(v, str) or len(v) > 600 for v in task.values()
    ):
        raise ValidationError({"task": "Use up to 600 characters per task note and only supported fields."})
    task = {k: v.strip() for k, v in task.items() if v.strip()}
    if SecretScanner().scan("\n".join([title, description, *task.values()]), "path"):
        raise ValidationError({"detail": "The path appears to contain a secret.", "code": "secret"})
    draft = {"title": title, "description": description, "films": ids}
    if task:
        draft["task"] = task
    return draft, [cuts[i] for i in ids]


def _editable(snapshot):
    return {k: v for k, v in snapshot.items() if k != "task_cuts"} if snapshot else None


def task_needs_review(snapshot, cuts):
    return bool(snapshot and snapshot.get("task") and snapshot.get("task_cuts") != cuts)


def _summary(path, films):
    data = path.draft
    url = f"{settings.PFA_PUBLIC_URL}/learn/{path.public_id}"
    live = _editable(path.published)
    html = (f'<iframe src="{escape(url)}/embed" title="{escape(live["title"])}" loading="lazy" allowfullscreen '
            'style="width:100%;height:750px;border:0"></iframe>') if live else None
    return {
        "id": path.public_id, "brand": path.brand_id, "revision": path.revision, "updated_at": path.updated_at,
        "title": data["title"], "description": data["description"],
        "task": data.get("task", {}),
        "task_needs_review": task_needs_review(path.published, [films.get(i, {}).get("cut") for i in live["films"]]) if live else False,
        "films": [films.get(i, {"id": i, "unavailable": True}) for i in data["films"]],
        "published": live, "changed": live != data, "url": url if live else None, "embed_html": html,
        "hidden": sum(i not in films for i in live["films"]) if live else 0,
    }


def _summaries(paths, brand_id):
    # One lightweight lookup for a page of ordered lists. Never serialize a raw take or load a timeline.
    ids = {i for path in paths for snapshot in (path.draft, path.published) if snapshot for i in snapshot["films"]}
    films = {
        f.public_id: {"id": f.public_id, "title": f.title, "visibility": f.visibility, "stale": f.stale,
                      "cut": f.published_version_id, "duration": f.published_version.duration, "poster_url": f"/f/{f.slug}/poster.jpg"}
        for f in _available(brand_id, ids).select_related("published_version").only(
            "public_id", "slug", "title", "visibility", "stale", "published_version__duration")
    }
    return [_summary(path, films) for path in paths]


def _detail(path):
    data = _summaries([path], path.brand_id)[0]
    # Real player events only. A manual check mark is private to the viewer's browser.
    events = path.events.exclude(kind="reach")
    data["stats"] = dict(events.values_list("kind").annotate(n=Count("id")))
    data["activity"] = []
    if path.published:
        # Limit the breakdown to the cuts a viewer can open today. Draft edits never reorder it.
        ids = path.published["films"]
        current = _available(path.brand_id, ids).values_list("public_id", "title", "published_version_id")
        rows = {key: {"id": key, "title": name, "version": cut, "stats": {}} for key, name, cut in current}
        counts = events.filter(version_id=F("film__published_version_id"), film__public_id__in=rows).values_list(
            "film__public_id", "version_id", "kind").annotate(n=Count("id"))
        for key, cut, kind, count in counts:
            if rows[key]["version"] == cut:
                rows[key]["stats"][kind] = count
        data["activity"] = [rows[key] for key in ids if key in rows]
    return data


@api_view(["GET"])
def check(request, path_id):
    """Check the exact release about to ship. Never include private film metadata in a report."""
    _deny_capture(request)
    path = get_object_or_404(LearningPath.objects.select_related("brand"), public_id=path_id, brand__in=brands_for(request))
    draft = request.query_params.get("draft") == "1"
    report, _, _ = release(path, request.query_params.get("lang", ""), draft=draft)
    return Response(report, headers={"Cache-Control": "private, no-store"})


def release(path, code, *, draft=False, for_export=False):
    """One eligibility check for the editor, CLI and course builder. Cuts are immutable after rendering."""
    snapshot = path.draft if draft else path.published
    if code and code not in languages.LANGUAGES:
        raise ValidationError({"lang": "Choose a supported language code, such as es or pt-BR."})
    report = {"id": path.public_id, "revision": path.revision, "draft": draft, "lang": code,
              "languages": languages.LANGUAGES, "lessons": [], "ready": bool(snapshot)}
    if not snapshot:
        return {**report, "code": "unpublished"}, {}, {}
    ids = snapshot["films"]
    extra = ["published_version__" + field for field in ("style", "timeline", "number", "guide_images", "duration")] if for_export else []
    films = _available(path.brand_id, ids).select_related("published_version").only(
        "public_id", "slug", "brand_id", "visibility", "title", "stale", "published_version__video", *extra
    ).in_bulk(field_name="public_id")
    translated, audio = {}, {}
    if code:
        for version_id, content, dub_id in LanguageTrack.objects.filter(
            version_id__in=[f.published_version_id for f in films.values()], code=code, published__isnull=False
        ).values_list("version_id", "published", "published_dub"):
            translated[version_id] = content
            if dub_id:
                audio[version_id] = dub_id
    total = 0
    for key in ids:
        film = films.get(key)
        row = {"id": key, "issues": []}
        if not film:
            row["issues"].append("unavailable")
        else:
            row.update(title=film.title, version=film.published_version_id)
            if film.stale:
                row["issues"].append("stale")
            if code and film.published_version_id not in translated:
                row["issues"].append("translation_missing")
            video = film.published_version.video
            name = video.name
            if dub_id := audio.get(film.published_version_id):
                row["dub"] = dub_id
                name = dubs.filename(film, film.published_version_id, dub_id)
            try:
                size = video.storage.size(name) if name else 0
                if not size:
                    row["issues"].append("video_missing")
                else:
                    row["video_bytes"] = size
                    total += size
            except FileNotFoundError:
                row["issues"].append("video_missing")
            except OSError:
                row["issues"].append("storage_unavailable")
        if row["issues"]:
            report["ready"] = False
        report["lessons"].append(row)
    report.update(video_bytes=total, export_limit=settings.PFA_MAX_COURSE_BYTES)
    if report["ready"] and not draft:
        # Keep the release stable across unrelated draft saves. Include the released translation,
        # which editors can replace without changing either the path revision or the cut ID.
        # Agent task notes aren't packaged in the offline course.
        course = {key: snapshot[key] for key in ("title", "description", "films")}
        identity = [path.public_id, path.brand.name, course, code, report["lessons"], translated]
        report["release"] = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return report, films, translated


@api_view(["GET", "POST"])
def index(request):
    _deny_capture(request)
    if request.method == "POST":
        require_publisher(request)
        brand = brand_for(request, request.data.get("brand"), request.data.get("repoRemote"))
        if request.data.get("action", "save") != "save":
            raise ValidationError({"action": "Create a draft before publishing."})
        draft, _ = _content(request.data, brand.id)
        path = LearningPath.objects.create(brand=brand, draft=draft)
        return Response(_detail(path), status=201)

    params = request.query_params
    brand = brand_for(request, params.get("brand") or params.get("brandId"), params.get("repoRemote"))
    page = _int(request.query_params.get("page"), 1, 1, 1_000_000)
    qs = LearningPath.objects.filter(brand=brand).order_by("-updated_at", "-pk")
    if q := request.query_params.get("search", "").strip():
        qs = qs.filter(draft__title__icontains=q[:120])
    offset = (page - 1) * PAGE_SIZE
    rows = list(qs[offset:offset + PAGE_SIZE])
    return Response({"items": _summaries(rows, brand.id), "total": qs.count(), "page": page, "limit": PAGE_SIZE})


@api_view(["GET", "POST", "DELETE"])
def detail(request, path_id):
    _deny_capture(request)
    path = get_object_or_404(LearningPath, public_id=path_id, brand__in=brands_for(request))
    if request.method == "GET":
        return Response(_detail(path))
    require_publisher(request)
    revision = request.data.get("revision")
    if type(revision) is not int or not 1 <= revision < 2**31 - 1:
        raise ValidationError({"revision": "Use the revision from the path you opened."})
    action = request.data.get("action", "save")
    changes = {}
    if request.method != "DELETE":
        if action in ("save", "publish"):
            changes["draft"], cuts = _content(request.data, path.brand_id, path.draft)
            if action == "publish":
                changes["published"] = changes["draft"].copy()
                if changes["draft"].get("task"):
                    reviewed = request.data.get("reviewed_cuts")
                    if reviewed != cuts or any(type(c) is not int for c in reviewed):
                        return Response({"code": "cuts_changed", "detail": "Review the task notes with the current lessons before publishing."},
                                        status=409)
                    changes["published"]["task_cuts"] = cuts
        elif action == "withdraw" and path.published:
            changes["published"] = None
        elif action == "revert" and path.published:
            changes["draft"] = _editable(path.published)
        else:
            raise ValidationError({"action": "Save or publish a draft. Only a live path can be withdrawn or reverted."})
    with transaction.atomic():
        # A conditional update also protects deletes on databases without SELECT FOR UPDATE.
        changed = revision == path.revision and LearningPath.objects.filter(pk=path.pk, revision=revision).update(
            **changes, revision=revision + 1, updated_at=timezone.now())
        if not changed:
            return Response({"code": "path_changed", "detail": "Someone edited this path. Reload it before saving."}, status=409)
        if request.method == "DELETE":
            path.delete()
            return Response(status=204)
        path.refresh_from_db()
        return Response(_detail(path))


def playlist(path, code, *, for_guide=False):
    ids = path.published["films"]
    # Even signed-in members see only what an anonymous visitor may see here.
    films = _available(path.brand_id, ids).select_related("published_version").only(
        "public_id", "slug", "title", "stale", "published_version__duration", "published_version__timeline", "published_version__guide_images"
    ).in_bulk(field_name="public_id")
    if not films:
        raise Http404()
    versions = [film.published_version_id for film in films.values()]
    tracks = LanguageTrack.objects.filter(version_id__in=versions, published__isnull=False)
    available = {c: languages.LANGUAGES[c] for c in tracks.order_by("code").values_list("code", flat=True).distinct()
                 if c in languages.LANGUAGES}
    translations = dict(tracks.filter(code=code).values_list("version_id", "published")) if code in available else {}
    lessons = []
    for key in ids:
        film = films.get(key)
        if not film:
            continue
        version = film.published_version
        content = translations.get(version.pk)
        lines = languages.lines(version, content)
        if for_guide:
            guides.step_images(film, version, lines)
        lessons.append({
            "slug": film.slug, "cut": version.pk, "duration": version.duration, "length": languages.time_label(version.duration),
            "title": content["title"] if content else film.title, "lang": code if content else "",
            "tour": bool(guides.slides(film, version, lines)), "lines": lines,
            **({"stale": film.stale} if for_guide else {}),
        })
    return lessons, available


@require_GET
def page(request, path_id, embed=False):
    path = get_object_or_404(LearningPath.objects.select_related("brand"), public_id=path_id, published__isnull=False)
    code = request.GET.get("lang", "")
    lessons, available = playlist(path, code)
    response = render(request, "films/path.html", {
        "path": path, "playlist": lessons, "languages": available, "code": code if code in available else "",
        "embed": embed, "duration": languages.time_label(sum(f["duration"] for f in lessons)),
    })
    response["Cache-Control"] = "private, no-store"
    response["X-Robots-Tag"] = "noindex"
    response["Referrer-Policy"] = "same-origin"
    if embed:
        response["Content-Security-Policy"] = "frame-ancestors *"
    return response


@xframe_options_exempt
def embed(request, path_id):
    return page(request, path_id, embed=True)
