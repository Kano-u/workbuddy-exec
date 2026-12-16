#!/usr/bin/env bash
# Start DeepSeekRuntime (dsh) web UI on 127.0.0.1:3080
set -e
export HOME=/root
export PATH=/workspace/dsh/node/bin:$PATH
export DEEPSEEK_API_KEY=<YOUR_API_KEY>
export DEEPSEEK_BASE_URL=http://127.0.0.1:7863/v1
cd /workspace
if [ -f /workspace/dsh/web.pid ] && kill -0 "$(cat /workspace/dsh/web.pid)" 2>/dev/null; then
  kill "$(cat /workspace/dsh/web.pid)" 2>/dev/null || true
  sleep 1
fi
: > /workspace/dsh/web.log
nohup dsh --profile web --patch /workspace/dsh/patch.yml --no-open --host 127.0.0.1 --port 3080 \
  --public-url https://<SANDBOX_HOST>/dsh/ \
  --trusted-host <SANDBOX_HOST> \
  --trusted-host 10.26.26.4 \
  --trusted-host <YOUR_DOMAIN> \
  --trusted-host <DSH_DOMAIN> \
  >> /workspace/dsh/web.log 2>&1 &
echo $! > /workspace/dsh/web.pid
for i in $(seq 1 120); do
  TOK="$(grep -oE 'token=[A-Za-z0-9_-]+' /workspace/dsh/web.log | tail -1 | cut -d= -f2)"
  if [ -n "$TOK" ]; then printf '%s' "$TOK" > /workspace/dsh/web.token; break; fi
  sleep 0.5
done
