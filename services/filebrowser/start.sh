#!/usr/bin/env bash
# Ensure FileBrowser Quantum (127.0.0.1:8080, public /filebrowser/) is running.
set -euo pipefail

APP_DIR="${FILEBROWSER_APP_DIR:-/workspace/filebrowser}"
ENV_FILE="${FILEBROWSER_ENV_FILE:-/workspace/etc/filebrowser.env}"
PORT="${FILEBROWSER_PORT:-8080}"
BASE_URL="${FILEBROWSER_BASE_URL:-/filebrowser}"
ROOT="${FILEBROWSER_ROOT:-/workspace}"
DATA_DIR="${FILEBROWSER_DATA_DIR:-/workspace/filebrowser/data}"
ADMIN_USER="${FILEBROWSER_ADMIN_USER:-admin}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

# env file may override wb.env values
APP_DIR="${FILEBROWSER_APP_DIR:-$APP_DIR}"
PORT="${FILEBROWSER_PORT:-$PORT}"
BASE_URL="${FILEBROWSER_BASE_URL:-$BASE_URL}"
ROOT="${FILEBROWSER_ROOT:-$ROOT}"
DATA_DIR="${FILEBROWSER_DATA_DIR:-$DATA_DIR}"
ADMIN_USER="${FILEBROWSER_ADMIN_USER:-$ADMIN_USER}"
CONFIG="${FILEBROWSER_CONFIG:-$APP_DIR/config.yaml}"

if [[ ! -x "$APP_DIR/filebrowser" ]]; then
  exit 0
fi

if [[ -z "${SANDBOX_HOST:-}" && -f /workspace/etc/wb.env ]]; then
  SANDBOX_HOST="$(sed -n 's/^SANDBOX_HOST=//p' /workspace/etc/wb.env | tail -n 1)"
fi

# HTTP port and sub-path are expanded from env in config.yaml.
export FILEBROWSER_PORT="$PORT"
export FILEBROWSER_BASE_URL="$BASE_URL"
export FILEBROWSER_ROOT="$ROOT"
export FILEBROWSER_DATA_DIR="$DATA_DIR"
export FILEBROWSER_ADMIN_USER="$ADMIN_USER"
# v2.1.0 joins externalUrl + baseURL; keep externalUrl host-only without trailing slash.
export FILEBROWSER_EXTERNAL_URL="${FILEBROWSER_EXTERNAL_URL:-${PUBLIC_SCHEME:-https}://${SANDBOX_HOST:-localhost}}"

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
  echo "starting filebrowser..."
  mkdir -p "$DATA_DIR"
  if [[ ! -f "$CONFIG" && -f "$SCRIPT_DIR/config.yaml" ]]; then
    cp "$SCRIPT_DIR/config.yaml" "$CONFIG"
  fi
  cd "$APP_DIR"
  nohup ./filebrowser -c "$CONFIG" >>"$APP_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/run.pid"
fi
