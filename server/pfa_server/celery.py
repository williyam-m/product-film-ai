"""Celery: short background jobs (brand reading, docs crawling, posts, webhooks).

Long, multi-step, retry-heavy film rendering runs on Temporal instead (see ``rendering``).
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pfa_server.settings")

app = Celery("pfa_server")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
