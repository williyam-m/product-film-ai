"""Temporal workflow that renders one film version.

The workflow only orchestrates; every step is an activity (see ``activities.py``) and
activities are referenced by name, so nothing non-deterministic is imported here.
Chunks render in parallel across however many workers are running.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

RETRY = RetryPolicy(initial_interval=timedelta(seconds=2), backoff_coefficient=2.0, maximum_attempts=3)


@workflow.defn(name="RenderFilm")
class RenderFilmWorkflow:
    def __init__(self) -> None:
        self.stage = "queued"

    @workflow.query
    def current_stage(self) -> str:
        return self.stage

    @workflow.run
    async def run(self, version_id: int) -> dict:
        try:
            self.stage = "prepare"
            work = await workflow.execute_activity(
                "prepare_render", version_id, start_to_close_timeout=timedelta(minutes=5), retry_policy=RETRY
            )
            self.stage = "voice"
            await workflow.execute_activity(
                "voice_lines", args=[version_id, work], start_to_close_timeout=timedelta(minutes=15), retry_policy=RETRY
            )
            self.stage = "plan"
            info = await workflow.execute_activity(
                "plan_render", args=[version_id, work], start_to_close_timeout=timedelta(minutes=5), retry_policy=RETRY
            )
            self.stage = "chunks"
            n = int(info["chunks"])
            await asyncio.gather(
                *[
                    workflow.execute_activity(
                        "render_chunk",
                        args=[version_id, work, k, n],
                        start_to_close_timeout=timedelta(minutes=30),
                        retry_policy=RETRY,
                    )
                    for k in range(n)
                ]
            )
            self.stage = "finalize"
            result = await workflow.execute_activity(
                "finalize_render", args=[version_id, work], start_to_close_timeout=timedelta(minutes=20), retry_policy=RETRY
            )
            self.stage = "publish"
            out = await workflow.execute_activity(
                "publish_render", args=[version_id, result], start_to_close_timeout=timedelta(minutes=5), retry_policy=RETRY
            )
            self.stage = "done"
            return out
        except ActivityError as exc:
            cause = exc.cause or exc
            await workflow.execute_activity(
                "fail_render",
                args=[version_id, f"{self.stage}: {cause}"],
                start_to_close_timeout=timedelta(minutes=1),
                retry_policy=RETRY,
            )
            self.stage = "failed"
            raise
