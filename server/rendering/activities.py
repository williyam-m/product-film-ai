"""Temporal activities: thin, synchronous wrappers over :mod:`rendering.pipeline`.

They run in the worker's thread pool, so the Django ORM works as usual.
"""

from __future__ import annotations

from django.db import close_old_connections
from temporalio import activity

from . import pipeline


def _fresh(fn):
    def wrapper(*args):
        close_old_connections()
        try:
            return fn(*args)
        finally:
            close_old_connections()

    wrapper.__name__ = fn.__name__
    return wrapper


@activity.defn(name="prepare_render")
def prepare_render(version_id: int) -> str:
    return _fresh(pipeline.prepare)(version_id)


@activity.defn(name="voice_lines")
def voice_lines(version_id: int, work: str) -> dict:
    return _fresh(pipeline.voice)(version_id, work)


@activity.defn(name="plan_render")
def plan_render(version_id: int, work: str) -> dict:
    return _fresh(pipeline.plan)(version_id, work)


@activity.defn(name="render_chunk")
def render_chunk(version_id: int, work: str, k: int, total: int) -> str:
    return _fresh(pipeline.chunk)(version_id, work, k, total)


@activity.defn(name="finalize_render")
def finalize_render(version_id: int, work: str) -> dict:
    return _fresh(pipeline.finalize)(version_id, work)


@activity.defn(name="publish_render")
def publish_render(version_id: int, result: dict) -> dict:
    return _fresh(pipeline.publish)(version_id, result)


@activity.defn(name="fail_render")
def fail_render(version_id: int, error: str) -> None:
    _fresh(pipeline.fail)(version_id, error)


ALL = [prepare_render, voice_lines, plan_render, render_chunk, finalize_render, publish_render, fail_render]
