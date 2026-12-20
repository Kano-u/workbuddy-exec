#!/data/data/com.termux/files/usr/bin/sh
# Apollo/Moonlight relay client for Termux background script managers.
# Runs wstunnel in the foreground (so the manager can watch/restart it).
# Reads /data/data/com.termux/files/home/apollo-relay.env for APOLLO_RELAY_SHARE_URL.
set -eu
export PATH="/data/data/com.termux/files/usr/bin:/system/bin:$PATH"

HOME_T="/data/data/com.termux/files/home"
ENV_FILE="${APOLLO_RELAY_ENV_FILE:-$HOME_T/apollo-relay.env}"
if [ -f "$ENV_FILE" ]; then
  # shellcheck disable=SC1090
  . "$ENV_FILE"
fi
BIN="${APOLLO_RELAY_BIN:-$HOME_T/wstunnel}"
PREFIX="${APOLLO_RELAY_PATH_PREFIX:-apollo-relay}"
LOCAL_IP="${APOLLO_RELAY_LOCAL_IP:-10.66.66.2}"
SHARE_URL="${APOLLO_RELAY_SHARE_URL:-}"

if [ -z "$SHARE_URL" ]; then
  echo "apollo-relay: APOLLO_RELAY_SHARE_URL missing in $ENV_FILE" >&2
  exit 1
fi
if [ ! -x "$BIN" ]; then
  echo "apollo-relay: $BIN not executable" >&2
  exit 1
fi

# Need root to add the loopback alias; re-exec via su if launched as Termux user.
if [ "$(id -u)" != "0" ]; then
  if command -v su >/dev/null 2>&1; then
    exec su -c "APOLLO_RELAY_ENV_FILE='$ENV_FILE' sh '$0'"
  fi
  echo "apollo-relay: root is required to add $LOCAL_IP/32 to lo" >&2
  exit 1
fi

CURL="/data/data/com.termux/files/usr/bin/curl"
[ -x "$CURL" ] || CURL="$(command -v curl 2>/dev/null || true)"
if [ -z "$CURL" ] || [ ! -x "$CURL" ]; then
  echo "apollo-relay: curl not found" >&2
  exit 1
fi

HOST="$(printf '%s' "$SHARE_URL" | sed -E 's#^https?://([^/]+).*#\1#')"
WSS_URL="${APOLLO_RELAY_WSS_URL:-wss://$HOST}"

# Exchange the share link for the 30-day gateway cookie used on WS upgrades.
COOKIE="$("$CURL" -s -D - -o /dev/null --max-time 15 "$SHARE_URL" | tr -d '\r' | sed -n 's/^[Ss]et-[Cc]ookie: \(__wb_rsc=[^;]*\).*/\1/p' | tail -n 1)"
if [ -z "$COOKIE" ]; then
  echo "apollo-relay: failed to obtain __wb_rsc cookie" >&2
  exit 1
fi
HEADER_FILE="${APOLLO_RELAY_HEADER_FILE:-$HOME_T/.apollo-relay-headers}"
printf 'Cookie: %s\n' "$COOKIE" > "$HEADER_FILE"
chmod 600 "$HEADER_FILE" 2>/dev/null || true

if ! ip addr show lo 2>/dev/null | grep -q "inet $LOCAL_IP/"; then
  ip addr add "$LOCAL_IP/32" dev lo
fi

# Replace a previous copy of this relay if the manager restarted us.
pkill -f "^$BIN client" 2>/dev/null || true

exec "$BIN" client \
  -L "tcp://$LOCAL_IP:47984:127.0.0.1:47984" \
  -L "tcp://$LOCAL_IP:47989:127.0.0.1:47989" \
  -L "tcp://$LOCAL_IP:48010:127.0.0.1:48010" \
  -L "udp://$LOCAL_IP:47998:127.0.0.1:47998?timeout_sec=0" \
  -L "udp://$LOCAL_IP:47999:127.0.0.1:47999?timeout_sec=0" \
  -L "udp://$LOCAL_IP:48000:127.0.0.1:48000?timeout_sec=0" \
  -L "udp://$LOCAL_IP:48002:127.0.0.1:48002?timeout_sec=0" \
  -c 2 -P "$PREFIX" --http-headers-file "$HEADER_FILE" \
  --log-lvl INFO --websocket-ping-frequency 10s --connection-retry-max-backoff 5s \
  "$WSS_URL"
