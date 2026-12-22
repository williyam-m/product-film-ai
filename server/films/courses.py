"""Build a self-contained learning path ZIP, playable offline or as one SCORM 1.2 SCO."""

from __future__ import annotations

import json
import re
from shutil import copyfileobj
from tempfile import SpooledTemporaryFile
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from django.conf import settings
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from accounts.services import brands_for, require_publisher

from . import dubs, guides, languages, paths
from .models import LearningPath


class ExportThrottle(UserRateThrottle):
    scope = "course_export"
    rate = "6/min"


class TooLarge(Exception):
    pass


class CourseFile(SpooledTemporaryFile):
    """Limit the entire archive, including guide assets and the central directory."""

    def write(self, data):
        if self.tell() + len(data) > settings.PFA_MAX_COURSE_BYTES:
            raise TooLarge
        return super().write(data)


def _manifest(title, release, names):
    # ElementTree escapes markup. XML 1.0 also forbids some characters valid in JSON.
    title = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", title)
    root = ET.Element("manifest", {
        "identifier": "PFA-" + release, "version": "1.0",
        "xmlns": "http://www.imsproject.org/xsd/imscp_rootv1p1p2",
        "xmlns:adlcp": "http://www.adlnet.org/xsd/adlcp_rootv1p2",
    })
    metadata = ET.SubElement(root, "metadata")
    ET.SubElement(metadata, "schema").text = "ADL SCORM"
    ET.SubElement(metadata, "schemaversion").text = "1.2"
    orgs = ET.SubElement(root, "organizations", default="course")
    org = ET.SubElement(orgs, "organization", identifier="course")
    ET.SubElement(org, "title").text = title
    item = ET.SubElement(org, "item", identifier="path", identifierref="player")
    ET.SubElement(item, "title").text = title
    resource = ET.SubElement(ET.SubElement(root, "resources"), "resource", {
        "identifier": "player", "type": "webcontent", "adlcp:scormtype": "sco", "href": "index.html",
    })
    for name in names:
        ET.SubElement(resource, "file", href=name)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _build(stream, path, report, films, translated):
    playlist = []
    code = report["lang"]
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as bundle:
        for n, lesson in enumerate(report["lessons"], 1):
            # Neither the physical storage paths nor the live share links belong in this export.
            film = films[lesson["id"]]
            film.brand = path.brand
            version = film.published_version
            content = translated.get(version.pk)
            folder = f"lessons/{n:02d}/"
            guide = guides.context(film, version, code, content, offline=True)
            guides.write_guide(bundle, guide, version, content, prefix=folder, strict=True)
            if guide["slides"]:
                practice = render_to_string("films/tour.html", {**guide, "embed": True, "lesson": n})
                bundle.writestr(folder + "practice.html", practice)
            # MP4 is already compressed. Copy it in chunks and verify its length before sending anything.
            entry = ZipInfo(folder + "film.mp4")
            entry.file_size = lesson["video_bytes"]
            name = dubs.filename(film, version.pk, lesson["dub"]) if lesson.get("dub") else version.video.name
            with version.video.storage.open(name, "rb") as source, bundle.open(entry, "w") as target:
                copyfileobj(source, target, 256 * 1024)
            if entry.file_size != lesson["video_bytes"]:
                raise OSError("Video changed during export")
            playlist.append({
                "folder": folder, "cut": version.pk, "title": guide["title"], "lang": code,
                "duration": version.duration, "length": languages.time_label(version.duration),
                "lines": guide["steps"], "tour": bool(guide["slides"]),
                "vtt": languages.subtitle_text(version, content, player=True),
            })
        bundle.writestr("index.html", render_to_string("films/path.html", {
            "offline": True, "path": path, "playlist": playlist, "release": report["release"],
            "language": languages.LANGUAGES.get(code, "Original"),
            "duration": languages.time_label(sum(item["duration"] for item in playlist)),
        }))
        bundle.writestr("release.json", json.dumps({
            "release": report["release"], "language": code, "title": path.published["title"],
            "lessons": [{"title": item["title"], "cut": item["cut"], "folder": item["folder"]} for item in playlist],
        }, ensure_ascii=False, indent=2))
        bundle.writestr("imsmanifest.xml", _manifest(path.published["title"], report["release"], bundle.namelist()))


@api_view(["GET"])
@throttle_classes([ExportThrottle])
def download(request, path_id):
    require_publisher(request)
    code = request.query_params.get("lang", "")
    expected = request.query_params.get("release", "")
    if not re.fullmatch("[a-f0-9]{64}", expected):
        raise ValidationError({"release": "Run a live release check and supply the release ID."})

    def snapshot():
        return get_object_or_404(LearningPath.objects.select_related("brand"), public_id=path_id, brand__in=brands_for(request))

    def conflict():
        return Response({"code": "release_changed", "detail": "The live course changed or is unavailable. Recheck the path."}, status=409)

    path = snapshot()
    report, films, translated = paths.release(path, code, for_export=True)
    if expected != report.get("release"):
        return conflict()
    stream = CourseFile(max_size=4 * 1024 * 1024)
    try:
        if report["video_bytes"] >= settings.PFA_MAX_COURSE_BYTES:
            raise TooLarge
        _build(stream, path, report, films, translated)
        # Never hold a database lock across media I/O. Recheck membership and the live release
        # after packaging in case a film became private or a different cut went live.
        require_publisher(request)
        latest, _, _ = paths.release(snapshot(), code)
        if latest.get("release") != expected:
            return conflict()
        stream.seek(0)
        name = f"{path.public_id}-{code or 'original'}-{expected[:12]}.zip"
        response = FileResponse(stream, as_attachment=True, filename=name, content_type="application/zip")
        response["Cache-Control"] = "private, no-store"
        stream = None  # FileResponse owns the handle until the download completes.
        return response
    except TooLarge:
        return Response({"code": "course_too_large", "detail": "The course exceeds the ZIP size limit. Split it into shorter paths."},
                        status=413)
    except OSError:
        return Response({"code": "course_unavailable", "detail": "Could not read or package all assets. Check storage and retry."},
                        status=503)
    finally:
        if stream is not None:
            stream.close()
