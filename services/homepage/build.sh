#!/usr/bin/env bash
# Build Homepage v2.10.0 standalone into $HOMEPAGE_APP_DIR/app with basePath=/homepage.
#
# Usage (in sandbox, Node 22 + pnpm required):
#   HOMEPAGE_SRC_TAR=/tmp/homepage-src.tar.gz bash services/homepage/build.sh
#
# The source tarball is the GitHub v2.10.0 tag archive (homepage-2.10.0/ at top level).
# Re-running on an already patched source dir skips extraction/patch and rebuilds.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOMEPAGE_APP_DIR:-/workspace/homepage}"
SRC_DIR="${HOMEPAGE_SRC_DIR:-$APP_DIR/src}"
BUILD_DIR="${HOMEPAGE_BUILD_DIR:-$APP_DIR/app}"
PATCH_FILE="$SCRIPT_DIR/homepage-basepath.patch"
VERSION="${HOMEPAGE_VERSION:-2.10.0}"

mkdir -p "$APP_DIR"
if [[ ! -d "$SRC_DIR" ]]; then
  : "${HOMEPAGE_SRC_TAR:?set HOMEPAGE_SRC_TAR (homepage v${VERSION} source .tar.gz)}"
  tar -xzf "$HOMEPAGE_SRC_TAR" -C "$APP_DIR"
  mv "$APP_DIR/homepage-${VERSION#v}" "$SRC_DIR"
fi

cd "$SRC_DIR"
if ! grep -q HOMEPAGE_BASE_PATH next.config.js; then
  patch -p1 --forward < "$PATCH_FILE"
fi

export NEXT_TELEMETRY_DISABLED=1
export HOMEPAGE_BASE_PATH=/homepage
export NEXT_PUBLIC_VERSION="$VERSION"
export NEXT_PUBLIC_BUILDTIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
pnpm install --frozen-lockfile --prefer-offline
pnpm build

# Assemble standalone runtime: server.js + .next/server + node_modules from standalone,
# plus .next/static and public (Dockerfile's layout, flattened into $BUILD_DIR).
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/.next"
cp -a .next/standalone/. "$BUILD_DIR/"
cp -a .next/static "$BUILD_DIR/.next/static"
cp -a public "$BUILD_DIR/public"
echo "homepage built: $BUILD_DIR/server.js"
