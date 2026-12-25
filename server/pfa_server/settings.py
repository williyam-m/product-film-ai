"""Django settings. Every deploy-specific value comes from the environment."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from urllib.parse import urlparse

import dj_database_url

import pfa

BASE_DIR = Path(__file__).resolve().parent.parent
VAR_DIR = Path(os.environ.get("PFA_VAR_DIR", BASE_DIR / "var"))
VAR_DIR.mkdir(parents=True, exist_ok=True)


def env_bool(name: str, default: bool = False) -> bool:
    return (os.environ.get(name) or str(default)).lower() in ("1", "true", "yes", "on")


def env_list(name: str, default: str = "") -> list[str]:
    """A comma-separated variable; unset or blank means ``default``."""
    return [v.strip() for v in (os.environ.get(name) or default).split(",") if v.strip()]


def _secret_key(debug: bool) -> str:
    """DJANGO_SECRET_KEY, else the key in DJANGO_SECRET_KEY_FILE (made on first start), else a dev key.

    Docker Compose points DJANGO_SECRET_KEY_FILE into its data volume, so every install gets its own
    random key without anyone having to make one. The first process to start writes it; the hard
    link makes that atomic when several containers start at once.
    """
    if key := os.environ.get("DJANGO_SECRET_KEY"):
        return key
    if path := os.environ.get("DJANGO_SECRET_KEY_FILE"):
        p = Path(path)
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".{p.name}.{os.getpid()}")
            tmp.write_text(secrets.token_urlsafe(50))
            tmp.chmod(0o600)
            try:
                os.link(tmp, p)
            except FileExistsError:
                pass
            except OSError:  # a filesystem without hard links
                if not p.exists():
                    os.replace(tmp, p)
            finally:
                tmp.unlink(missing_ok=True)
        return p.read_text().strip()
    if debug:
        return "dev-insecure-key-change-me"
    raise RuntimeError("Set DJANGO_SECRET_KEY (or DJANGO_SECRET_KEY_FILE) when DJANGO_DEBUG is off.")


DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = _secret_key(DEBUG)

# Public URLs used in share links, prompts and emails.
PFA_PUBLIC_URL = os.environ.get("PFA_PUBLIC_URL", "http://localhost:8010").rstrip("/")
PFA_WEB_URL = os.environ.get("PFA_WEB_URL", "http://localhost:5273").rstrip("/")


def _loopback_only(public_url: str, web_url: str) -> bool:
    """Only a single-machine configuration can grant unauthenticated owner access.

    Compose passes the host-side binding. A production process with no declared binding
    needs sign-in, even if the public URL is still the localhost placeholder.
    """
    if env_bool("DJANGO_BEHIND_PROXY"):
        return False
    bind = os.environ.get("PFA_BIND", "127.0.0.1" if DEBUG else "")
    if bind not in ("127.0.0.1", "::1", "[::1]"):
        return False
    return all(urlparse(url).hostname in ("localhost", "127.0.0.1", "::1") for url in (public_url, web_url))


PFA_LOOPBACK_ONLY = _loopback_only(PFA_PUBLIC_URL, PFA_WEB_URL)
PFA_LOCAL_MODE = PFA_LOOPBACK_ONLY and env_bool("PFA_LOCAL_MODE", True)


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}" if p.scheme and p.netloc else ""


# The public and web addresses are always allowed, so setting PFA_PUBLIC_URL is enough for a deploy
# (localhost stays allowed for health checks from inside the container).
ALLOWED_HOSTS = list(dict.fromkeys(
    env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],server,testserver")
    + [h for h in (urlparse(PFA_PUBLIC_URL).hostname, urlparse(PFA_WEB_URL).hostname) if h]
    + ["localhost", "127.0.0.1"]
))
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(
    env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5273,http://127.0.0.1:5273,http://localhost:8010")
    + [o for o in (_origin(PFA_PUBLIC_URL), _origin(PFA_WEB_URL)) if o]
))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "accounts",
    "films",
    "rendering",
    "integrations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "pfa_server.middleware.RefuseNulMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "pfa_server.urls"
WSGI_APPLICATION = "pfa_server.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # The agent wheel ships shared controls for the web app and offline viewers.
        "DIRS": [BASE_DIR / "templates", Path(pfa.__file__).parent / "assets"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": dj_database_url.parse(
        os.environ.get("DATABASE_URL", f"sqlite:///{VAR_DIR / 'db.sqlite3'}"),
        conn_max_age=int(os.environ.get("DB_CONN_MAX_AGE", "60")),
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = Path(os.environ.get("PFA_STATIC_ROOT", VAR_DIR / "static"))
WEB_DIST = Path(os.environ.get("PFA_WEB_DIST", BASE_DIR.parent / "web" / "dist"))
# The built React app (web/dist) is served from the site root; unknown paths fall back to index.html.
WHITENOISE_ROOT = WEB_DIST if WEB_DIST.exists() else None
MEDIA_ROOT = Path(os.environ.get("PFA_MEDIA_ROOT", VAR_DIR / "media"))
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
# Served by films.public.media, which checks workspace membership (never a public static dir).
MEDIA_URL = "/media/"
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
PFA_MAX_COURSE_BYTES = int(os.environ.get("PFA_MAX_COURSE_BYTES") or 512 * 1024 * 1024)
PFA_MAX_FOOTAGE_BYTES = int(os.environ.get("PFA_MAX_FOOTAGE_BYTES", str(800 * 1024 * 1024)))
# The `pfa` agent that install.sh installs: this server's own wheel in PFA_DIST_DIR (built by
# `manage.py build_agent_wheel`), unless PFA_AGENT_PACKAGE names another (e.g. a PyPI release).
PFA_DIST_DIR = Path(os.environ.get("PFA_DIST_DIR", VAR_DIR / "dist"))
PFA_AGENT_PACKAGE = os.environ.get("PFA_AGENT_PACKAGE", "")
PFA_UPLOADS_PER_HOUR = int(os.environ.get("PFA_UPLOADS_PER_HOUR", "12"))
# Connected docs are read again this often, so a changed section flags its films by itself (0: only on request).
PFA_DOCS_REFRESH_HOURS = float(os.environ.get("PFA_DOCS_REFRESH_HOURS") or 24)

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# Secure cookies whenever the site is served over https (a browser drops them on plain http).
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", PFA_PUBLIC_URL.startswith("https://"))
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"  # embeds opt out per view
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if env_bool("DJANGO_BEHIND_PROXY") else None
# HTTPS hardening for a deploy behind TLS (docs/self-hosting.md). Off by default so a fresh install
# on http://localhost keeps working. Behind a proxy, DJANGO_BEHIND_PROXY must be on too, or the
# redirect never sees the request as https.
SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT")
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health$"]  # the container's own health check speaks plain http
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS") or 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS")
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.auth.BearerTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "accounts.auth.LocalModeAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PARSER_CLASSES": [
        "pfa_server.parsers.ObjectJSONParser",
        "pfa_server.parsers.CheckedFormParser",
        "pfa_server.parsers.CheckedMultiPartParser",
    ],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": "120/min", "signup": "10/hour", "verify": "30/hour"},
    "EXCEPTION_HANDLER": "pfa_server.errors.exception_handler",
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
    # The API only speaks JSON, and ?format= is ours (docs/embeds?format=mdx), not a renderer switch:
    # with DRF's default, ?format=mdx found no renderer and answered 404.
    "URL_FORMAT_OVERRIDE": None,
}

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL, "KEY_PREFIX": "pfa"}
        if not env_bool("PFA_LOCMEM_CACHE")
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    )
}

# Celery: RabbitMQ is the broker, Redis stores results.
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "amqp://guest:guest@localhost:5672//")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", REDIS_URL)
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER")
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_DEFAULT_QUEUE = "pfa"
# Fail fast when the broker is down: integrations.queue.enqueue then runs the task in-process.
CELERY_TASK_PUBLISH_RETRY_POLICY = {"max_retries": 1, "interval_start": 0, "interval_step": 0.5, "interval_max": 0.5}
CELERY_BROKER_CONNECTION_TIMEOUT = float(os.environ.get("CELERY_BROKER_CONNECTION_TIMEOUT", "3"))
CELERY_BEAT_SCHEDULE = {
    "dispatch-due-posts": {"task": "integrations.tasks.dispatch_due_posts", "schedule": 60.0},
    "purge-trash": {"task": "integrations.tasks.purge_trash", "schedule": 3600.0},
    "expire-requests": {"task": "integrations.tasks.expire_stale_requests", "schedule": 300.0},
    "expire-runner-jobs": {"task": "integrations.tasks.expire_runner_jobs", "schedule": 120.0},
    "refresh-docs": {"task": "integrations.tasks.refresh_docs", "schedule": 3600.0},
}

# Temporal renders films.
TEMPORAL_ADDRESS = os.environ.get("TEMPORAL_ADDRESS", "localhost:7233")
TEMPORAL_NAMESPACE = os.environ.get("TEMPORAL_NAMESPACE", "default")
TEMPORAL_TASK_QUEUE = os.environ.get("TEMPORAL_TASK_QUEUE", "pfa-render")
# "temporal" in every real deploy; "inline" renders in-process (tests, quick hacking).
PFA_RENDER_BACKEND = os.environ.get("PFA_RENDER_BACKEND", "temporal")
PFA_TTS = os.environ.get("PFA_TTS", "auto")  # auto | edge | say | espeak | silent
PFA_RENDER_PARALLELISM = int(os.environ.get("PFA_RENDER_PARALLELISM", "4"))
PFA_ALLOW_PRIVATE_FETCH = env_bool("PFA_ALLOW_PRIVATE_FETCH", DEBUG)
# Set the cards and captions in the brand's own fonts, fetched from Google Fonts and cached.
PFA_BRAND_FONTS = env_bool("PFA_BRAND_FONTS", True)

EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "product-film-ai <films@localhost>")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
    "loggers": {"django.server": {"level": "WARNING"}},
}
