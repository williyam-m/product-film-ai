"""Render steps with Django access. Temporal activities and the inline backend both call these.

Every step takes plain ids/paths and is safe to retry.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.db import close_old_connections, transaction
from django.utils import timezone

from .engine import render as engine

log = logging.getLogger(__name__)

STAGES = {
    "prepare": (0.02, "Preparing"),
    "voice": (0.08, "Voicing the lines"),
    "plan": (0.25, "Planning camera and cursor"),
    "chunks": (0.30, "Rendering frames"),
    "finalize": (0.88, "Mixing sound and encoding"),
    "publish": (0.97, "Publishing"),
}


def work_dir(version_id: int) -> Path:
    return Path(settings.VAR_DIR) / "render" / f"v{version_id}"


def tts_cache_dir() -> Path:
    return Path(settings.VAR_DIR) / "tts-cache"


def set_stage(version_id: int, stage: str, progress: float | None = None) -> None:
    from films.models import Version

    p, label = STAGES.get(stage, (None, stage))
    Version.objects.filter(pk=version_id).update(
        status=Version.RENDERING, stage=label, progress=progress if progress is not None else (p or 0)
    )


def prepare(version_id: int) -> str:
    """Write the render spec for a version. Returns the work dir."""
    close_old_connections()
    from films.models import Version, VoiceTake

    v = Version.objects.select_related("take__film__brand").get(pk=version_id)
    set_stage(version_id, "prepare")
    take = v.take
    film = take.film
    brand = film.brand
    work = work_dir(version_id)
    if work.exists():
        shutil.rmtree(work / "chunks", ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    booth = {}
    for vt in VoiceTake.objects.filter(take=take).order_by("created_at"):
        booth[vt.beat_id] = {"path": vt.media.path, "camera": vt.has_camera}
    for bid in (v.edits or {}).get("unbooth", []):
        booth.pop(bid, None)
    style = {**brand.resolved_style, **(v.style or {}), **(v.edits or {}).get("style", {})}
    from .brand_look import film_look

    look = film_look(brand, take.manifest, v.edits)
    identity = look["identity"]
    spec = {
        "manifest": take.manifest,
        "footage": take.footage.path,
        "edits": v.edits or {},
        "style": style,
        "brand": {
            "name": identity["name"],
            "identity": identity,
            "colors": look["colors"],
            "fonts": look["fonts"],
            "font_files": _font_files(look),
            "design": look["design"],
            "logo_path": brand.logo.path if brand.logo and identity["name"] == brand.name else None,
            "badge": brand.badge,
        },
        "booth": booth,
    }
    engine.write_spec(work, spec)
    Version.objects.filter(pk=version_id).update(style=style)
    return str(work)


def _font_files(look: dict) -> dict:
    """Font files for the brand's fonts. A font that cannot be had never fails a render: the
    bundled fonts stand in for it."""
    from .brand_fonts import files_for

    try:
        return files_for(look["fonts"], look["design"].get("heading_weight"))
    except Exception as exc:  # noqa: BLE001
        log.warning("Brand fonts unavailable, using the bundled ones: %s", exc)
        return {}


def voice(version_id: int, work: str) -> dict:
    set_stage(version_id, "voice")
    out = engine.voice_lines(Path(work), settings.PFA_TTS, tts_cache_dir())
    from films.models import Version

    Version.objects.filter(pk=version_id).update(voice_seconds=sum(out["durations"].values()))
    return out


def plan(version_id: int, work: str) -> dict:
    set_stage(version_id, "plan")
    return engine.make_plan(Path(work), settings.PFA_RENDER_PARALLELISM)


def chunk(version_id: int, work: str, k: int, total: int) -> str:
    import os
    import subprocess

    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(settings.BASE_DIR), os.environ.get("PYTHONPATH", "")])}
    res = subprocess.run(engine.chunk_command(Path(work), k), env=env, capture_output=True, text=True)
    if res.returncode != 0:
        raise engine.RenderError(f"Chunk {k} failed: {res.stderr[-800:]}")
    done = len(list((Path(work) / "chunks").glob("[0-9][0-9][0-9][0-9].mp4")))
    lo, _ = STAGES["chunks"]
    hi, _ = STAGES["finalize"]
    set_stage(version_id, "chunks", lo + (hi - lo) * done / max(total, 1))
    return str(Path(work) / "chunks" / f"{k:04d}.mp4")


def finalize(version_id: int, work: str) -> dict:
    set_stage(version_id, "finalize")
    return engine.finalize(Path(work))


def publish(version_id: int, result: dict) -> dict:
    close_old_connections()
    from films.models import Film, Version

    set_stage(version_id, "publish")
    with transaction.atomic():
        v = Version.objects.select_for_update().select_related("take__film").get(pk=version_id)

        def attach(field: str, path: str | None, name: str) -> None:
            if path and Path(path).exists():
                with open(path, "rb") as fh:
                    getattr(v, field).save(name, File(fh), save=False)

        attach("video", result.get("film"), "film.mp4")
        attach("poster", result.get("poster"), "poster.jpg")
        attach("captions", result.get("captions"), "captions.vtt")
        attach("chapters", result.get("chapters"), "chapters.vtt")
        attach("social_clip", result.get("social"), "social.mp4")
        attach("preview_gif", result.get("gif"), "preview.gif")
        v.guide_images = {}
        for kind in ("guide", "tour"):
            for n, path in enumerate(result.get(kind, []), 1):
                if Path(path).is_file():
                    key = str(n) if kind == "guide" else f"tour-{n}"
                    name = v.video.field.generate_filename(v, f"step-{key}.jpg")
                    with open(path, "rb") as fh:
                        v.guide_images[key] = v.video.storage.save(name, File(fh))
        v.duration = result.get("duration") or 0
        v.timeline = result.get("timeline") or {}
        v.status = Version.READY
        v.progress = 1.0
        v.stage = "Ready"
        v.error = ""
        v.finished_at = timezone.now()
        v.save()
        if not v.awaiting_publish:
            from films.services import publish_version

            publish_version(v.take.film, v)
        else:
            Film.objects.filter(pk=v.take.film_id).update(updated_at=timezone.now())
    shutil.rmtree(work_dir(version_id), ignore_errors=True)
    from integrations.queue import enqueue
    from integrations.tasks import notify_film_ready

    transaction.on_commit(lambda: enqueue(notify_film_ready, version_id))
    return {"version": version_id, "published": not v.awaiting_publish}


def fail(version_id: int, error: str) -> None:
    close_old_connections()
    from films.models import Version

    Version.objects.filter(pk=version_id).update(status=Version.FAILED, error=error[-2000:], stage="Failed")
    log.error("Render of version %s failed: %s", version_id, error[-500:])


def run_inline(version_id: int) -> None:
    """Every step in this process (chunks in parallel subprocesses)."""
    try:
        work = prepare(version_id)
        voice(version_id, work)
        info = plan(version_id, work)
        set_stage(version_id, "chunks")
        engine.run_chunks_parallel(Path(work), info["chunks"], settings.PFA_RENDER_PARALLELISM)
        result = finalize(version_id, work)
        publish(version_id, result)
    except Exception as exc:  # noqa: BLE001 - recorded on the version for the person to see
        fail(version_id, f"{type(exc).__name__}: {exc}")
