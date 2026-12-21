"""Settings for the test suite: no Redis, RabbitMQ or Temporal needed.

Celery tasks run in-process, renders run synchronously with a silent narrator, and every file
lands in a throwaway folder. Values are forced (not defaulted) so a developer's .env or shell
never leaks into a test run.

The database is SQLite unless PFA_TEST_DATABASE_URL names a PostgreSQL server (CI runs both):
PostgreSQL refuses things SQLite lets through, such as a NUL character in text.
"""

import os
import tempfile

_VAR = tempfile.mkdtemp(prefix="pfa-test-var-")

os.environ.update({
    "DJANGO_DEBUG": "true",
    "DJANGO_SECRET_KEY": "test-only-secret-key",
    "PFA_VAR_DIR": _VAR,
    "PFA_MEDIA_ROOT": os.path.join(_VAR, "media"),
    "PFA_STATIC_ROOT": os.path.join(_VAR, "static"),
    # Vite may replace web/dist while API tests initialize WhiteNoise.
    "PFA_WEB_DIST": os.path.join(_VAR, "web"),
    "DJANGO_BEHIND_PROXY": "false",
    "DJANGO_SSL_REDIRECT": "false",
    "DJANGO_HSTS_SECONDS": "0",
    "DJANGO_HSTS_INCLUDE_SUBDOMAINS": "false",
    "DJANGO_HSTS_PRELOAD": "false",
    "PFA_DIST_DIR": os.path.join(_VAR, "dist"),
    "DATABASE_URL": os.environ.get("PFA_TEST_DATABASE_URL") or f"sqlite:///{_VAR}/test.sqlite3",
    "PFA_LOCMEM_CACHE": "1",
    "CELERY_TASK_ALWAYS_EAGER": "1",
    "PFA_RENDER_BACKEND": "sync",
    "PFA_TTS": "silent",
    "PFA_MAX_COURSE_BYTES": "536870912",
    "PFA_RENDER_PARALLELISM": "2",
    "PFA_PUBLIC_URL": "http://testserver",
    "PFA_WEB_URL": "http://testserver",
    "PFA_AGENT_PACKAGE": "",
    "PFA_LOCAL_MODE": "false",  # the suite tests tokens and roles; local mode has its own tests
    "PFA_BRAND_FONTS": "false",  # no font downloads from a test run
    "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    "LOG_LEVEL": "WARNING",
})

os.makedirs(os.environ["PFA_STATIC_ROOT"], exist_ok=True)

from .settings import *  # noqa: E402,F403

ALLOWED_HOSTS = ["*"]
