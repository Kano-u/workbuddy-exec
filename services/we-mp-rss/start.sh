#!/usr/bin/env bash
# Ensure WeRSS (we-mp-rss, 127.0.0.1:8001, public /rss/) is running.
set -euo pipefail

APP_DIR="${WEMP_APP_DIR:-/workspace/we-mp-rss}"
ENV_FILE="${WEMP_ENV_FILE:-/workspace/etc/wemp.env}"
PORT="${WEMP_PORT:-8001}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

# env file may override wb.env values
APP_DIR="${WEMP_APP_DIR:-$APP_DIR}"
PORT="${WEMP_PORT:-$PORT}"
VENV_PY="$APP_DIR/venv/bin/python"

if [[ ! -x "$VENV_PY" || ! -f "$APP_DIR/main.py" ]]; then
  exit 0
fi

port_open() {
  "$PYTHON_BIN" - "$PORT" <<'PY'
import socket, sys
try:
    socket.create_connection(("127.0.0.1", int(sys.argv[1])), 0.5).close()
except OSError:
    sys.exit(1)
PY
}

if ! port_open; then
  echo "starting we-mp-rss..."
  mkdir -p "$APP_DIR/data"
  if [[ ! -f "$APP_DIR/config.yaml" && -f "$APP_DIR/config.example.yaml" ]]; then
    cp "$APP_DIR/config.example.yaml" "$APP_DIR/config.yaml"
  fi
  cd "$APP_DIR"
  # Loopback only: main.py reads HOST (default 0.0.0.0); wemp.env sets 127.0.0.1.
  export HOST="${HOST:-127.0.0.1}"
  export PYTHONUNBUFFERED=1
  # driver/auth.py checks the dotted env name WE_RSS.AUTH (shell can't export it
  # directly), so map the shell-safe toggle WEMP_AUTH_REFRESH via env(1):
  # when True, start_auth_service schedules switch_account() daily at 00:00 to
  # re-open the WeChat platform with the saved token/cookie and refresh the session.
  REFRESH_AUTH="${WEMP_AUTH_REFRESH:-False}"
  if [[ "$REFRESH_AUTH" == "True" ]]; then
    echo "auth refresh task enabled (daily 09:23)"
  fi
  nohup env "WE_RSS.AUTH=${REFRESH_AUTH}" "$VENV_PY" main.py -job True -init True >>"$APP_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/run.pid"
fi
