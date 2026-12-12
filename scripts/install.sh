#!/usr/bin/env bash
# product-film-ai installer: the `pfa` CLI + MCP server, Chromium for the recorder, and
# your coding agents' MCP config. Served by your product-film-ai server, which fills in its
# own address and the agent package that matches it.
#   curl -fsSL {{PUBLIC_URL}}/install.sh | bash
#   curl -fsSL {{PUBLIC_URL}}/install.sh | PFA_TOKEN=pfa_... bash
#   PFA_PACKAGE=./agent bash scripts/install.sh      (from a checkout)
set -euo pipefail

API_URL="${PFA_API_URL:-{{PUBLIC_URL}}}"
PKG="${PFA_PACKAGE:-{{AGENT_PACKAGE}}}"
case "$API_URL" in *"{{"*) API_URL="http://localhost:8010" ;; esac
case "$PKG" in *"{{"*) PKG="product-film-ai[agent]" ;; esac

say() { printf '\033[1;38;5;208m==>\033[0m %s\n' "$*"; }

command -v python3 >/dev/null || { echo "python3 (3.11+) is required." >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || { echo "Python 3.11+ is required." >&2; exit 1; }
command -v ffmpeg >/dev/null || echo "Warning: ffmpeg is not installed (brew install ffmpeg / apt install ffmpeg)." >&2

if command -v pipx >/dev/null; then
  say "Installing $PKG with pipx"
  pipx install --force "$PKG"
  PY="$(pipx environment --value PIPX_LOCAL_VENVS)/product-film-ai/bin/python"
else
  say "Installing $PKG into ~/.pfa/venv"
  python3 -m venv "$HOME/.pfa/venv"
  "$HOME/.pfa/venv/bin/pip" install -q --upgrade pip "$PKG"
  PY="$HOME/.pfa/venv/bin/python"
  mkdir -p "$HOME/.local/bin"
  ln -sf "$HOME/.pfa/venv/bin/pfa" "$HOME/.local/bin/pfa"
fi

say "Installing Chromium for the recorder"
"$PY" -m pfa install-browser

say "Configuring your coding agents"
if [ -n "${PFA_TOKEN:-}" ]; then
  "$PY" -m pfa install --token "$PFA_TOKEN" --api-url "$API_URL"
else
  "$PY" -m pfa install --api-url "$API_URL"
fi
say "Done. Reload your MCP servers and ask your agent: Use product-film-ai to record a film of <a feature>."
