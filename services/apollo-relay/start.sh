#!/usr/bin/env bash
# Apollo/Moonlight WebSocket relay (wstunnel server) behind the WorkBuddy share gateway.
# PC connects outbound with reverse tunnels exposing Apollo on sandbox loopback:
#   TCP 47984/47989/48010, UDP 47998/47999/48000/48002
# Phone connects outbound and forwards a local address (default 10.66.66.2) to those ports.
# Public path: /apollo-relay (see services/routes.d/apollo-relay.conf). No EasyTier needed.
set -euo pipefail

APP_DIR="${APOLLO_RELAY_APP_DIR:-/workspace/apollo-relay}"
ENV_FILE="${APOLLO_RELAY_ENV_FILE:-/workspace/etc/apollo-relay.env}"
WS_HOST="${APOLLO_RELAY_WS_HOST:-127.0.0.1}"
WS_PORT="${APOLLO_RELAY_WS_PORT:-21130}"
PATH_PREFIX="${APOLLO_RELAY_PATH_PREFIX:-apollo-relay}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi
APP_DIR="${APOLLO_RELAY_APP_DIR:-$APP_DIR}"
WS_HOST="${APOLLO_RELAY_WS_HOST:-$WS_HOST}"
WS_PORT="${APOLLO_RELAY_WS_PORT:-$WS_PORT}"
PATH_PREFIX="${APOLLO_RELAY_PATH_PREFIX:-$PATH_PREFIX}"
BIN="$APP_DIR/wstunnel"

if [[ ! -x "$BIN" ]]; then
  echo "apollo-relay: $BIN not found; skipping start" >&2
  exit 0
fi
mkdir -p "$APP_DIR"

if ! pgrep -f "^${BIN} server( |$)" >/dev/null 2>&1; then
  echo "starting apollo-relay wstunnel server..."
  nohup setsid "$BIN" server \
    --log-lvl INFO \
    --websocket-ping-frequency 10s \
    --remote-to-local-server-idle-timeout 720h \
    --restrict-http-upgrade-path-prefix "$PATH_PREFIX" \
    "ws://${WS_HOST}:${WS_PORT}" >>"$APP_DIR/wstunnel.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/wstunnel.pid"
fi
