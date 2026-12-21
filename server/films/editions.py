"""Workspace access to the text and documentation outputs of one rendered version."""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from accounts.services import brands_for, require_publisher

from . import guides, impact, languages
from .models import LanguageTrack, Version
from .views import _deny_capture


def _version(request, pk):
    _deny_capture(request)
    if pk >= 2**63:
        raise NotFound()
    return get_object_or_404(
        Version.objects.select_related("take__film__brand"), pk=pk, status=Version.READY,
        take__film__brand__in=brands_for(request), take__film__deleted_at__isnull=True,
    )


@api_view(["GET"])
def social_subtitles(request, version_id, srt=False):
    from .public import social_subtitles as response

    return response(request, _version(request, version_id), srt=srt)


def _status(track):
    return {"code": track.code, "revision": track.revision, "published": track.published is not None,
            "changed": track.published != track.draft}


@api_view(["GET"])
def index(request, version_id):
    v = _version(request, version_id)
    return Response({
        "languages": languages.LANGUAGES, "tracks": [_status(t) for t in v.languages.order_by("code")],
        "images": sum(key.isdigit() for key in v.guide_images),
    })


@api_view(["GET", "POST"])
def translation(request, version_id, code):
    v = _version(request, version_id)
    if code not in languages.LANGUAGES:
        raise NotFound("Choose a language from the list.")
    original = languages.source(v)
    if not original["lines"]:
        raise ValidationError({"detail": "This version has no steps to translate."})
    if request.method == "POST":
        require_publisher(request)
        revision = request.data.get("revision")
        action = request.data.get("action", "save")
        if type(revision) is not int or revision < 0:
            raise ValidationError({"revision": "Use the revision returned by the language endpoint."})
        if action not in ("save", "publish", "unpublish", "revert"):
            raise ValidationError({"action": "Choose save, publish, unpublish or revert."})
        if action in ("save", "publish"):
            data = languages.validate_content(request.data.get("content"), original, complete=action == "publish")
            changes = {"draft": data}
            if action == "publish":
                changes["published"] = data
        else:
            current = v.languages.filter(code=code).first()
            if current is None or current.published is None:
                raise ValidationError({"detail": "There is no published translation for this cut."})
            changes = {"published": None} if action == "unpublish" else {"draft": current.published}
        # A conditional write protects a translator's work even when the other author is an agent.
        if revision == 0:
            _, saved = LanguageTrack.objects.get_or_create(version=v, code=code, defaults={**changes, "revision": 1})
        else:
            saved = revision < 2**31 - 1 and v.languages.filter(code=code, revision=revision).update(
                **changes, revision=revision + 1, updated_at=timezone.now(),
            )
        if not saved:
            return Response({"detail": "Someone saved another edit. Reload this language to review it.",
                             "code": "translation_changed"}, status=409)
    track = v.languages.filter(code=code).first()
    return Response({
        "version": v.pk, "number": v.number, "film": v.film.public_id,
        **(_status(track) if track else {"code": code, "revision": 0, "published": False, "changed": False}),
        "source": original, "draft": track.draft if track else None,
        "suggestions": None if track else languages.suggestions(v, code, original),
    })



@api_view(["GET"])
def publication_impact(request, version_id):
    version = _version(request, version_id)
    return Response(impact.review(version.film, version), headers={"Cache-Control": "private, no-store"})


@api_view(["GET"])
def download(request, version_id):
    version = _version(request, version_id)
    code = request.query_params.get("lang", "")
    content = languages.released(version, code)
    if code and not content:
        raise NotFound("Publish this translation for this cut first.")
    return guides.download(version.film, version, code, content)
