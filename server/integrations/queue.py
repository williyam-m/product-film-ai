"""Queue Celery tasks without making the request path depend on the broker being up.

``enqueue(task, *args)`` publishes to RabbitMQ. If the broker cannot be reached (a laptop
without RabbitMQ, a broker restart), the task runs in a background thread in this process
instead, so a brand read or a docs crawl never turns into a 500 for the person.
"""

from __future__ import annotations

import logging
import threading

from django.conf import settings
from django.db import close_old_connections

log = logging.getLogger(__name__)


def _run_locally(task, args: tuple, kwargs: dict) -> None:
    close_old_connections()
    try:
        task.apply(args=args, kwargs=kwargs, throw=False)
    except Exception:  # noqa: BLE001 - logged; a background job must not crash the server
        log.exception("Task %s failed when run in-process", task.name)
    finally:
        close_old_connections()


def enqueue(task, *args, **kwargs) -> None:
    """Send ``task`` to Celery, or run it in a thread when the broker is unreachable."""
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        task.apply(args=args, kwargs=kwargs)
        return
    try:
        task.apply_async(args=args, kwargs=kwargs, retry=True,
                         retry_policy=getattr(settings, "CELERY_TASK_PUBLISH_RETRY_POLICY", None))
    except Exception as exc:  # kombu.OperationalError, ConnectionRefusedError, ...
        log.warning("Celery broker unavailable (%s); running %s in-process", exc, task.name)
        threading.Thread(target=_run_locally, args=(task, args, kwargs), daemon=True).start()
