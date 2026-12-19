#!/usr/bin/env bash
# Boot/watch this sandbox's services + the generic wb-connect stack.
#
#   bash scripts/boot.sh          # one-shot: ensure services + stack
#   bash scripts/boot.sh watch    # loop; suitable for WorkBuddy publish start-cmd
#
# Services owned by this repo (started here if present):
#   easytier /workspace/easytier/start.sh   -> virtual net 10.26.26.4
#   wb2api  /workspace/wb2api/wb2api        -> 127.0.0.1:7863
#   dsh     /workspace/dsh/start-web.sh     -> 127.0.0.1:3080
# Reverse proxy + control plane live in wb-connect (WB_CONNECT_DIR).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="${WB_STACK_CONFIG:-/workspace/etc/wb.env}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ ! -f "$CONFIG" ]]; then
  echo "ERROR: missing config $CONFIG; run scripts/bootstrap.sh first." >&2
  exit 1
fi

# Export config values for wb-connect and upstream scripts. The config uses
# simple KEY=VALUE lines with no shell syntax.
set -a
# shellcheck disable=SC1090
. "$CONFIG"
set +a

WB_CONNECT_DIR="${WB_CONNECT_DIR:-/workspace/wb-connect}"
if [[ ! -d "$WB_CONNECT_DIR" && -d "$ROOT_DIR/../wb-connect" ]]; then
  WB_CONNECT_DIR="$(cd "$ROOT_DIR/../wb-connect" && pwd)"
fi
export WB_CONNECT_DIR
if [[ ! -f "$WB_CONNECT_DIR/bin/wbstack" ]]; then
  echo "ERROR: wb-connect not found at $WB_CONNECT_DIR (set WB_CONNECT_DIR)." >&2
  exit 1
fi

port_open() {
  local port="$1"
  "$PYTHON_BIN" - "$port" <<'PY'
import socket, sys
try:
    with socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=0.5):
        pass
except OSError:
    sys.exit(1)
PY
}

ensure_upstreams() {
  if [[ -f /workspace/easytier/start.sh ]] && ! pgrep -x easytier-core >/dev/null 2>&1; then
    echo "starting easytier..."
    nohup bash /workspace/easytier/start.sh >>/workspace/easytier/easytier.log 2>&1 </dev/null &
  fi
  if [[ -x /workspace/wb2api/wb2api ]] && ! port_open "${WB2API_PORT:-7863}"; then
    echo "starting wb2api..."
    (
      cd /workspace/wb2api
      nohup ./wb2api >>/workspace/wb2api/run.log 2>&1 &
      echo $! >/workspace/wb2api/wb2api.pid
    )
  fi
  if [[ -x /workspace/dsh/start-web.sh ]] && ! port_open "${DSH_PORT:-3080}"; then
    echo "starting dsh..."
    nohup bash /workspace/dsh/start-web.sh >>/workspace/dsh/boot.log 2>&1 </dev/null &
  fi
  local wemp_start="$ROOT_DIR/services/we-mp-rss/start.sh"
  if [[ -f "$wemp_start" ]]; then
    bash "$wemp_start" || true
    if [[ -f /workspace/etc/wemp.env ]] && ! grep -q '^ROOT_CONF_FILE=' "$CONFIG"; then
      echo "ROOT_CONF_FILE=/workspace/etc/wemp-root.conf" >>"$CONFIG"
    fi
  fi
  local beszel_start="$ROOT_DIR/services/beszel/start.sh"
  if [[ -f "$beszel_start" ]]; then
    bash "$beszel_start" || true
  fi
  local homepage_start="$ROOT_DIR/services/homepage/start.sh"
  if [[ -f "$homepage_start" ]]; then
    bash "$homepage_start" || true
  fi
}

ensure_stack() {
  if [[ ! -x "$WB_CONNECT_DIR/connect/bin/wbexec" || ! -x "$WB_CONNECT_DIR/connect/bin/edge-helper" ]]; then
    bash "$WB_CONNECT_DIR/scripts/build-go.sh" >/dev/null
  fi
  "$PYTHON_BIN" "$WB_CONNECT_DIR/bin/wbstack" --config "$CONFIG" start >/dev/null
}

if [[ "${1:-}" == "watch" ]]; then
  while true; do
    ensure_upstreams || true
    ensure_stack || true
    sleep 30
  done
else
  ensure_upstreams || true
  ensure_stack
  "$PYTHON_BIN" "$WB_CONNECT_DIR/bin/wbstack" --config "$CONFIG" status
fi
