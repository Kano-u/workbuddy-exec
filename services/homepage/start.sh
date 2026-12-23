#!/usr/bin/env bash
# Ensure Homepage (127.0.0.1:3005, public /homepage/) is running.
set -euo pipefail

APP_DIR="${HOMEPAGE_APP_DIR:-/workspace/homepage}"
ENV_FILE="${HOMEPAGE_ENV_FILE:-/workspace/etc/homepage.env}"
PORT="${HOMEPAGE_PORT:-3005}"
BASE_PATH="${HOMEPAGE_BASE_PATH:-/homepage}"
NODE_BIN="${NODE_BIN:-node}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

APP_DIR="${HOMEPAGE_APP_DIR:-$APP_DIR}"
PORT="${HOMEPAGE_PORT:-$PORT}"
BASE_PATH="${HOMEPAGE_BASE_PATH:-$BASE_PATH}"
CONFIG_DIR="${HOMEPAGE_CONFIG_DIR:-$APP_DIR/config}"

SERVER_JS="$APP_DIR/app/server.js"
if [[ ! -f "$SERVER_JS" ]]; then
  exit 0
fi

if [[ -z "${SANDBOX_HOST:-}" && -f /workspace/etc/wb.env ]]; then
  SANDBOX_HOST="$(sed -n 's/^SANDBOX_HOST=//p' /workspace/etc/wb.env | tail -n 1)"
fi

# Seed default config from repo templates (only missing files; never overwrite edits).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$CONFIG_DIR"
if [[ -d "$SCRIPT_DIR/config" ]]; then
  for f in "$SCRIPT_DIR/config/"*; do
    [[ -f "$f" ]] || continue
    b="$(basename "$f")"
    if [[ ! -e "$CONFIG_DIR/$b" ]]; then
      cp "$f" "$CONFIG_DIR/$b"
    fi
  done
fi
if [[ -d "$SCRIPT_DIR/icons" ]]; then
  mkdir -p "$APP_DIR/app/public/icons"
  cp -f "$SCRIPT_DIR/icons/"* "$APP_DIR/app/public/icons/" 2>/dev/null || true
fi

port_open() {
  python3 - "$PORT" <<'PY'
import socket, sys
try:
    socket.create_connection(("127.0.0.1", int(sys.argv[1])), 0.5).close()
except OSError:
    sys.exit(1)
PY
}

if ! port_open; then
  echo "starting homepage..."
  cd "$APP_DIR/app"
  ALLOWED_HOSTS="${HOMEPAGE_ALLOWED_HOSTS:-${SANDBOX_HOST:-localhost}}"
  env \
    NODE_ENV=production \
    PORT="$PORT" \
    HOSTNAME="127.0.0.1" \
    HOMEPAGE_CONFIG_DIR="$CONFIG_DIR" \
    HOMEPAGE_BASE_PATH="$BASE_PATH" \
    NEXT_PUBLIC_BASE_PATH="$BASE_PATH" \
    HOMEPAGE_ALLOWED_HOSTS="$ALLOWED_HOSTS" \
    nohup "$NODE_BIN" server.js >>"$APP_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/run.pid"
fi
