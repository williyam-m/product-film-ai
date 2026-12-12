"""Start renders: on Temporal (default) or inline in a background thread (tests, hacking)."""

from __future__ import annotations

import asyncio
import logging
import threading

from django.conf import settings
from django.db import transaction

log = logging.getLogger(__name__)


async def _start_workflow(version_id: int) -> str:
    from temporalio.client import Client

    from .workflows import RenderFilmWorkflow

    client = await Client.connect(settings.TEMPORAL_ADDRESS, namespace=settings.TEMPORAL_NAMESPACE)
    wf_id = f"render-version-{version_id}"
    await client.start_workflow(RenderFilmWorkflow.run, version_id, id=wf_id, task_queue=settings.TEMPORAL_TASK_QUEUE)
    return wf_id


def start_render(version_id: int) -> None:
    """Queue a render after the current transaction commits."""

    def go() -> None:
        from films.models import Version

        backend = settings.PFA_RENDER_BACKEND
        if backend == "inline":
            from . import pipeline

            threading.Thread(target=pipeline.run_inline, args=(version_id,), daemon=True).start()
            Version.objects.filter(pk=version_id).update(workflow_id=f"inline-{version_id}")
            return
        if backend == "sync":
            from . import pipeline

            pipeline.run_inline(version_id)
            return
        try:
            wf_id = asyncio.run(_start_workflow(version_id))
            Version.objects.filter(pk=version_id).update(workflow_id=wf_id)
        except Exception as exc:  # Temporal down: tell the person instead of hanging in "queued"
            log.exception("Could not start the render workflow")
            Version.objects.filter(pk=version_id).update(
                status=Version.FAILED, stage="Failed", error=f"Could not reach Temporal at {settings.TEMPORAL_ADDRESS}: {exc}"
            )

    transaction.on_commit(go)
