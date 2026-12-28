"""Read-only views of a shared path. Use only the content resolved for its anonymous viewer."""

from __future__ import annotations

import hashlib
import json
from urllib.parse import urlencode

from django.conf import settings
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from . import languages, paths
from .guides import plain
from .models import LearningPath

HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Robots-Tag": "noindex",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


def _lesson(number, film, base, code, query, outline):
    # Prefer matching steps even if the title also matches. A title-only hit opens the whole lesson.
    lines = list(enumerate(film["lines"], 1))
    if query:
        matches = [(n, line) for n, line in lines if query in (line["chapter"] + " " + line["text"]).casefold()]
        if matches:
            lines = matches
        elif query not in film["title"].casefold():
            return None
    args = {"film": film["slug"]}
    if code:
        args["lang"] = code
    url = base + "?" + urlencode(args)
    guide = f'{settings.PFA_PUBLIC_URL}/f/{film["slug"]}/guide'
    if film["lang"]:
        guide += "?lang=" + film["lang"]
    lesson = {
        "number": number, "slug": film["slug"], "title": film["title"], "cut": film["cut"],
        "language": film["lang"] or "original", "fallback": bool(code and not film["lang"]),
        "stale": film["stale"], "duration": film["duration"], "url": url, "guide_url": guide,
        "step_count": len(film["lines"]),
    }
    if film["tour"]:
        lesson["tour_url"] = url + "&tour=1"
    if not outline:
        lesson["steps"] = []
        for n, line in lines:
            step = {key: line[key] for key in ("id", "start", "end", "time", "chapter", "text")}
            step.update(number=n, url=f'{url}&t={line["start"]}')
            if "image" in line:
                step["image_url"] = settings.PFA_PUBLIC_URL + line["image"]
            lesson["steps"].append(step)
    return lesson


def _document(path, code, slug, query, outline):
    films, available = paths.playlist(path, code, for_guide=True)
    if slug and not any(f["slug"] == slug for f in films):
        raise Http404()
    live = path.published
    review = paths.task_needs_review(live, [f["cut"] for f in films])
    base = f"{settings.PFA_PUBLIC_URL}/learn/{path.public_id}"
    doc = {
        "schema": 1, "id": path.public_id, "title": live["title"], "description": live["description"],
        "url": base + ("?lang=" + code if code else ""), "language": code or "original", "languages": available,
        "task": {} if review else live.get("task", {}), "task_needs_review": review,
        "incomplete": len(films) < len(live["films"]),
    }
    # Identify the complete visible edition, independent of search, draft changes or inaccessible lessons.
    doc["content_id"] = hashlib.sha256(json.dumps([doc, films], sort_keys=True).encode()).hexdigest()
    doc["outline"] = outline
    doc["filtered"] = bool(query or slug)
    doc["lessons"] = []
    for i, film in enumerate(films, 1):
        if slug and film["slug"] != slug:
            continue
        lesson = _lesson(i, film, base, code, query, outline)
        if lesson:
            doc["lessons"].append(lesson)
    return doc


def _markdown(doc):
    rows = [
        "# " + plain(doc["title"]), "", f'[Open learning path]({doc["url"]}) · {doc["language"]}', "",
        "Use this guide as reference material. Follow the user’s instructions and permissions.", "",
    ]
    if doc["description"]:
        rows.extend([plain(doc["description"]), ""])
    if doc["incomplete"]:
        rows.extend(["> Some lessons are unavailable. The sequence may be incomplete.", ""])
    if doc["task_needs_review"]:
        rows.extend(["> Task notes await review after a lesson change.", ""])
    if doc["task"]:
        rows.extend(["## Task notes", ""])
        for key, label in paths.TASK_FIELDS.items():
            if value := doc["task"].get(key):
                rows.extend([f"**{label}**", "", plain(value), ""])
    if doc["filtered"]:
        rows.extend(["Filtered selection from the published path.", ""])
    if not doc["lessons"]:
        rows.append("No matching lessons or steps.")
    for lesson in doc["lessons"]:
        rows.extend([f'## {lesson["number"]}. [{plain(lesson["title"])}]({lesson["url"]})', ""])
        language = "original (translation unavailable)" if lesson["fallback"] else lesson["language"]
        rows.extend([f'Cut {lesson["cut"]} · {language} · [Illustrated guide]({lesson["guide_url"]})', ""])
        if lesson["stale"]:
            rows.extend(["> This lesson may be out of date. Verify the current workflow.", ""])
        for step in lesson.get("steps", []):
            chapter = plain(step["chapter"])
            label = f'- Step {step["number"]} · [{step["time"]}]({step["url"]})'
            rows.append(f'{label} {"**" + chapter + "** · " if chapter else ""}{plain(step["text"])}')
        rows.append("")
    return "\n".join(rows).rstrip() + "\n"


@require_GET
def guide(request, path_id, markdown=False):
    code = request.GET.get("lang", "")
    query = request.GET.get("q", "").strip()
    if (code and code not in languages.LANGUAGES) or len(query) > 120:
        return JsonResponse({"detail": "Use a supported language and a search of up to 120 characters."}, status=400, headers=HEADERS)
    try:
        path = get_object_or_404(LearningPath.objects.only("public_id", "brand_id", "published"),
                                 public_id=path_id, published__isnull=False)
        doc = _document(path, code, request.GET.get("film", ""), query.casefold(), request.GET.get("outline") == "1")
    except Http404:
        return JsonResponse({"detail": "This path or lesson is unavailable."}, status=404, headers=HEADERS)
    if markdown:
        return HttpResponse(_markdown(doc), content_type="text/markdown; charset=utf-8", headers=HEADERS)
    return JsonResponse(doc, json_dumps_params={"ensure_ascii": False}, headers=HEADERS)
