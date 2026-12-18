#!/usr/bin/env bash
# Checks that must pass before a commit goes live. Runs in the app folder.
# Keep them fast and offline: this runs on every merge into main.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"

if [ -f pyproject.toml ]; then
  status=0
  uv run pytest -q || status=$?
  # pytest exits with 5 when it finds no tests. That is fine at the start.
  if [ "$status" -ne 0 ] && [ "$status" -ne 5 ]; then
    exit "$status"
  fi
fi
