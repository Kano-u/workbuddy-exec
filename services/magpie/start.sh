#!/usr/bin/env bash
# Ensure magpie (yetone/magpie) gateway on 127.0.0.1:3425 is running, with the
# magpie web UI on 127.0.0.1:3430 when MAGPIE_WEB_KEY is set (`serve --web`).
# Provider: custom OpenAI-compatible `workbuddy2api` -> http://127.0.0.1:7863/v1
# (key read from /workspace/wb2api/config.json on first seed, then kept in
# /workspace/magpie/config/magpie/providers.json mode 600; all wb2api
# /v1/models exposed).
set -euo pipefail

APP_DIR="${MAGPIE_APP_DIR:-/workspace/magpie}"
ENV_FILE="${MAGPIE_ENV_FILE:-/workspace/etc/magpie.env}"
BIND="${MAGPIE_BIND:-127.0.0.1}"
PORT="${MAGPIE_PORT:-3425}"
WEB_PORT="${MAGPIE_WEB_PORT:-3430}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi
APP_DIR="${MAGPIE_APP_DIR:-$APP_DIR}"
BIND="${MAGPIE_BIND:-$BIND}"
PORT="${MAGPIE_PORT:-$PORT}"
WEB_PORT="${MAGPIE_WEB_PORT:-$WEB_PORT}"
WEB_KEY="${MAGPIE_WEB_KEY:-}"
BIN="${MAGPIE_BIN:-$APP_DIR/magpie}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$APP_DIR/config}"
CACHE_HOME="${XDG_CACHE_HOME:-$APP_DIR/cache}"
HOME_DIR="${MAGPIE_HOME_DIR:-$APP_DIR/home}"
RUN_DIR="$APP_DIR/run"
TRUST_PROXY="${MAGPIE_TRUST_PROXY:-1}"

# Public URLs behind the WorkBuddy share gateway + nginx sub-path:
#   gateway API: https://<SANDBOX_HOST>/magpie/v1
#   web UI:      https://<SANDBOX_HOST>/magpie/
if [[ -z "${SANDBOX_HOST:-}" && -f /workspace/etc/wb.env ]]; then
  SANDBOX_HOST="$(sed -n 's/^SANDBOX_HOST=//p' /workspace/etc/wb.env | tail -n 1)"
fi
SANDBOX_HOST="${SANDBOX_HOST:-localhost}"
MAGPIE_PUBLIC_URL="${MAGPIE_PUBLIC_URL:-https://${SANDBOX_HOST}/magpie}"
MAGPIE_WEB_URL="${MAGPIE_WEB_URL:-https://${SANDBOX_HOST}/magpie/}"

if [[ ! -x "$BIN" ]]; then
  echo "magpie: $BIN not found; skipping start"
  exit 0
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

if port_open; then
  exit 0
fi

mkdir -p "$CONFIG_HOME" "$CACHE_HOME" "$HOME_DIR" "$RUN_DIR"

mp() {
  env \
    HOME="$HOME_DIR" \
    XDG_CONFIG_HOME="$CONFIG_HOME" \
    XDG_CACHE_HOME="$CACHE_HOME" \
    MAGPIE_NO_ACCOUNTS=1 \
    DO_NOT_TRACK=1 \
    MAGPIE_TRUST_PROXY="$TRUST_PROXY" \
    "$BIN" "$@"
}

# First-run seed: add wb2api as a custom provider (no agent discovery/telemetry)
# and expose every model wb2api lists (provider add alone exposes only 24 of 62).
if [[ ! -f "$CONFIG_HOME/magpie/providers.json" && -f /workspace/wb2api/config.json ]]; then
  WB2API_KEY="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["api_key"])' /workspace/wb2api/config.json 2>/dev/null || true)"
  if [[ -n "$WB2API_KEY" ]]; then
    echo "seeding magpie provider workbuddy2api..."
    mp provider add workbuddy2api "url=http://127.0.0.1:${WB2API_PORT:-7863}/v1" "key=$WB2API_KEY" \
      >>"$RUN_DIR/serve.log" 2>&1 || true
    while IFS= read -r mid; do
      [[ -n "$mid" ]] && mp provider models workbuddy2api "+$mid" >>"$RUN_DIR/serve.log" 2>&1 || true
    done < <(python3 - "$WB2API_KEY" "${WB2API_PORT:-7863}" <<'PY' 2>/dev/null || true
import json, sys, urllib.request
req = urllib.request.Request(f"http://127.0.0.1:{sys.argv[2]}/v1/models",
                             headers={"Authorization": "Bearer " + sys.argv[1]})
with urllib.request.urlopen(req, timeout=10) as r:
    for m in json.load(r).get("data", []):
        print(m.get("id", ""))
PY
)
  fi
fi

if [[ -n "$WEB_KEY" ]]; then
  SERVE_ARGS=(serve "--web=${BIND}:${WEB_PORT}")
  echo "starting magpie gateway on ${BIND}:${PORT} + web on ${BIND}:${WEB_PORT}..."
else
  SERVE_ARGS=(serve)
  echo "starting magpie gateway on ${BIND}:${PORT}..."
fi
nohup setsid env \
  HOME="$HOME_DIR" \
  XDG_CONFIG_HOME="$CONFIG_HOME" \
  XDG_CACHE_HOME="$CACHE_HOME" \
  MAGPIE_NO_ACCOUNTS=1 \
  DO_NOT_TRACK=1 \
  MAGPIE_TRUST_PROXY="$TRUST_PROXY" \
  MAGPIE_ADDR="${BIND}:${PORT}" \
  MAGPIE_WEB_KEY="$WEB_KEY" \
  MAGPIE_WEB_URL="$MAGPIE_WEB_URL" \
  MAGPIE_PUBLIC_URL="$MAGPIE_PUBLIC_URL" \
  "$BIN" "${SERVE_ARGS[@]}" >>"$RUN_DIR/serve.log" 2>&1 </dev/null &
echo $! >"$RUN_DIR/magpie.pid"
