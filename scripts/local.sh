#!/usr/bin/env bash
# Run product-film-ai on this machine: one process, no Docker, Redis, RabbitMQ or Temporal,
# and no token or sign-in (local mode). Films render in the server process.
#   scripts/local.sh              http://localhost:8010 (web app and API on the same address)
#   PFA_PORT=8099 scripts/local.sh
# Data lives in server/var (SQLite database and media). Needs Python 3.11+, ffmpeg and Node
# (Node only to build the web app the first time).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
PORT="${PFA_PORT:-8010}"

if [ ! -x "$ROOT/.venv/bin/python" ]; then
  echo "==> Creating .venv"
  python3 -m venv "$ROOT/.venv"
  "$ROOT/.venv/bin/pip" install -q -r server/requirements.txt -e "./agent[agent]"
fi
PY="${PY:-$ROOT/.venv/bin/python}"
command -v ffmpeg >/dev/null || { echo "ffmpeg is needed to render films (brew install ffmpeg)." >&2; exit 1; }

if [ ! -f web/dist/index.html ] || [ -n "$(find agent/pfa/assets/ui web/src web/public web/index.html web/package-lock.json docs/film -newer web/dist/index.html -print -quit)" ]; then
  echo "==> Building the web app"
  (cd web
    if [ ! -d node_modules ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then npm ci --silent; fi
    npm run build --silent
  )
fi

export DJANGO_DEBUG="${DJANGO_DEBUG:-true}"
export PFA_BIND=127.0.0.1
export PFA_LOCAL_MODE=true
export PFA_RENDER_BACKEND="${PFA_RENDER_BACKEND:-inline}"
export PFA_LOCMEM_CACHE=true
export CELERY_TASK_ALWAYS_EAGER=true
export PFA_PUBLIC_URL="http://localhost:$PORT"
export PFA_WEB_URL="http://localhost:$PORT"

cd server
"$PY" manage.py migrate --noinput >/dev/null
echo "==> product-film-ai on http://localhost:$PORT (local mode: no sign-in, no token)"
[ "$PORT" = 8010 ] || echo "    Point pfa at it: export PFA_API_URL=http://localhost:$PORT"
# Local mode trusts anyone who can reach the port: keep it on this machine.
exec "$PY" manage.py runserver "127.0.0.1:$PORT" --noreload
