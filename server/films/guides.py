"""Illustrated, printable guides plus a portable documentation bundle."""

from __future__ import annotations

import re
from shutil import copyfileobj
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


def identity(film, version):
    """A release keeps its rendered identity even if the workspace later changes."""
    saved = (version.timeline or {}).get("identity") if version else None
    if saved:
        return saved
    # Existing releases predate identity snapshots. Keep the original name and palette.
    return {"name": film.brand.name, "primary": (film.brand.colors or {}).get("primary"), "monochrome": False}


def step_images(film, version, steps, *, offline=False):
    for n, step in enumerate(steps, 1):
        if str(n) in version.guide_images:
            step["image"] = f"steps/{n}.jpg" if offline else f"/f/{film.slug}/steps/{version.pk}/{n}.jpg"


def context(film, version, code="", content=None, *, offline=False):
    steps = languages.lines(version, content)
    step_images(film, version, steps, offline=offline)
    appearance = identity(film, version)
    title = film.title if film.published_version_id == version.id else languages.source(version)["title"]
    return {
        "title": content["title"] if content else title,
        "slides": slides(film, version, steps, offline=offline),
        "brand": appearance["name"], "monochrome": appearance["monochrome"],
        "number": version.number, "steps": steps, "offline": offline,
        "watch": film.share_url, "code": code, "rtl": code in {"ar", "fa", "he", "ur"},
        "noindex": film.visibility != film.PUBLIC,
    }


def plain(text):
    # Escape punctuation in untrusted prose, including raw HTML and Markdown images/links.
    prose = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", " ".join(text.split()))
    prose = re.sub(r"([\\<>&\x60*_\[\]{}#+!|~$])", r"\\\1", prose)
    # Escape list markers at the start of a paragraph, leaving ordinary punctuation readable when pasted.
    return re.sub(r"^(\d{0,9})([.)-])", r"\1\\\2", prose)


def _markdown(guide):
    rows = ["# " + plain(guide["title"]), ""]
    for n, step in enumerate(guide["steps"], 1):
        rows.extend([f"## {n}. " + (plain(step["chapter"]) or step["time"]), "", plain(step["text"]), ""])
        if step.get("image"):
            rows.extend([f"![Step {n}]({step['image']})", ""])
    return "\n".join(rows)


def _image(bundle, storage, source, target):
    with storage.open(source, "rb") as image, bundle.open(target, "w") as entry:
        copyfileobj(image, entry, 128 * 1024)


def write_guide(bundle, guide, version, content, *, prefix="", strict=False):
    """Use the same layout for a standalone guide and a folder in an offline course."""
    for n, step in enumerate(guide["steps"], 1):
        if "image" not in step:
            continue
        try:
            _image(bundle, version.video.storage, version.guide_images[str(n)], prefix + step["image"])
        except FileNotFoundError:
            if strict:
                raise
            del step["image"]
    if guide["slides"]:
        try:
            for n, slide in enumerate(guide["slides"][:-1], 1):
                _image(bundle, version.video.storage, version.guide_images[f"tour-{n}"], prefix + slide["image"])
            if "image" in guide["steps"][-1]:
                bundle.writestr(prefix + "tour.html", render_to_string("films/tour.html", guide))
            else:
                guide["slides"] = []
        except FileNotFoundError:
            if strict:
                raise
            guide["slides"] = []
    bundle.writestr(prefix + "guide.md", _markdown(guide))
    bundle.writestr(prefix + "index.html", render_to_string("films/guide.html", guide))
    bundle.writestr(prefix + "transcript.txt", "".join(f"{s['time']}  {s['text']}\n" for s in guide["steps"]))
    bundle.writestr(prefix + "captions.srt", languages.subtitle_text(version, content, srt=True))
    bundle.writestr(prefix + "captions.vtt", languages.subtitle_text(version, content))


def download(film, version, code, content):
    guide = context(film, version, code, content, offline=True)
    # Bound memory when a long tutorial includes many full-width images.
    stream = SpooledTemporaryFile(max_size=4 * 1024 * 1024)
    try:
        with ZipFile(stream, "w", compression=ZIP_DEFLATED) as bundle:
            write_guide(bundle, guide, version, content)
        stream.seek(0)
        response = FileResponse(stream, as_attachment=True, content_type="application/zip",
                                filename=f"{film.slug}-v{version.number}-{code or 'original'}.zip")
        response["Cache-Control"] = "private, no-store"
        return response
    except Exception:
        stream.close()
        raise
