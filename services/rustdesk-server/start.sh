#!/usr/bin/env bash
# Ensure RustDesk self-hosted ID/rendezvous (hbbs) and relay (hbbr) servers are running.
# Clients reach hbbs/hbbr over WebSocket through the share gateway:
# /rustdesk-id -> hbbs 21118, /rustdesk-relay -> hbbr 21119 (see services/routes.d/rustdesk-server.conf).
# Raw TCP/UDP ports (21115/21116/21117/21118/21119) remain bound on 0.0.0.0 for EasyTier fallback.
set -euo pipefail

APP_DIR="${RUSTDESK_SERVER_APP_DIR:-/workspace/rustdesk-server}"
ENV_FILE="${RUSTDESK_SERVER_ENV_FILE:-/workspace/etc/rustdesk-server.env}"
RELAY_HOST="${RUSTDESK_SERVER_RELAY_HOST:-10.26.26.4}"
HBBS_PORT="${RUSTDESK_SERVER_HBBS_PORT:-21116}"
HBBR_PORT="${RUSTDESK_SERVER_HBBR_PORT:-21117}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

APP_DIR="${RUSTDESK_SERVER_APP_DIR:-$APP_DIR}"
RELAY_HOST="${RUSTDESK_SERVER_RELAY_HOST:-$RELAY_HOST}"
HBBS_PORT="${RUSTDESK_SERVER_HBBS_PORT:-$HBBS_PORT}"
HBBR_PORT="${RUSTDESK_SERVER_HBBR_PORT:-$HBBR_PORT}"
DATA_DIR="${RUSTDESK_SERVER_DATA_DIR:-$APP_DIR/data}"
HBBS="$APP_DIR/hbbs"
HBBR="$APP_DIR/hbbr"

if [[ ! -x "$HBBS" || ! -x "$HBBR" ]]; then
  exit 0
fi

mkdir -p "$APP_DIR" "$DATA_DIR"

if ! pgrep -f "^${APP_DIR}/hbbs( |$)" >/dev/null 2>&1; then
  echo "starting rustdesk hbbs..."
  (
    cd "$DATA_DIR"
    nohup setsid "$HBBS" -r "${RELAY_HOST}:${HBBR_PORT}" >>"$APP_DIR/hbbs.log" 2>&1 </dev/null &
    echo $! >"$APP_DIR/hbbs.pid"
  )
fi

if ! pgrep -f "^${APP_DIR}/hbbr( |$)" >/dev/null 2>&1; then
  echo "starting rustdesk hbbr..."
  (
    cd "$DATA_DIR"
    nohup setsid "$HBBR" -p "$HBBR_PORT" >>"$APP_DIR/hbbr.log" 2>&1 </dev/null &
    echo $! >"$APP_DIR/hbbr.pid"
  )
fi
