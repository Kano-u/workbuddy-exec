#!/usr/bin/env bash
# One-click deploy for workbuddy-exec on a WorkBuddy sandbox.
#
#   bash deploy.sh          # stop old instance, free port 3000, start server
#   bash deploy.sh start
#   bash deploy.sh restart
#   bash deploy.sh stop
#   bash deploy.sh status
#   bash deploy.sh logs
#
# Environment overrides:
#   WB_PORT=3000  WB_BIND=0.0.0.0  WB_WORKDIR=/workspace
#   WB_MAX_TIMEOUT=600  WB_MAX_OUTPUT=262144  WB_EXEC_TOKEN=
#   WB_STATE_DIR=./.state  WB_KILL_PORT=1  PYTHON_BIN=python3

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="${WB_STATE_DIR:-$ROOT_DIR/.state}"
PID_FILE="$STATE_DIR/server.pid"
LOG_FILE="$STATE_DIR/server.log"
PORT="${WB_PORT:-3000}"
BIND="${WB_BIND:-0.0.0.0}"
WORKDIR="${WB_WORKDIR:-/workspace}"
if [[ ! -d "$WORKDIR" ]]; then
  WORKDIR="$ROOT_DIR"
fi
MAX_TIMEOUT="${WB_MAX_TIMEOUT:-600}"
MAX_OUTPUT="${WB_MAX_OUTPUT:-262144}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

mkdir -p "$STATE_DIR"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "ERROR: $PYTHON_BIN not found (Python 3 is required)." >&2
  exit 1
fi

is_running() {
  local pid
  [[ -f "$PID_FILE" ]] || return 1
  pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  ps -p "$pid" -o args= 2>/dev/null | grep -Fq "server.py" || return 1
}

stop_server() {
  local pid
  if is_running; then
    pid="$(cat "$PID_FILE")"
    echo "Stopping workbuddy-exec (PID $pid)..."
    kill "$pid" 2>/dev/null || true
    for _ in {1..30}; do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
    if kill -0 "$pid" 2>/dev/null; then
      kill -9 "$pid" 2>/dev/null || true
    fi
  fi
  rm -f "$PID_FILE"
}

port_pids() {
  if command -v ss >/dev/null 2>&1; then
    ss -H -ltnp "sport = :${PORT}" 2>/dev/null \
      | grep -o 'pid=[0-9]*' \
      | cut -d= -f2 \
      | sort -u || true
  elif command -v lsof >/dev/null 2>&1; then
    lsof -t -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null | sort -u || true
  fi
}

free_port() {
  local pids pid comm
  pids="$(port_pids)"
  if [[ -z "$pids" ]]; then
    return 0
  fi

  for pid in $pids; do
    kill -0 "$pid" 2>/dev/null || continue
    comm="$(ps -p "$pid" -o comm= 2>/dev/null | tr -d ' ' || true)"
    case "$comm" in
      ttyd|nginx|wstunnel)
        echo "Stopping preview process on port ${PORT}: ${comm} (PID ${pid})"
        kill "$pid" 2>/dev/null || true
        ;;
      *)
        if [[ "${WB_KILL_PORT:-0}" == "1" ]]; then
          echo "WB_KILL_PORT=1: killing ${comm:-unknown} (PID ${pid}) on port ${PORT}"
          kill "$pid" 2>/dev/null || true
        else
          echo "ERROR: port ${PORT} is in use by ${comm:-unknown} (PID ${pid})." >&2
          echo "Set WB_KILL_PORT=1 to force-free the port, or use WB_PORT=<port>." >&2
          exit 1
        fi
        ;;
    esac
  done

  for _ in {1..25}; do
    pids="$(port_pids)"
    [[ -z "$pids" ]] && return 0
    sleep 0.1
  done

  # Last resort for known preview processes (or forced kills).
  for pid in $pids; do
    kill -0 "$pid" 2>/dev/null || continue
    comm="$(ps -p "$pid" -o comm= 2>/dev/null | tr -d ' ' || true)"
    if [[ "${WB_KILL_PORT:-0}" == "1" ]] || [[ "$comm" =~ ^(ttyd|nginx|wstunnel)$ ]]; then
      kill -9 "$pid" 2>/dev/null || true
    fi
  done
  sleep 0.3

  pids="$(port_pids)"
  if [[ -n "$pids" ]]; then
    echo "ERROR: port ${PORT} is still occupied (PIDs: ${pids})." >&2
    exit 1
  fi
}

wait_health() {
  "$PYTHON_BIN" - "$PORT" <<'PY'
import json
import sys
import time
import urllib.request

port = int(sys.argv[1])
deadline = time.time() + 8
last_error = "no response"
while time.time() < deadline:
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:%d/healthz" % port, timeout=1
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("ok"):
                print("Health OK: %s" % json.dumps(data, ensure_ascii=False))
                sys.exit(0)
    except Exception as exc:
        last_error = str(exc)
    time.sleep(0.2)
print("health check failed: %s" % last_error, file=sys.stderr)
sys.exit(1)
PY
}

start_server() {
  stop_server
  free_port

  echo "Starting workbuddy-exec on ${BIND}:${PORT} (workdir: ${WORKDIR})..."
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) starting ===" >>"$LOG_FILE"

  (
    export WB_PORT="$PORT"
    export WB_BIND="$BIND"
    export WB_WORKDIR="$WORKDIR"
    export WB_MAX_TIMEOUT="$MAX_TIMEOUT"
    export WB_MAX_OUTPUT="$MAX_OUTPUT"
    if [[ -n "${WB_EXEC_TOKEN:-}" ]]; then
      export WB_EXEC_TOKEN
    else
      unset WB_EXEC_TOKEN || true
    fi
    nohup "$PYTHON_BIN" "$ROOT_DIR/server.py" >>"$LOG_FILE" 2>&1 &
    echo $! >"$PID_FILE"
  )

  local pid
  pid="$(cat "$PID_FILE")"

  if ! wait_health; then
    echo "ERROR: server failed to start. Recent log:" >&2
    tail -n 30 "$LOG_FILE" >&2 || true
    stop_server
    exit 1
  fi

  echo "workbuddy-exec is running (PID ${pid})."
  echo "Port: ${PORT}"
  echo "Log:  ${LOG_FILE}"
  echo "Next: publish/share port ${PORT} in WorkBuddy, then give the share link to your Agent."
  echo "Agent instructions: ${ROOT_DIR}/AGENT.md"
}

status_server() {
  if is_running; then
    echo "workbuddy-exec is running (PID $(cat "$PID_FILE"))"
    "$PYTHON_BIN" - "$PORT" <<'PY' || true
import json
import sys
import urllib.request

try:
    with urllib.request.urlopen(
        "http://127.0.0.1:%d/healthz" % int(sys.argv[1]), timeout=2
    ) as resp:
        print(resp.read().decode("utf-8"))
except Exception as exc:
    print("health request failed: %s" % exc)
PY
    return 0
  fi
  echo "workbuddy-exec is stopped"
  return 1
}

action="${1:-start}"
case "$action" in
  start|restart|deploy)
    start_server
    ;;
  stop)
    stop_server
    echo "workbuddy-exec is stopped"
    ;;
  status)
    status_server
    ;;
  logs)
    touch "$LOG_FILE"
    tail -n 100 -f "$LOG_FILE"
    ;;
  *)
    echo "Usage: bash deploy.sh [start|restart|stop|status|logs]" >&2
    exit 2
    ;;
esac
