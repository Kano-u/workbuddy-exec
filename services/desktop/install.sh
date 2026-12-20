#!/usr/bin/env bash
# Install/refresh the cloud desktop runtime (Selkies + XFCE + Electron runtime libs).
# Idempotent: safe to re-run after checkout/upload or sandbox rebuild.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${DESKTOP_APP_DIR:-/workspace/desktop}"
ENV_FILE="${DESKTOP_ENV_FILE:-/workspace/etc/desktop.env}"
SELKIES_VERSION="${SELKIES_VERSION:-2.3.1}"
PIP_INDEX="${PIP_INDEX:-https://mirrors.cloud.tencent.com/pypi/simple}"
export DEBIAN_FRONTEND=noninteractive

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi
APP_DIR="${DESKTOP_APP_DIR:-$APP_DIR}"

# --- apt packages -----------------------------------------------------------
# XFCE desktop + CJK display fonts + Electron/Chromium runtime libs.
# Chinese input: Fcitx5 + Pinyin (frontends for GTK/Qt).
APT_WANT=(
  xfce4 xfce4-terminal xfce4-appfinder xfce4-notifyd xfce4-power-manager
  dbus-x11 xdg-utils desktop-file-utils shared-mime-info fonts-noto-cjk
  elementary-xfce-icon-theme
  fcitx5 fcitx5-pinyin fcitx5-chinese-addons fcitx5-frontend-gtk3
  fcitx5-frontend-gtk4 fcitx5-frontend-qt5 fcitx5-config-qt
  libnss3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libgtk-3-0t64
  libgbm1 libasound2t64 libxkbcommon0 libxcomposite1 libxdamage1 libxrandr2
  libxss1 libxtst6 libpango-1.0-0 libcairo2 libgdk-pixbuf-2.0-0
)
missing=()
for pkg in "${APT_WANT[@]}"; do
  if dpkg -s "$pkg" >/dev/null 2>&1; then
    continue
  fi
  if apt-cache show "$pkg" >/dev/null 2>&1; then
    missing+=("$pkg")
  fi
