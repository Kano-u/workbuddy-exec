#!/usr/bin/env bash
# Ensure Beszel hub (127.0.0.1:8090, public /beszel/) and local agent are running.
set -euo pipefail

APP_DIR="${BESZEL_APP_DIR:-/workspace/beszel}"
ENV_FILE="${BESZEL_ENV_FILE:-/workspace/etc/beszel.env}"
PORT="${BESZEL_PORT:-8090}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi

APP_DIR="${BESZEL_APP_DIR:-$APP_DIR}"
PORT="${BESZEL_PORT:-$PORT}"

if [[ ! -x "$APP_DIR/beszel" ]]; then
  exit 0
fi

if [[ -z "${SANDBOX_HOST:-}" && -f /workspace/etc/wb.env ]]; then
  SANDBOX_HOST="$(sed -n 's/^SANDBOX_HOST=//p' /workspace/etc/wb.env | tail -n 1)"
fi

# Beszel 通过 APP_URL 推断子路径前缀（/beszel/）；AUTO_LOGIN 让单一管理员免登录，
# 因为 WorkBuddy 网关会剥离浏览器 Authorization。
export APP_URL="${BESZEL_APP_URL:-${PUBLIC_SCHEME:-https}://${SANDBOX_HOST:-localhost}/beszel/}"
if [[ -n "${BESZEL_EMAIL:-}" ]]; then
  export AUTO_LOGIN="${BESZEL_AUTO_LOGIN:-$BESZEL_EMAIL}"
  # 仅首次初始化（空数据目录）时创建管理员，已有数据时忽略。
  export USER_EMAIL="${USER_EMAIL:-$BESZEL_EMAIL}"
  export USER_PASSWORD="${USER_PASSWORD:-$BESZEL_PASSWORD}"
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

if ! port_open; then
  echo "starting beszel..."
  cd "$APP_DIR"
  nohup ./beszel serve --http "127.0.0.1:${PORT}" >>"$APP_DIR/run.log" 2>&1 </dev/null &
  echo $! >"$APP_DIR/run.pid"
fi

# 本机 agent：通过本地 WebSocket 上报，使用 universal token 自动登记系统。
if [[ -x "$APP_DIR/beszel-agent" && -n "${BESZEL_AGENT_TOKEN:-}" && -n "${BESZEL_AGENT_KEY:-}" ]]; then
  if ! pgrep -f '(^|/)beszel-agent( |$)' >/dev/null 2>&1; then
    echo "starting beszel-agent..."
    cd "$APP_DIR"
    mkdir -p "$APP_DIR/agent_data"
    env \
      KEY="$BESZEL_AGENT_KEY" \
      TOKEN="$BESZEL_AGENT_TOKEN" \
      HUB_URL="${BESZEL_AGENT_HUB_URL:-http://127.0.0.1:${PORT}}" \
      SYSTEM_NAME="${BESZEL_AGENT_NAME:-cloud-sandbox}" \
      DISABLE_SSH="${BESZEL_AGENT_DISABLE_SSH:-true}" \
      DATA_DIR="$APP_DIR/agent_data" \
      nohup ./beszel-agent >>"$APP_DIR/agent.log" 2>&1 </dev/null &
    echo $! >"$APP_DIR/agent.pid"
  fi
fi
