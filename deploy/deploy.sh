#!/usr/bin/env bash
# Puts the checked-out commit live on this machine.
#
# Called from the repository root by .github/workflows/deploy.yml, on the
# self-hosted runner. Order: update the files, install, build, run the
# checks, restart, ask the app whether it answers.
#
# If the build or the checks fail, the running version keeps running.
# If the new version does not answer, the previous commit goes back live.
# In both cases the script exits with 1, so the run turns red on GitHub.
set -euo pipefail

SRC="$(git rev-parse --show-toplevel)"
SHA="$(git -C "$SRC" rev-parse HEAD)"
ROOT="${ROSETTA_ROOT:-$HOME/services/Orbital-Rosetta}"
APP="$ROOT/app"
SHARED="$ROOT/shared"
PORT="${ROSETTA_PORT:-8010}"
SERVICE="orbital-rosetta"
UNIT_DIR="$HOME/.config/systemd/user"

export PATH="$HOME/.local/bin:$PATH"
# Needed to talk to the user's systemd from a background service.
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [ -s "$HOME/.nvm/nvm.sh" ]; then
  set +eu
  . "$HOME/.nvm/nvm.sh"
  set -eu
fi

say() { printf '\n== %s\n' "$*"; }

put_commit() {
  git -C "$APP" checkout --quiet --force --detach "$1"
}

# Tokens and data live outside the checkout, so no deployment can lose them.
link_shared() {
  mkdir -p "$SHARED/data" "$SHARED/results"
  if [ -f "$SHARED/config.json" ]; then
    ln -sfn "$SHARED/config.json" "$APP/config.json"
  fi
}

build() {
  cd "$APP"
  link_shared
  if [ -f pyproject.toml ]; then
    say "Python packages"
    uv sync
  fi
  if [ -f frontend/package.json ]; then
    say "Frontend"
    cd frontend
    local want have=""
    want="$(git -C "$APP" ls-tree HEAD frontend/package.json frontend/package-lock.json | sha256sum | cut -d' ' -f1)"
    if [ -f node_modules/.installed-for ]; then
      have="$(cat node_modules/.installed-for)"
    fi
    if [ "$want" != "$have" ]; then
      npm install --no-audit --no-fund
      echo "$want" > node_modules/.installed-for
    fi
    # Build next to the live files and swap, so the page never shows a
    # half-built state.
    rm -rf dist-next dist-old
    npm run build -- --outDir dist-next --emptyOutDir
    if [ -d dist ]; then mv dist dist-old; fi
    mv dist-next dist
    rm -rf dist-old
    cd "$APP"
  fi
}

checks() {
  cd "$APP"
  if [ -f deploy/check.sh ]; then
    say "Checks"
    bash deploy/check.sh
  fi
}

restart() {
  mkdir -p "$UNIT_DIR"
  if ! cmp -s "$APP/deploy/$SERVICE.service" "$UNIT_DIR/$SERVICE.service"; then
    cp "$APP/deploy/$SERVICE.service" "$UNIT_DIR/$SERVICE.service"
    systemctl --user daemon-reload
    systemctl --user enable --quiet "$SERVICE"
  fi
  systemctl --user reset-failed "$SERVICE" 2>/dev/null || true
  systemctl --user restart "$SERVICE"
}

healthy() {
  local i
  for i in $(seq 1 30); do
    if curl -fsS -o /dev/null --max-time 2 "http://127.0.0.1:$PORT/"; then
      return 0
    fi
    sleep 1
  done
  return 1
}

main() {
  say "Commit $SHA"
  if [ ! -d "$APP/.git" ]; then
    mkdir -p "$APP"
    git init --quiet "$APP"
  fi
  local previous
  previous="$(git -C "$APP" rev-parse --quiet --verify 'HEAD^{commit}' 2>/dev/null || true)"
  git -C "$APP" fetch --quiet --no-tags --update-shallow "$SRC" HEAD
  put_commit "$SHA"

  # errexit is not active inside "if" conditions, so the status is taken
  # from a subshell instead.
  local status=0 restarted=no
  set +e
  ( set -e; build; checks )
  status=$?
  set -e

  if [ "$status" -eq 0 ]; then
    say "Restart"
    restart
    restarted=yes
    if healthy; then
      say "Live on port $PORT: $SHA"
      return 0
    fi
    say "The new version does not answer on port $PORT"
    journalctl --user --unit "$SERVICE" --lines 40 --no-pager 2>/dev/null || true
  else
    say "Build or checks failed. The running version keeps running."
  fi

  if [ -n "$previous" ] && [ "$previous" != "$SHA" ]; then
    say "Going back to $previous"
    put_commit "$previous"
    set +e
    ( set -e; build )
    set -e
    if [ "$restarted" = yes ]; then
      restart
      if healthy; then
        say "The previous version is live again"
      else
        say "WARNING: the previous version does not answer either"
      fi
    fi
  fi
  return 1
}

main "$@"
