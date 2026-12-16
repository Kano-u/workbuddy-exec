#!/bin/bash
# Safe remote restart for the combined workbuddy-exec + wb2api server on port 3000.
# - Never uses `pkill -f` (a pattern present in the current shell's own cmdline kills itself).
# - Intended to be launched detached: setsid bash restart-3000.sh </dev/null >/tmp/restart.log 2>&1 &
set -u
cd /workspace/workbuddy-exec || exit 1
if [ -f combined_server.py ]; then
  cp combined_server.py server.py
fi
PID="$(ss -ltnp 'sport = :3000' 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2)"
if [ -n "${PID:-}" ]; then
  kill "$PID" 2>/dev/null
  sleep 1
fi
nohup python3 server.py >> .state/server.log 2>&1 &
echo $! > .state/server.pid
sleep 2
ss -ltnp 'sport = :3000' || true
tail -5 .state/server.log || true
