#!/usr/bin/env bash
# Run the whole stack natively for development (Temporal dev server must be installed,
# Redis and RabbitMQ come from Docker unless already running).
#   scripts/dev.sh           start everything (Ctrl+C stops it all)
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
PY="${PY:-$ROOT/.venv/bin/python}"

if [ -f .env ]; then set -a; . ./.env; set +a; else set -a; . ./.env.example; set +a; fi

pids=()
cleanup() { for p in "${pids[@]}"; do kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT INT TERM

if ! nc -z localhost 6390 2>/dev/null; then docker run -d --rm --name pfa-dev-redis -p 127.0.0.1:6390:6379 redis:7-alpine >/dev/null; fi
if ! nc -z localhost 5672 2>/dev/null; then docker run -d --rm --name pfa-dev-rabbit -p 127.0.0.1:5672:5672 -p 127.0.0.1:15672:15672 rabbitmq:4-management-alpine >/dev/null; fi
if ! nc -z localhost 7233 2>/dev/null; then
  mkdir -p server/var
  temporal server start-dev --port 7233 --ui-port 8233 --db-filename server/var/temporal.db --log-level warn & pids+=($!)
fi

cd server
"$PY" manage.py migrate --noinput
"$PY" manage.py runserver 127.0.0.1:8010 & pids+=($!)
"$PY" manage.py run_render_worker & pids+=($!)
"$PY" -m celery -A pfa_server worker -l info -Q pfa --concurrency 2 & pids+=($!)
"$PY" -m celery -A pfa_server beat -l warning -s var/celerybeat-schedule & pids+=($!)
cd ../web
npm run dev -- --port 5273 --host 127.0.0.1 & pids+=($!)
wait
