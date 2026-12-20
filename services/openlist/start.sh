#!/usr/bin/env bash
# Ensure OpenList (127.0.0.1:5244, public /openlist/) is running.
set -euo pipefail

APP_DIR="${OPENLIST_APP_DIR:-/workspace/openlist}"
ENV_FILE="${OPENLIST_ENV_FILE:-/workspace/etc/openlist.env}"
PORT="${OPENLIST_PORT:-5244}"
BIND="${OPENLIST_BIND:-127.0.0.1}"
DATA_DIR="${OPENLIST_DATA_DIR:-$APP_DIR/data}"
BASE_PATH="${OPENLIST_BASE_PATH:-/openlist}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

# env file may override wb.env values
APP_DIR="${OPENLIST_APP_DIR:-$APP_DIR}"
PORT="${OPENLIST_PORT:-$PORT}"
BIND="${OPENLIST_BIND:-$BIND}"
DATA_DIR="${OPENLIST_DATA_DIR:-$DATA_DIR}"
BASE_PATH="${OPENLIST_BASE_PATH:-$BASE_PATH}"
BIN="${OPENLIST_BIN:-$APP_DIR/openlist}"
CONFIG="$DATA_DIR/config.json"

if [[ ! -x "$BIN" || ! -f "$CONFIG" ]]; then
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
  # The data dir is migrated from a Windows install: turn its backslash paths
  # into POSIX ones, bind loopback on the configured port and publish the app
  # under its sub-path (site_url is OpenList's native base-path support).
  # Rewrites config.json only when something actually changed.
  "$PYTHON_BIN" - "$CONFIG" "$PORT" "$BIND" "$BASE_PATH" <<'PY'
import json, sys

path, port, bind, base_path = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
with open(path, encoding="utf-8") as fh:
    original = fh.read()
cfg = json.loads(original)

cfg["force"] = True  # config file wins over environment variables
cfg["site_url"] = base_path
scheme = cfg.setdefault("scheme", {})
scheme["address"] = bind
scheme["http_port"] = port


def forward_slashes(*keys):
    node = cfg
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    value = node.get(keys[-1])
    if isinstance(value, str):
        node[keys[-1]] = value.replace("\\", "/")


forward_slashes("database", "db_file")
forward_slashes("temp_dir")
forward_slashes("bleve_dir")
forward_slashes("log", "name")

rendered = json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"
if rendered != original:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(rendered)
PY

  echo "starting openlist..."
  mkdir -p "$APP_DIR" "$DATA_DIR"
  cd "$APP_DIR"
  nohup "$BIN" server --data "$DATA_DIR" >>"$APP_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/run.pid"
fi
