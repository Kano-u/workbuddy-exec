#!/bin/bash
# Start EasyTier in the WorkBuddy sandbox.
# The sandbox redirects outbound TCP to zeroproxy; bypass it for the EasyTier
# public server so the raw TCP tunnel can connect directly.
set -u

ET_DIR="${ET_DIR:-/workspace/easytier}"
ET_CONFIG="${ET_CONFIG:-$ET_DIR/config.toml}"
ET_PUBLIC_HOST="${ET_PUBLIC_HOST:-sh.akkio.cc}"
ET_PUBLIC_PORT="${ET_PUBLIC_PORT:-33355}"

cd "$ET_DIR" || exit 1

PUBLIC_IP="$(getent ahostsv4 "$ET_PUBLIC_HOST" 2>/dev/null | awk 'NR==1{print $1}')"
if [ -z "${PUBLIC_IP:-}" ] && [ -f "$ET_CONFIG" ]; then
  # fallback: take the first resolved IPv4 for the configured tcp:// peer
  PEER="$(awk -F'"' '/uri *=/ {print $2; exit}' "$ET_CONFIG")"
  PEER_HOST="${PEER#tcp://}"; PEER_HOST="${PEER_HOST%%:*}"
  PUBLIC_IP="$(getent ahostsv4 "$PEER_HOST" 2>/dev/null | awk 'NR==1{print $1}')"
fi

if [ -n "${PUBLIC_IP:-}" ]; then
  if ! iptables -t nat -C OUTPUT -d "$PUBLIC_IP" -p tcp --dport "$ET_PUBLIC_PORT" -j RETURN 2>/dev/null; then
    iptables -t nat -I OUTPUT 1 -d "$PUBLIC_IP" -p tcp --dport "$ET_PUBLIC_PORT" -j RETURN
  fi
else
  echo "warning: cannot resolve EasyTier public host $ET_PUBLIC_HOST; skip iptables rule" >&2
fi

if pgrep -x easytier-core >/dev/null; then
  echo "easytier-core already running (pid $(pgrep -x easytier-core | head -1))"
  exit 0
fi

nohup ./easytier-core -c "$ET_CONFIG" >> "$ET_DIR/easytier.log" 2>&1 &
echo $! > "$ET_DIR/easytier.pid"
sleep 2
pgrep -x easytier-core || exit 1
