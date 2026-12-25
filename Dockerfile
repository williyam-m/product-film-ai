# syntax=docker/dockerfile:1
# The product-film-ai server image. The API and web app, the Temporal render worker and the
# Celery worker and beat all run from it; compose.yaml picks the command for each.

# ---- 1. The React web app (served by Django from the site root).
FROM node:22-bookworm-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
COPY agent/pfa/assets/ui/ /src/agent/pfa/assets/ui/
COPY docs/film/ /src/docs/film/
RUN npm run build

# ---- 2. The `pfa` agent wheel: install.sh hands it to coding agents' machines (and the server
#         imports its manifest schema and secret scanner).
FROM python:3.13-slim AS agent
WORKDIR /src
COPY agent/ agent/
RUN pip wheel --no-deps --no-cache-dir --disable-pip-version-check --wheel-dir /dist ./agent

# ---- 3. The server.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=pfa_server.settings \
    PFA_VAR_DIR=/data \
    PFA_STATIC_ROOT=/app/static \
    PFA_DIST_DIR=/app/dist \
    PFA_WEB_DIST=/app/web/dist \
    WEB_CONCURRENCY=2

# Use HTTPS for the Debian mirrors so builds work on networks that block plaintext HTTP.
# ffmpeg renders and espeak-ng narrates when the neural voices (edge-tts) cannot be reached.
RUN sed -i 's|http://deb.debian.org/|https://deb.debian.org/|g' /etc/apt/sources.list.d/debian.sources \
 && apt-get -o Acquire::Retries=3 update --error-on=any \
 && apt-get install -y --no-install-recommends ffmpeg espeak-ng \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app/server
COPY --from=agent /dist /app/dist
COPY server/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt /app/dist/product_film_ai-*.whl

COPY server/ ./
COPY docs/ /app/docs/
COPY scripts/install.sh /app/scripts/install.sh
COPY --from=web /src/web/dist /app/web/dist

# Admin static files into the image; /data (database files, media, renders) is a volume owned by
# the unprivileged user the processes run as.
RUN python manage.py collectstatic --noinput --verbosity 0 \
 && useradd --create-home --uid 10001 --shell /usr/sbin/nologin pfa \
 && mkdir -p /data \
 && chown -R pfa:pfa /data
USER pfa

# Compose passes the host binding. A standalone image defaults to authenticated access.
ENV PFA_BIND=0.0.0.0 \
    DJANGO_DEBUG=false \
    DJANGO_SECRET_KEY_FILE=/data/secret_key

EXPOSE 8010
# gthread workers: a coding agent's comment watch holds a request open for up to 25 s.
CMD ["gunicorn", "pfa_server.wsgi", "--bind", "0.0.0.0:8010", "--worker-class", "gthread", "--threads", "8", "--timeout", "300"]
