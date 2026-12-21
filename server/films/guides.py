"""Illustrated, printable guides plus a portable documentation bundle."""

from __future__ import annotations

import re
from tempfile import SpooledTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from django.http import FileResponse
from django.template.loader import render_to_string

from . import languages


def slides(film, version, steps, *, offline=False):
    """Each interactive stop uses a composed still, a public caption and normalized coordinates."""
    result = []
    for n, point in enumerate(version.timeline.get("tour", []), 1):
        key = f"tour-{n}"
        if key not in version.guide_images:
            return []
        image = f"steps/{key}.jpg" if offline else f"/f/{film.slug}/tour/{version.pk}/{n}.jpg"
        step = steps[point["step"] - 1]
        result.append({"image": image, "x": point["x"], "y": point["y"], "text": step["text"], "start": step["start"]})
    if result and str(len(steps)) in version.guide_images:
        image = f"steps/{len(steps)}.jpg" if offline else f"/f/{film.slug}/steps/{version.pk}/{len(steps)}.jpg"
        result.append({"image": image, "text": steps[-1]["text"], "start": steps[-1]["start"]})
        return result
    return []


def context(film, version, code="", content=None, *, offline=False):
    steps = languages.lines(version, content)
    for n, step in enumerate(steps, 1):
        if str(n) in version.guide_images:
            step["image"] = f"steps/{n}.jpg" if offline else f"/f/{film.slug}/steps/{version.pk}/{n}.jpg"
    title = film.title if film.published_version_id == version.id else languages.source(version)["title"]
    return {
        "title": content["title"] if content else title,
        "slides": slides(film, version, steps, offline=offline),
        "brand": film.brand.name, "number": version.number, "steps": steps, "offline": offline,
        "watch": film.share_url, "code": code, "rtl": code in {"ar", "fa", "he", "ur"},
        "noindex": film.visibility != film.PUBLIC,
    }


def _plain(text):
    # Escape punctuation in untrusted prose, including raw HTML and Markdown images/links.
    return re.sub(r"([\\<>&\x60*_\[\]{}()#+.!|\-~$])", r"\\\1", " ".join(text.split()))


def _markdown(guide):
    rows = ["# " + _plain(guide["title"]), ""]
    for n, step in enumerate(guide["steps"], 1):
        rows.extend([f"## {n}. " + (_plain(step["chapter"]) or step["time"]), "", _plain(step["text"]), ""])
        if step.get("image"):
            rows.extend([f"![Step {n}]({step['image']})", ""])
    return "\n".join(rows)


def download(film, version, code, content):
    guide = context(film, version, code, content, offline=True)
    # Bound memory when a long tutorial includes many full-width images.
    stream = SpooledTemporaryFile(max_size=4 * 1024 * 1024)
    try:
        with ZipFile(stream, "w", compression=ZIP_DEFLATED) as bundle:
            for n, step in enumerate(guide["steps"], 1):
                if "image" not in step:
                    continue
                try:
                    with version.video.storage.open(version.guide_images[str(n)]) as image:
                        bundle.writestr(step["image"], image.read())
                except FileNotFoundError:
                    del step["image"]
            if guide["slides"]:
                try:
                    for n, slide in enumerate(guide["slides"][:-1], 1):
                        with version.video.storage.open(version.guide_images[f"tour-{n}"]) as image:
                            bundle.writestr(slide["image"], image.read())
                    if "image" in guide["steps"][-1]:
                        bundle.writestr("tour.html", render_to_string("films/tour.html", guide))
                    else:
                        guide["slides"] = []
                except FileNotFoundError:
                    guide["slides"] = []
            bundle.writestr("guide.md", _markdown(guide))
            bundle.writestr("index.html", render_to_string("films/guide.html", guide))
            bundle.writestr("transcript.txt", "".join(f"{s['time']}  {s['text']}\n" for s in guide["steps"]))
            bundle.writestr("captions.srt", languages.subtitle_text(version, content, srt=True))
            bundle.writestr("captions.vtt", languages.subtitle_text(version, content))
        stream.seek(0)
        response = FileResponse(stream, as_attachment=True, content_type="application/zip",
                                filename=f"{film.slug}-v{version.number}-{code or 'original'}.zip")
        response["Cache-Control"] = "private, no-store"
        return response
    except Exception:
        stream.close()
        raise
