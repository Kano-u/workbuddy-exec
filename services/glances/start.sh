#!/usr/bin/env bash
# Ensure Glances (127.0.0.1:61208, public /glances/) is running.
set -euo pipefail

APP_DIR="${GLANCES_APP_DIR:-/workspace/glances}"
ENV_FILE="${GLANCES_ENV_FILE:-/workspace/etc/glances.env}"
PORT="${GLANCES_PORT:-61208}"
BIND="${GLANCES_BIND:-127.0.0.1}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

# env file may override wb.env values
APP_DIR="${GLANCES_APP_DIR:-$APP_DIR}"
PORT="${GLANCES_PORT:-$PORT}"
BIND="${GLANCES_BIND:-$BIND}"
BIN="${GLANCES_BIN:-$APP_DIR/venv/bin/glances}"
CONFIG="${GLANCES_CONFIG:-$APP_DIR/glances.conf}"

if [[ ! -x "$BIN" ]]; then
  exit 0
fi

if [[ -z "${SANDBOX_HOST:-}" && -f /workspace/etc/wb.env ]]; then
  SANDBOX_HOST="$(sed -n 's/^SANDBOX_HOST=//p' /workspace/etc/wb.env | tail -n 1)"
fi

# nginx forwards Host: <SANDBOX_HOST>; bound to loopback Glances otherwise only
# answers localhost/127.0.0.1. Allow the public host and loopback names.
export GLANCES_OUTPUTS__WEBUI_ALLOWED_HOSTS="${GLANCES_WEBUI_ALLOWED_HOSTS:-${SANDBOX_HOST:-localhost},127.0.0.1,localhost}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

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
  echo "starting glances..."
  mkdir -p "$APP_DIR"
  if [[ ! -f "$CONFIG" && -f "$SCRIPT_DIR/glances.conf" ]]; then
    cp "$SCRIPT_DIR/glances.conf" "$CONFIG"
  fi
  cd "$APP_DIR"
  nohup "$BIN" -w -B "$BIND" -p "$PORT" -C "$CONFIG" >>"$APP_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/run.pid"
fi
