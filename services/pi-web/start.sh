#!/usr/bin/env bash
# Ensure pi-web (127.0.0.1:30141, public /pi/) is running.
set -euo pipefail

APP_DIR="${PI_WEB_APP_DIR:-/workspace/pi-web/app}"
ENV_FILE="${PI_WEB_ENV_FILE:-/workspace/etc/pi-web.env}"
PORT="${PI_WEB_PORT:-30141}"
BIND="${PI_WEB_HOST:-127.0.0.1}"
BASE_PATH="${PI_WEB_BASE_PATH:-/pi}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

# env file may override wb.env values
APP_DIR="${PI_WEB_APP_DIR:-$APP_DIR}"
ROOT_DIR="${PI_WEB_ROOT_DIR:-$(dirname "$APP_DIR")}"
PORT="${PI_WEB_PORT:-$PORT}"
BIND="${PI_WEB_HOST:-$BIND}"
BASE_PATH="${PI_WEB_BASE_PATH:-$BASE_PATH}"
AGENT_DIR="${PI_CODING_AGENT_DIR:-$ROOT_DIR/agent}"
HOME_DIR="${PI_WEB_HOME:-$ROOT_DIR/home}"

# Built app only (source/build in /workspace/pi-web/app; see build.sh).
if [[ ! -f "$APP_DIR/bin/pi-web.js" || ! -f "$APP_DIR/.next/BUILD_ID" ]]; then
  exit 0
fi

# boot.sh may run without nvm's node on PATH; resolve it explicitly and put it
# in the child PATH so pi's terminal/agent tools can spawn node and npm.
NODE_BIN="${NODE_BIN:-}"
if [[ -z "$NODE_BIN" ]]; then
  NODE_BIN="$(command -v node 2>/dev/null || true)"
fi
if [[ -z "$NODE_BIN" ]]; then
  for candidate in /root/.nvm/versions/node/*/bin/node /usr/local/bin/node /usr/bin/node; do
    if [[ -x "$candidate" ]]; then
      NODE_BIN="$candidate"
      break
    fi
  done
fi
if [[ -z "$NODE_BIN" || ! -x "$NODE_BIN" ]]; then
  exit 0
fi
NODE_DIR="$(dirname "$NODE_BIN")"

if [[ -z "${SANDBOX_HOST:-}" && -f /workspace/etc/wb.env ]]; then
  SANDBOX_HOST="$(sed -n 's/^SANDBOX_HOST=//p' /workspace/etc/wb.env | tail -n 1)"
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

# Seed missing Pi config from templates (never overwrite user edits). models.json
# adds the WorkBuddy provider (wb2api at 127.0.0.1:7863/v1, key read from its
# config.json at request time); settings.json picks the startup model.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$AGENT_DIR"
for template in models.json settings.json; do
  if [[ -f "$SCRIPT_DIR/$template" && ! -e "$AGENT_DIR/$template" ]]; then
    cp "$SCRIPT_DIR/$template" "$AGENT_DIR/$template"
    chmod 600 "$AGENT_DIR/$template"
  fi
done

if ! port_open; then
  echo "starting pi-web..."
  mkdir -p "$ROOT_DIR" "$AGENT_DIR" "$HOME_DIR"
  cd "$APP_DIR"
  # No PI_WEB_PASSWORD: the sharecode gateway is the perimeter (same as other
  # sandbox services); the gateway also replaces Authorization, so Basic Auth
  # could not pass through anyway. Sub-path: PI_WEB_BASE_PATH=/pi is baked into
  # the build (basePath=/pi) and read at start by next.config.ts.
  env \
    HOME="$HOME_DIR" \
    PATH="$NODE_DIR:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    PI_WEB_HOSTNAME="$BIND" \
    PI_WEB_ALLOWED_HOSTS="${PI_WEB_ALLOWED_HOSTS:-${SANDBOX_HOST:-localhost},127.0.0.1,localhost}" \
    PI_WEB_BASE_PATH="$BASE_PATH" \
    NEXT_PUBLIC_BASE_PATH="$BASE_PATH" \
    PI_WEB_NO_OPEN=1 \
    PI_WEB_SKIP_VERSION_CHECK="${PI_WEB_SKIP_VERSION_CHECK:-1}" \
    PI_CODING_AGENT_DIR="$AGENT_DIR" \
    nohup "$NODE_BIN" bin/pi-web.js --port "$PORT" --hostname "$BIND" --no-open \
    >>"$ROOT_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$ROOT_DIR/run.pid"
fi