done
if ((${#missing[@]})); then
  echo "installing apt packages: ${missing[*]}"
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends "${missing[@]}"
fi

# --- Chinese locale -----------------------------------------------------------
# XFCE ships zh_CN translations in its packages; enable the locale for the session.
if ! locale -a 2>/dev/null | grep -qi '^zh_CN\.utf-\?8$'; then
  echo "generating zh_CN.UTF-8 locale..."
  localedef -i zh_CN -f UTF-8 zh_CN.UTF-8 2>/dev/null || echo "WARN: localedef zh_CN.UTF-8 failed" >&2
fi

# --- Chromium-based browser -------------------------------------------------
if ! command -v google-chrome-stable >/dev/null 2>&1 \
  && ! command -v google-chrome >/dev/null 2>&1 \
  && ! command -v chromium >/dev/null 2>&1 \
  && ! command -v chromium-browser >/dev/null 2>&1; then
  echo "no Chromium-based browser found; trying Google Chrome stable deb..."
  tmp_dir="$(mktemp -d)"
  if curl -fsSL -o "$tmp_dir/chrome.deb" \
      https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb; then
    apt-get install -y -qq "$tmp_dir/chrome.deb" || echo "WARN: chrome deb install failed" >&2
  else
    echo "WARN: could not download Chrome; install a Chromium browser manually" >&2
  fi
  rm -rf "$tmp_dir"
fi

# --- directories & wrappers -------------------------------------------------
mkdir -p "$APP_DIR"/{home,apps,bin,run}
mkdir -p "$APP_DIR/home"/{.config,.cache,.local/share/applications,.local/state,Desktop}
chmod 700 "$APP_DIR/run"

install -m 755 "$SCRIPT_DIR/bin/run-browser" "$APP_DIR/bin/run-browser"
install -m 755 "$SCRIPT_DIR/bin/run-electron" "$APP_DIR/bin/run-electron"

# --- Selkies venv -----------------------------------------------------------
if [[ ! -x "$APP_DIR/venv/bin/selkies" ]]; then
  echo "creating Selkies venv at $APP_DIR/venv ..."
  python3 -m venv "$APP_DIR/venv"
  "$APP_DIR/venv/bin/pip" install -q -U pip
  if ! "$APP_DIR/venv/bin/pip" install -q "selkies==$SELKIES_VERSION"; then
    "$APP_DIR/venv/bin/pip" install -q -i "$PIP_INDEX" "selkies==$SELKIES_VERSION"
  fi
fi
"$APP_DIR/venv/bin/selkies" --version 2>&1 | head -n 2 || true

# --- desktop launchers ------------------------------------------------------
write_launcher() {
  local name="$1" content="$2"
  local apps_dir="$APP_DIR/home/.local/share/applications"
  printf '%s\n' "$content" > "$apps_dir/$name"
  chmod 644 "$apps_dir/$name"
  printf '%s\n' "$content" > "$APP_DIR/home/Desktop/$name"
  chmod 755 "$APP_DIR/home/Desktop/$name"
}

write_launcher cloud-browser.desktop "[Desktop Entry]
Version=1.0
Type=Application
Name=Cloud Browser
Name[zh_CN]=云内浏览器
Comment=Chromium browser inside the cloud desktop
Exec=$APP_DIR/bin/run-browser %U
Icon=google-chrome
Terminal=false
Categories=Network;WebBrowser;"

write_launcher cloud-terminal.desktop "[Desktop Entry]
Version=1.0
Type=Application
Name=Terminal
Name[zh_CN]=终端
Exec=xfce4-terminal
Icon=utilities-terminal
Terminal=false
Categories=System;TerminalEmulator;"

write_launcher cloud-files.desktop "[Desktop Entry]
Version=1.0
Type=Application
Name=Files
Name[zh_CN]=文件
Exec=thunar /workspace
Icon=system-file-manager
Terminal=false
Categories=System;FileTools;FileManager;"

# --- Fcitx5 + Pinyin ---------------------------------------------------------
# Autostart inside XFCE (the package ships no /etc/xdg/autostart entry) and seed
# a default profile with Pinyin as the active input method.
autostart_dir="$APP_DIR/home/.config/autostart"
mkdir -p "$autostart_dir"
cat > "$autostart_dir/org.fcitx.Fcitx5.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Fcitx 5
Name[zh_CN]=Fcitx 5 输入法
Comment=Start Fcitx 5 input method (Pinyin)
Exec=/usr/bin/fcitx5 -d
Icon=fcitx
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
EOF
chmod 644 "$autostart_dir/org.fcitx.Fcitx5.desktop"

fcitx_dir="$APP_DIR/home/.config/fcitx5"
mkdir -p "$fcitx_dir"
if [[ ! -f "$fcitx_dir/profile" ]]; then
  cat > "$fcitx_dir/profile" <<'EOF'
[Groups/0]
Name=Default
Default Layout=us
DefaultIM=pinyin

[Groups/0/Items/0]
Name=keyboard-us
Layout=

[Groups/0/Items/1]
Name=pinyin
Layout=

[GroupOrder]
0=Default
EOF
fi
# Start with Chinese input active (Ctrl+Space toggles back to keyboard-us).
if [[ ! -f "$fcitx_dir/config" ]]; then
  cat > "$fcitx_dir/config" <<'EOF'
[Behavior]
ActiveByDefault=True
EOF
fi

apps_link="$APP_DIR/home/Desktop/ElectronApps"
if [[ ! -e "$apps_link" ]]; then
  ln -s "$APP_DIR/apps" "$apps_link"
fi

# --- XFCE dock launchers ----------------------------------------------------
# Seed the panel layout once (launcher-17..20 point at the cloud wrappers) and
# keep the per-launcher .desktop files in place; XFCE reads items relative to
# ~/.config/xfce4/panel/launcher-N/.
panel_xml="$APP_DIR/home/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
if [[ ! -f "$panel_xml" && -f "$SCRIPT_DIR/xfce4-panel.xml" ]]; then
  mkdir -p "$(dirname "$panel_xml")"
  install -m 600 "$SCRIPT_DIR/xfce4-panel.xml" "$panel_xml"
fi
panel_dir="$APP_DIR/home/.config/xfce4/panel"
launcher_apps="$APP_DIR/home/.local/share/applications"
mkdir -p "$panel_dir"/launcher-{17,18,19,20}
install -m 644 "$launcher_apps/cloud-terminal.desktop" "$panel_dir/launcher-17/cloud-terminal.desktop"
install -m 644 "$launcher_apps/cloud-files.desktop" "$panel_dir/launcher-18/cloud-files.desktop"
install -m 644 "$launcher_apps/cloud-browser.desktop" "$panel_dir/launcher-19/cloud-browser.desktop"
if [[ -f /usr/share/applications/xfce4-appfinder.desktop ]]; then
  install -m 644 /usr/share/applications/xfce4-appfinder.desktop "$panel_dir/launcher-20/xfce4-appfinder.desktop"
fi

cat > "$APP_DIR/apps/README.txt" <<'EOF'
Put Linux x86_64 Electron apps here (AppImage, extracted .deb/tar directory, or binary).
Run an AppImage or binary from a terminal in the cloud desktop:

  /workspace/desktop/bin/run-electron /workspace/desktop/apps/<app>.AppImage
  /workspace/desktop/bin/run-electron /workspace/desktop/apps/<dir-or-binary>

The wrapper adds the container-friendly flags (--no-sandbox --disable-gpu
--disable-dev-shm-usage) and software-GL/Electron environment variables.
To install a .deb without root package scripts: dpkg-deb -x app.deb /workspace/desktop/apps/<name>
EOF

echo "desktop install complete: app_dir=$APP_DIR selkies=$SELKIES_VERSION"
