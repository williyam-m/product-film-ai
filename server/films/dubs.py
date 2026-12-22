"""Revision-bound narration jobs and the lifetime of their private and released media."""

from __future__ import annotations

import logging
import secrets
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.db import close_old_connections, transaction
from rest_framework.exceptions import ValidationError

from rendering.engine.dubbing import render_dub, voices
from rendering.engine.tts import TTSError
from rendering.pipeline import tts_cache_dir

from .models import LanguageTrack

log = logging.getLogger(__name__)
_local = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pfa-dub")
ACTIVE = ("queued", "rendering")


def filename(film, version_id, dub_id):
    return f"films/{film.public_id}/versions/{version_id}/dubs/{dub_id}.mp4"


def available(film, version, dub_id):
    try:
        return bool(version.video.storage.size(filename(film, version.pk, dub_id)))
    except OSError:
        return False


def new_job(version, code, voice):
    if not version.video or not version.video.storage.exists(version.video.name):
        raise ValidationError({"detail": "Restore the original MP4 before dubbing."})
    if not isinstance(voice, str) or voice not in voices(code):
        raise ValidationError({"voice": "Choose an installed voice for this language."})
    return {"id": secrets.token_hex(16), "voice": voice, "status": "queued", "done": 0}


def publication(version, current, data, request):
    """Never publish a private preview implicitly or play old speech over new lines."""
    dub_id = request.get("dubId")
    if dub_id is not None:
        if (not current or current.dub.get("status") != "ready" or current.dub["id"] != dub_id
                or current.draft["lines"] != data["lines"] or request.get("removeDub")):
            raise ValidationError({"dubId": "Review a finished dub for these exact lines first."})
        if not available(version.film, version, dub_id):
            raise ValidationError({"dubId": "The dub file is missing. Render it again."})
        return dub_id
    if not current or not current.published_dub or request.get("removeDub") is True:
        return ""
    if current.published["lines"] != data["lines"]:
        raise ValidationError({"detail": "The published dub has different lines. Review a new dub or explicitly remove the voice."})
    return current.published_dub


def retire(version, previous, changes):
    """Remove displaced files after commit. A released dub may outlive several private jobs."""
    if not previous:
        return
    old = {previous.dub.get("id"), previous.published_dub}
    kept = {changes.get("dub", previous.dub).get("id"), changes.get("published_dub", previous.published_dub)}
    for dub_id in old - kept - {None, ""}:
        name = filename(version.film, version.pk, dub_id)
        transaction.on_commit(lambda path=name: version.video.storage.delete(path), robust=True)


def start(pk, dub_id):
    from integrations.queue import enqueue
    from integrations.tasks import dub_translation

    def local():
        close_old_connections()
        try:
            run(pk, dub_id)
        finally:
            close_old_connections()

    if settings.PFA_RENDER_BACKEND == "sync":
        run(pk, dub_id)
    elif settings.CELERY_TASK_ALWAYS_EAGER:
        _local.submit(local)
    else:
        enqueue(dub_translation, pk, dub_id)


class Superseded(Exception):
    pass


def run(pk, dub_id):
    jobs = LanguageTrack.objects.filter(pk=pk, dub__id=dub_id)
    track = jobs.select_related("version__take__film").first()
    if not track or track.version.film.deleted_at:
        return
    job = {**track.dub, "status": "rendering"}
    if not jobs.filter(dub__status="queued").update(dub=job):
        return  # Duplicate delivery or cancelled before the worker started.
    version = track.version
    storage = version.video.storage

    def progress(done):
        job["done"] = done
        if not jobs.update(dub=job):
            raise Superseded

    saved = None
    try:
        with tempfile.TemporaryDirectory(prefix="dub-", dir=settings.VAR_DIR) as directory:
            report, output = render_dub(
                work=Path(directory), video=version.video.path, timeline=version.timeline,
                style=version.style, manifest=version.take.manifest, lines=track.draft["lines"],
                code=track.code, voice=job["voice"], cache=tts_cache_dir(), progress=progress,
            )
            if not output:
                jobs.update(dub={**job, "status": "overflow", "steps": report})
                return
            name = filename(version.film, version.pk, dub_id)
            with output.open("rb") as stream:
                saved = storage.save(name, File(stream))
            if saved != name:
                raise OSError("Unexpected dub filename")
            if jobs.update(dub={**job, "status": "ready", "steps": report}):
                saved = None
    except Superseded:
        return
    except Exception as exc:
        log.exception("Dubbing failed for language track %s", pk)
        error = ("This voice could not read the script. Check the installed voice and try again."
                 if isinstance(exc, TTSError) else "Could not mix the dub. Check the source MP4, worker and available disk space.")
        jobs.update(dub={**job, "status": "failed", "error": error})
    finally:
        if saved:
            storage.delete(saved)
