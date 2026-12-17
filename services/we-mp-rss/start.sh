#!/usr/bin/env bash
# Ensure WeRSS (we-mp-rss) is running and its root nginx include exists.
set -euo pipefail

APP_DIR="${WEMP_APP_DIR:-/workspace/we-mp-rss}"
ENV_FILE="${WEMP_ENV_FILE:-/workspace/etc/wemp.env}"
ROOT_CONF="${ROOT_CONF_FILE:-/workspace/etc/wemp-root.conf}"
PORT="${PORT:-8001}"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi


if [[ ! -f "$APP_DIR/start.sh" ]]; then
  exit 0
fi

ADMIN_JWT="${WEMP_ADMIN_JWT:-}"
if [[ -z "$ADMIN_JWT" && -n "${SECRET_KEY:-}" && -x "$APP_DIR/venv/bin/python" ]]; then
  # WorkBuddy 网关会剥离浏览器 Authorization；注入服务端长期 JWT 维持单管理员登录。
  ADMIN_JWT="$(SECRET_KEY="$SECRET_KEY" "$APP_DIR/venv/bin/python" - <<'PY'
import os, jwt
print(jwt.encode({"sub": "admin", "exp": 4102444800}, os.environ["SECRET_KEY"], algorithm="HS256"))
PY
)" || ADMIN_JWT=""
fi
mkdir -p "$(dirname "$ROOT_CONF")"
{
  printf '%s\n' 'location / {'
  printf '%s\n' '    proxy_pass http://127.0.0.1:8001;'
  printf '%s\n' '    proxy_http_version 1.1;'
  printf '%s\n' '    proxy_set_header Host $host;'
  printf '%s\n' '    proxy_set_header X-Real-IP $remote_addr;'
  printf '%s\n' '    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;'
  printf '%s\n' '    proxy_set_header X-Forwarded-Proto https;'
  if [[ -n "$ADMIN_JWT" ]]; then
    printf '    proxy_set_header Authorization "Bearer %s";\n' "$ADMIN_JWT"
  fi
  printf '%s\n' '    proxy_set_header Upgrade $http_upgrade;'
  printf '%s\n' '    proxy_set_header Connection $connection_upgrade;'
  printf '%s\n' '    proxy_read_timeout 3600s;'
  printf '%s\n' '    proxy_send_timeout 3600s;'
  printf '%s\n' '}'
} > "$ROOT_CONF"
chmod 600 "$ROOT_CONF"

if python3 - "$PORT" <<'PY'
import socket, sys
try:
    socket.create_connection(("127.0.0.1", int(sys.argv[1])), 0.5).close()
except OSError:
    sys.exit(1)
PY
then
  exit 0
fi

echo "starting we-mp-rss..."
nohup bash "$APP_DIR/start.sh" >>"$APP_DIR/run.log" 2>&1 </dev/null &
echo $! >"$APP_DIR/run.pid"
