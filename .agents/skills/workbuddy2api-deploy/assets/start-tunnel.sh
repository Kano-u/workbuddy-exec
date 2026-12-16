#!/bin/bash
# Start a public Cloudflare Quick Tunnel to the local combined server (port 3000).
# No Cloudflare account needed. The URL changes every time cloudflared restarts.
# Usage: bash /workspace/start-tunnel.sh [local_port]
set -u
BIN="${CLOUDFLARED_BIN:-/workspace/cloudflared}"
PORT="${1:-3000}"
LOG="/workspace/cloudflared.log"

if [ ! -x "$BIN" ]; then
  curl -fL --retry 2 -m 120 -o "$BIN" \
    https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
  chmod +x "$BIN"
fi

pkill -x cloudflared 2>/dev/null || true
sleep 1
nohup "$BIN" tunnel --no-autoupdate --protocol http2 \
  --url "http://127.0.0.1:$PORT" > "$LOG" 2>&1 &

for _ in $(seq 1 30); do
  URL="$(grep -Eo 'https://[a-zA-Z0-9.-]+\.trycloudflare\.com' "$LOG" | head -1)"
  if [ -n "${URL:-}" ]; then
    echo "$URL" > /workspace/tunnel_url.txt
    echo "$URL"
    exit 0
  fi
  sleep 1
done

echo "failed to get tunnel URL" >&2
tail -20 "$LOG" >&2
exit 1
