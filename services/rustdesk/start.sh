#!/usr/bin/env bash
# Ensure RustDesk (direct-IP server on 127.0.0.1:21118) and its WebSocket bridge are running.
# The bridge is exposed by nginx at /rustdesk-ws (services/routes.d/rustdesk.conf) and
# tunnels a local RustDesk direct-IP connection to the cloud desktop without any public relay.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${RUSTDESK_APP_DIR:-/workspace/rustdesk}"
ENV_FILE="${RUSTDESK_ENV_FILE:-/workspace/etc/rustdesk.env}"
DIRECT_PORT="${RUSTDESK_DIRECT_PORT:-21118}"
WS_BIND="${RUSTDESK_WS_BIND:-127.0.0.1}"
WS_PORT="${RUSTDESK_WS_PORT:-21120}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

# env file may override wb.env values
APP_DIR="${RUSTDESK_APP_DIR:-$APP_DIR}"
DIRECT_PORT="${RUSTDESK_DIRECT_PORT:-$DIRECT_PORT}"
WS_BIND="${RUSTDESK_WS_BIND:-$WS_BIND}"
WS_PORT="${RUSTDESK_WS_PORT:-$WS_PORT}"
HOME_DIR="${RUSTDESK_HOME:-$APP_DIR/home}"
BIN="${RUSTDESK_BIN:-/usr/bin/rustdesk}"
BRIDGE="$SCRIPT_DIR/rd_ws_bridge.py"

if [[ ! -x "$BIN" || ! -f "$BRIDGE" ]]; then
  exit 0
fi

mkdir -p "$APP_DIR" "$HOME_DIR" "$APP_DIR/run"

port_open() {
  "$PYTHON_BIN" - "$1" "$2" <<'PY'
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), 0.5).close()
except OSError:
    sys.exit(1)
PY
}

# The desktop (Selkies Xvfb + XFCE) chooses its X display and Xauthority path at
# runtime, so read them from the live xfce4-session process. On a fresh boot the
# desktop may start a few seconds after this script is called; wait briefly.
DISPLAY=""
XAUTHORITY=""
for _ in $(seq 1 15); do
  session_pid="$(pgrep -x xfce4-session 2>/dev/null | head -n 1 || true)"
  if [[ -n "$session_pid" ]]; then
    session_env="$(tr '\0' '\n' < "/proc/$session_pid/environ" 2>/dev/null || true)"
    DISPLAY="$(printf '%s\n' "$session_env" | sed -n 's/^DISPLAY=//p' | head -n 1)"
    XAUTHORITY="$(printf '%s\n' "$session_env" | sed -n 's/^XAUTHORITY=//p' | head -n 1)"
    if [[ -n "$DISPLAY" && -n "$XAUTHORITY" && -f "$XAUTHORITY" ]]; then
      break
    fi
  fi
  sleep 1
done
if [[ -z "$DISPLAY" || -z "$XAUTHORITY" || ! -f "$XAUTHORITY" ]]; then
  exit 0
fi

if ! pgrep -f '^/usr/(bin|share/rustdesk)/rustdesk --server' >/dev/null 2>&1; then
  # Direct-IP mode: listen on DIRECT_PORT and do not register on the public server.
  # Written before the first start so the server never registers at rs-ny.
  "$PYTHON_BIN" - "$HOME_DIR/.config/rustdesk/RustDesk2.toml" "$DIRECT_PORT" <<'PY'
import os, sys

path, port = sys.argv[1], sys.argv[2]
new_opts = {
    "direct-server": "Y",
    "custom-rendezvous-server": "127.0.0.1",
}
if port != "21118":
    new_opts["direct-access-port"] = port

lines = []
if os.path.exists(path):
    with open(path, "r", encoding="utf-8") as fh:
        lines = fh.read().splitlines()

start = None
for i, line in enumerate(lines):
    if line.strip() == "[options]":
        start = i
        break
if start is None:
    if lines and lines[-1].strip():
        lines.append("")
    lines.append("[options]")
    start = len(lines) - 1
end = len(lines)
for j in range(start + 1, len(lines)):
    stripped = lines[j].strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        end = j
        break

kept = []
for line in lines[start + 1 : end]:
    key = line.split("=", 1)[0].strip() if "=" in line else None
    if key in new_opts:
        continue
    kept.append(line)
insert = ["%s = '%s'" % (k, v) for k, v in new_opts.items()]
lines[start + 1 : end] = insert + kept

os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines) + "\n")
PY

  echo "starting rustdesk..."
  mkdir -p "$HOME_DIR/.config" "$HOME_DIR/.local/share" "$HOME_DIR/.cache"
  cd "$APP_DIR"
  env \
    HOME="$HOME_DIR" \
    XDG_CONFIG_HOME="$HOME_DIR/.config" \
    XDG_DATA_HOME="$HOME_DIR/.local/share" \
    XDG_CACHE_HOME="$HOME_DIR/.cache" \
    DISPLAY="$DISPLAY" \
    XAUTHORITY="$XAUTHORITY" \
    nohup setsid "$BIN" --server >>"$APP_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/run.pid"

  for _ in $(seq 1 15); do
    port_open 127.0.0.1 "$DIRECT_PORT" && break
    sleep 1
  done

  if [[ -n "${RUSTDESK_PASSWORD:-}" ]]; then
    for _ in $(seq 1 10); do
      out="$(env HOME="$HOME_DIR" XDG_CONFIG_HOME="$HOME_DIR/.config" XDG_DATA_HOME="$HOME_DIR/.local/share" XDG_CACHE_HOME="$HOME_DIR/.cache" \
        timeout 10 "$BIN" --password "$RUSTDESK_PASSWORD" 2>&1 || true)"
      if printf '%s' "$out" | grep -q 'Done!'; then
        break
      fi
      sleep 1
    done
  fi
fi

if ! port_open "$WS_BIND" "$WS_PORT"; then
  echo "starting rustdesk ws bridge..."
  cd "$APP_DIR"
  nohup setsid "$PYTHON_BIN" "$BRIDGE" server \
    --host "$WS_BIND" --port "$WS_PORT" \
    --target-host 127.0.0.1 --target-port "$DIRECT_PORT" \
    >>"$APP_DIR/ws_bridge.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/ws_bridge.pid"
fi
