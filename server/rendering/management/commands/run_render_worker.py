"""``python manage.py run_render_worker``: a Temporal worker that renders films."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Run a Temporal worker for the film render workflow."

    def add_arguments(self, parser):
        parser.add_argument("--threads", type=int, default=max(4, settings.PFA_RENDER_PARALLELISM * 2))

    def handle(self, *args, threads: int, **opts):
        asyncio.run(self._run(threads))

    async def _run(self, threads: int) -> None:
        from temporalio.client import Client
        from temporalio.worker import Worker

        from rendering.activities import ALL
        from rendering.workflows import RenderFilmWorkflow

        client = None
        for _attempt in range(60):
            try:
                client = await Client.connect(settings.TEMPORAL_ADDRESS, namespace=settings.TEMPORAL_NAMESPACE)
                break
            except Exception as exc:  # the dev server may still be starting
                self.stderr.write(f"Waiting for Temporal at {settings.TEMPORAL_ADDRESS} ({exc})")
                await asyncio.sleep(2)
        if client is None:
            raise SystemExit("Temporal is not reachable.")
        with ThreadPoolExecutor(max_workers=threads) as pool:
            worker = Worker(
                client,
                task_queue=settings.TEMPORAL_TASK_QUEUE,
                workflows=[RenderFilmWorkflow],
                activities=ALL,
                activity_executor=pool,
                max_concurrent_activities=threads,
            )
            self.stdout.write(f"Render worker on {settings.TEMPORAL_ADDRESS}, queue {settings.TEMPORAL_TASK_QUEUE}")
            await worker.run()
