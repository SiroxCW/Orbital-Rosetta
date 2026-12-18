#!/usr/bin/env bash
# Starts the test instance. Called by the systemd service.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."
PORT="${ROSETTA_PORT:-8010}"

if [ -f backend/api/main.py ]; then
  exec .venv/bin/python -m uvicorn backend.api.main:app --host 127.0.0.1 --port "$PORT"
fi

# Until the app exists, serve a page that proves the deployment works.
exec python3 -m http.server "$PORT" --bind 127.0.0.1 --directory deploy/placeholder
