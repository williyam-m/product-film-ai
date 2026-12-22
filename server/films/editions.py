"""Workspace access to the text and documentation outputs of one rendered version."""

from __future__ import annotations

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from accounts.models import ApiToken, Brand
from accounts.services import brands_for, require_publisher

from . import dubs, guides, impact, languages
from .models import LanguageTrack, Version
from .views import _deny_capture


def _version(request, pk, *, playback=False):
    _deny_capture(request)
    if pk >= 2**63:
        raise NotFound()
    qs = Version.objects.select_related("take__film__brand")
    # A video element cannot supply X-Workspace. Authorize the session's membership,
    # keeping API tokens and requests with explicit workspace headers scoped as usual.
    if playback:
        qs = qs.only("video", "take__film__public_id", "take__film__brand__id")
    if playback and not isinstance(request.auth, ApiToken) and "X-Workspace" not in request.headers:
        brands = Brand.objects.filter(workspace__memberships__user=request.user)
    else:
        brands = brands_for(request)
    return get_object_or_404(
        qs, pk=pk, status=Version.READY,
        take__film__brand__in=brands, take__film__deleted_at__isnull=True,
    )


@api_view(["GET"])
def social_subtitles(request, version_id, srt=False):
    from .public import social_subtitles as response

    return response(request, _version(request, version_id), srt=srt)


def _status(track):
    return {"code": track.code, "revision": track.revision, "published": track.published is not None,
            "changed": track.published != track.draft, "published_dub": track.published_dub}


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
        current = v.languages.filter(code=code).first()
        conflict = Response({"detail": "Someone saved another edit. Reload this language to review it.",
                             "code": "translation_changed"}, status=409)
        if revision != (current.revision if current else 0):
            return conflict
        active = current and current.dub.get("status") in dubs.ACTIVE
        if active and action not in ("cancelDub", "unpublish"):
            return Response({"detail": "Wait for the dub or cancel it before editing."}, status=409)
        if action in ("save", "publish", "dub"):
            data = languages.validate_content(request.data.get("content"), original, complete=action != "save")
            changes = {"draft": data}
            if action == "publish":
                changes.update(published=data, published_dub=dubs.publication(v, current, data, request.data))
            elif action == "dub":
                changes["dub"] = dubs.new_job(v, code, request.data.get("voice"))
        elif action == "cancelDub" and active:
            changes = {"dub": {}}
        elif action in ("unpublish", "revert"):
            if current is None or current.published is None:
                raise ValidationError({"detail": "There is no published translation for this cut."})
            changes = {"published": None, "published_dub": ""} if action == "unpublish" else {"draft": current.published}
        else:
            raise ValidationError({"action": "Choose save, publish, unpublish, revert, dub or cancelDub for an active job."})
        if current and "draft" in changes and current.draft.get("lines") != changes["draft"]["lines"]:
            changes.setdefault("dub", {})
        # The revision guards the script and publication. A worker only updates its own job ID.
        if revision == 0:
            track, saved = LanguageTrack.objects.get_or_create(version=v, code=code, defaults={**changes, "revision": 1})
        else:
            track = current
            saved = revision < 2**31 - 1 and v.languages.filter(code=code, revision=revision).update(
                **changes, revision=revision + 1, updated_at=timezone.now(),
            )
        if not saved:
            return conflict
        dubs.retire(v, current, changes)
        if action == "dub":
            transaction.on_commit(lambda pk=track.pk: dubs.start(pk, changes["dub"]["id"]))
    track = v.languages.filter(code=code).first()
    return Response({
        "version": v.pk, "number": v.number, "film": v.film.public_id,
        **(_status(track) if track else {"code": code, "revision": 0, "published": False, "changed": False, "published_dub": ""}),
        "published_lines": track.published["lines"] if track and track.published_dub else None,
        "voices": dubs.voices(code), "dub": (track.dub or None) if track else None,
        "seconds": {r["id"]: round(r["end"] - r["start"], 3) for r in languages.lines(v)},
        "source": original, "draft": track.draft if track else None,
        "suggestions": None if track else languages.suggestions(v, code, original),
    }, headers={"Cache-Control": "private, no-store"})


@api_view(["GET"])
def preview_dub(request, version_id, code, dub_id):
    from .public import _serve

    v = _version(request, version_id, playback=True)
    track = get_object_or_404(v.languages.only("dub", "published_dub"), code=code)
    private_preview = track.dub.get("status") == "ready" and dub_id == track.dub["id"] and not request.query_params.get("released")
    if not dub_id or (dub_id != track.published_dub and not private_preview):
        raise NotFound()
    path = v.video.storage.path(dubs.filename(v.film, v.pk, dub_id))
    response = _serve(request, path, "video/mp4")
    if request.query_params.get("download"):
        response["Content-Disposition"] = f'attachment; filename="{v.film.slug}-v{v.number}-{code}.mp4"'
    return response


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
