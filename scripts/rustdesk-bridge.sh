#!/usr/bin/env bash
# Local RustDesk tunnel: 127.0.0.1:21118 -> WorkBuddy share gateway /rustdesk-ws -> cloud direct server.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python "$ROOT/services/rustdesk/rd_ws_bridge.py" client --env-file "$ROOT/.state/rustdesk/local.env" "$@"
