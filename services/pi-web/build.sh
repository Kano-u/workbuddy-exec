#!/usr/bin/env bash
# Install dependencies and build pi-web for the /pi/ sub-path deployment.
#
# Source lives in /workspace/pi-web/app (Kano-u/pi-web branch `kano` with the
# PI_WEB_BASE_PATH support). Run this after updating the source there.
set -euo pipefail

APP_DIR="${PI_WEB_APP_DIR:-/workspace/pi-web/app}"
BASE_PATH="${PI_WEB_BASE_PATH:-/pi}"

cd "$APP_DIR"
npm ci --no-audit --no-fund
PI_WEB_BASE_PATH="$BASE_PATH" NEXT_PUBLIC_BASE_PATH="$BASE_PATH" \
  NEXT_TELEMETRY_DISABLED=1 npm run build
