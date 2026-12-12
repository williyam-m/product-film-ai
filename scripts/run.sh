#!/usr/bin/env bash
# Run one stack process with the repo's env: scripts/run.sh api|worker|celery|beat
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PY:-$ROOT/.venv/bin/python}"
if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; else set -a; . "$ROOT/.env.example"; set +a; fi
cd "$ROOT/server"
case "${1:-}" in
  api)    "$PY" manage.py migrate --noinput && exec "$PY" manage.py runserver 127.0.0.1:8010 ;;
  worker) exec "$PY" manage.py run_render_worker ;;
  celery) exec "$PY" -m celery -A pfa_server worker -l info -Q pfa --concurrency 2 ;;
  beat)   exec "$PY" -m celery -A pfa_server beat -l warning -s var/celerybeat-schedule ;;
  manage) shift; exec "$PY" manage.py "$@" ;;
  *) echo "usage: scripts/run.sh api|worker|celery|beat|manage <args>" >&2; exit 2 ;;
esac
