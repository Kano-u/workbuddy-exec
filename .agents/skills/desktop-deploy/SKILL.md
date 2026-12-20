---
name: desktop-deploy
description: 在 WorkBuddy 云端沙箱部署、更新、排查云桌面（Selkies 2.x + XFCE + Chromium + Electron 启动器）：venv 安装 selkies==2.3.1、apt 安装 XFCE/中文字体/Electron 运行库、127.0.0.1:6080、nginx 剥离 /desktop 前缀反代并透传 WebSocket、--enable-basic-auth=false 免登录靠分享网关、Homepage/工作台卡片、Electron 应用按 Linux x86_64 用 run-electron 启动。当用户要求部署/更新/修复云桌面（/desktop/ 404/502/白屏/WebSocket 连不上/Electron 起不来）时使用。
---

# 在 WorkBuddy 云端沙箱部署云桌面

入口：`https://<SANDBOX_HOST>/desktop/`（直连；先访问带 `?sharecode=...` 的分享链接换 `__wb_rsc` cookie）或备用 EasyTier `http://10.26.26.4:3000/desktop/`。
上游：`127.0.0.1:6080`（Selkies 2.3.1 `selkies session --port 6080 --addr 127.0.0.1 --enable-basic-auth=false --session xfce`，自带 Xvfb/dbus/PulseAudio + XFCE 桌面），不设密码（仅靠分享网关）。
桌面内可运行 Chromium/Google Chrome、xfce4-terminal、Thunar、任意 **Linux x86_64** Electron 应用（AppImage / 解包目录 / 二进制）。

关联文件：
- 本仓库 `services/desktop/install.sh`：幂等安装依赖（apt `xfce4 xfce4-terminal xfce4-appfinder xfce4-notifyd xfce4-power-manager dbus-x11 xdg-utils desktop-file-utils shared-mime-info fonts-noto-cjk elementary-xfce-icon-theme fcitx5 fcitx5-pinyin fcitx5-chinese-addons fcitx5-frontend-gtk3 fcitx5-frontend-gtk4 fcitx5-frontend-qt5 fcitx5-config-qt` + Electron 运行库 `libnss3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libgtk-3-0t64 libgbm1 libasound2t64 libxkbcommon0 libxcomposite1 libxdamage1 libxrandr2 libxss1 libxtst6 libpango-1.0-0 libcairo2 libgdk-pixbuf-2.0-0`；生成 `zh_CN.UTF-8` locale（XFCE 自带 zh_CN 翻译，无需语言包）；seed Fcitx5 XFCE autostart、默认拼音 profile 与 `ActiveByDefault=True`；无浏览器时尝试下载 Google Chrome deb；建 `python3 -m venv /workspace/desktop/venv` 安装 `selkies==2.3.1`（失败回退腾讯云 PyPI 镜像）；复制启动包装器并生成桌面/应用菜单启动器）
- 本仓库 `services/desktop/start.sh`：看护 `selkies session`，源 `/workspace/etc/desktop.env`，设置 `HOME=/workspace/desktop/home`、XDG 目录、`XDG_RUNTIME_DIR=/workspace/desktop/run`、`LIBGL_ALWAYS_SOFTWARE=1`、中文界面 `LANG=$DESKTOP_LANG`/`LANGUAGE=$DESKTOP_LANGUAGE`（默认 `zh_CN.UTF-8`/`zh_CN:zh`，取消 `LC_ALL`/`LC_MESSAGES`）、Fcitx5 输入法环境 `GTK_IM_MODULE=fcitx`/`QT_IM_MODULE=fcitx`/`XMODIFIERS=@im=fcitx`/`SDL_IM_MODULE=fcitx`，端口 6080 已开则跳过，进程残留时清理本应用的 `venv/bin/selkies` 与 `venv/libexec/selkies/`
- 本仓库 `services/desktop/bin/run-browser`：用 `--no-sandbox --disable-gpu --disable-dev-shm-usage --user-data-dir=$HOME/.config/cloud-browser` 启动 Chrome/Chromium
- 本仓库 `services/desktop/bin/run-electron`：启动 Electron 应用，自动附加 `--no-sandbox --disable-gpu --disable-dev-shm-usage`、`ELECTRON_DISABLE_SANDBOX=1`、`LIBGL_ALWAYS_SOFTWARE=1`、`APPIMAGE_EXTRACT_AND_RUN=1`（无 FUSE 解压运行 AppImage）；支持路径或 `/workspace/desktop/apps/` 下名称
- 本仓库 `services/desktop/xfce4-panel.xml`：XFCE 面板布局模板（首次 seed 到 `$APP_DIR/home/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml`；dock 的 launcher-17..20 分别指向 `cloud-terminal.desktop`、`cloud-files.desktop`、`cloud-browser.desktop`、`xfce4-appfinder.desktop`）
- 本仓库 `services/desktop/README.md`：用户使用说明与限制
- 本仓库 `services/routes.d/desktop.conf`：`/desktop` → 302 `/desktop/`；`/desktop/*` 剥离前缀反代到 `@@DESKTOP_HOST@@:@@DESKTOP_PORT@@/`，`proxy_http_version 1.1`、`Upgrade`/`Connection $connection_upgrade`、`Host @@SANDBOX_HOST@@`、`X-Forwarded-*`、`proxy_buffering off`、`proxy_request_buffering off`、`proxy_cache off`、读写超时 3600s、`client_max_body_size 10g`
- 本仓库 `services/hooks.json`：不新增钩子（免登录）
- 本仓库 `scripts/boot.sh`（`ensure_upstreams` 调用 `services/desktop/start.sh`）、`scripts/bootstrap.sh`（`DESKTOP_*` 键与补键列表）、`stack.env.example`、`services/services.json`（`manual` 目录条目，`public_paths: ["/desktop/"]`，`upstream: "127.0.0.1:6080"`，`websocket: true`）
- 本仓库 `services/homepage/config/services.yaml`：「云桌面」卡片（`href: /desktop/`）
- 环境文件 `/workspace/etc/desktop.env`（600）：`DESKTOP_APP_DIR=/workspace/desktop`、`DESKTOP_PORT=6080`、`DESKTOP_BIND=127.0.0.1`、`DESKTOP_SESSION=xfce`、`DESKTOP_LANG=zh_CN.UTF-8`、`DESKTOP_LANGUAGE=zh_CN:zh`（中文界面；`start.sh` 导出为 `LANG`/`LANGUAGE`，缺省也默认中文；Fcitx5 输入法环境由 `start.sh` 默认导出，无需额外 env 键）
- 本地私有记录：`.state/desktop/desktop-cloud.md`

## 关键原理与坑

1. **子路径**：Selkies 支持 `--subfolder`，但它的 web 客户端会**从页面 URL 推导自身前缀**并用相对资源（`./assets/...`）和相对 WebSocket（`<前缀>/api/websockets`，同端口只开 WebSocket 时 `/api/webrtc/signaling` 返回 409）。本仓库按 Glances 模式让 nginx **剥离 `/desktop` 前缀**（`proxy_pass .../;`），客户端加载于 `/desktop/` 时自动把前缀算成 `/desktop`；**不要**同时设 `SELKIES_SUBFOLDER`，否则会双前缀。浏览器实际连的是 `wss://<SANDBOX_HOST>/desktop/api/websockets`（直连公网实测 101）；若 DevTools 里 WebSocket 到了根 `/api/...` 404，先确认打开的是带尾部 `/` 的 `/desktop/` 且 nginx 路由为剥离前缀。
2. **WebSocket**：与 dsh/FileBrowser 相同，路由必须 `proxy_http_version 1.1` + `Upgrade $http_upgrade` + `Connection $connection_upgrade` + 长超时 + 关闭 buffering。直连分享网关已能透传 dsh WS，无需 EasyTier/隧道；只有直连被 WAF 拦截才按 AGENTS.md 用 EasyTier。
3. **免登录**：`selkies` 默认要求 basic auth 密码且不设密码拒绝启动，必须 `--enable-basic-auth=false`（或 `SELKIES_ENABLE_BASIC_AUTH=false`）；不接 edge-helper，靠分享网关 `sharecode`/`__wb_rsc` cookie 鉴权（网关会剥离客户端 `Authorization`）。
4. **显示/会话**：`selkies session` 自己拉起 patched Xvfb、dbus、PulseAudio、CUPS，并按 `--session xfce` 从 `/usr/share/xsessions/xfce.desktop` 启动 `startxfce4`；沙箱无 systemd，不是问题。用隔离 `HOME=/workspace/desktop/home`、`XDG_RUNTIME_DIR=/workspace/desktop/run`（0700）让桌面配置/应用数据落在 `/workspace/desktop`，重启沙箱保留。
5. **root 与无 GPU**：`__exec` 默认 root，Chromium/Electron 必须 `--no-sandbox`；无可用 render node（软件渲染）时 Selkies 用 x264/libvpx 软件编码、桌面用 llvmpipe，`LIBGL_ALWAYS_SOFTWARE=1`、`--disable-gpu --disable-dev-shm-usage`，一次开一个 Electron 应用；`glxinfo` 不存在不影响。云内视频会卡，属预期。
6. **Electron 应用**：只支持 Linux x86_64 构建（Windows/macOS 专属应用不可用）；AppImage 在容器里常缺 FUSE，`run-electron` 已设 `APPIMAGE_EXTRACT_AND_RUN=1`；`.deb` 用 `dpkg-deb -x app.deb /workspace/desktop/apps/<dir>` 不跑安装脚本；缺 `libnotify4`/`libsecret-1-0` 等时 `apt-get install`。`/workspace/desktop/apps/README.txt` 与桌面 `ElectronApps` 符号链接已由 `install.sh` 生成。
7. **资源**：沙箱 Ubuntu 24.04 x86_64/root，实测 5 vCPU / ~8GB RAM / 125GB overlay（余 110GB+），XFCE + Selkies 运行后内存留有余量；仍建议优先最小安装（`--no-install-recommends`）。
8. **占位符键**：新增 `DESKTOP_*` 到 `/workspace/etc/wb.env` 后 `wbstack render` + `wbstack reload`；`workbench-api` 启动时缓存 `wb.env`，还要 kill `$WB_STATE_DIR/workbench.pid` 后 `wbstack start`（或完整 `restart`），否则误报 `unknown placeholder`。

## 部署 / 更新步骤（沙箱内）

```bash
# 1) 预检
cat /etc/os-release | head -2; id; nproc; free -m; df -h / /workspace
ss -ltnp | grep -E ':6080 |:3000 ' || true

# 2) 上传本仓库（本地打包排除 .git/.state/.zcode 后 wbexec.py --upload），解压到 /workspace/workbuddy-exec
tar -xzf /tmp/wbexec.tar.gz -C /workspace/workbuddy-exec
chmod +x /workspace/workbuddy-exec/services/desktop/{install.sh,start.sh,bin/run-browser,bin/run-electron}

# 3) 安装依赖（幂等，可能数分钟）
bash /workspace/workbuddy-exec/services/desktop/install.sh
/workspace/desktop/venv/bin/selkies --version
ls /usr/share/xsessions/xfce.desktop
command -v google-chrome-stable chromium || true

# 4) 环境文件（600，LF）与 wb.env 键
cat >/workspace/etc/desktop.env <<'EOF'
DESKTOP_APP_DIR=/workspace/desktop
DESKTOP_PORT=6080
DESKTOP_BIND=127.0.0.1
DESKTOP_SESSION=xfce
DESKTOP_LANG=zh_CN.UTF-8
DESKTOP_LANGUAGE=zh_CN:zh
EOF
chmod 600 /workspace/etc/desktop.env
for kv in "DESKTOP_HOST=127.0.0.1" "DESKTOP_PORT=6080" \
          "DESKTOP_APP_DIR=/workspace/desktop" "DESKTOP_ENV_FILE=/workspace/etc/desktop.env"; do
  k="${kv%%=*}"; grep -q "^$k=" /workspace/etc/wb.env || echo "$kv" >> /workspace/etc/wb.env
done

# 5) 启动桌面（若旧会话在跑，先 kill $(cat /workspace/desktop/run.pid) 并等其退出）
bash /workspace/workbuddy-exec/services/desktop/start.sh
sleep 3; ss -ltnp | grep ':6080 '; tail -30 /workspace/desktop/run.log

# 6) 渲染并热加载 nginx，重启 workbench-api 刷新占位符
set -a; . /workspace/etc/wb.env; set +a
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env reload
kill "$(cat "$WB_STATE_DIR/workbench.pid")" 2>/dev/null || true
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env start

# 7) Homepage 卡片（仓库模板只在缺失时 seed，线上文件需手动合并）
# /workspace/homepage/config/services.yaml 在「沙箱服务」下加：
#   - 云桌面:
#       href: /desktop/
#       description: Selkies + XFCE 远程桌面（可运行 Electron/浏览器）
#       icon: mdi-monitor-multiple
# Homepage 热读配置，无需重启。
```

## 验证

```bash
# 本机上游：200 HTML（含 ./assets/ 与 selkies-core.js）
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:6080/
curl -sS http://127.0.0.1:6080/ | grep -o 'selkies-core.js\|./assets/' | head
# 进程：selkies session + `selkies --port 6080` 子进程 + venv 自带 Xvfb + xfce4-session/xfce4-panel/xfwm4/xfdesktop
ps -eo pid,comm,args | grep -E 'selkies|Xvfb|xfce4-session|xfce4-panel|xfdesktop' | grep -v grep
# 经 nginx（带 Host）
curl -sS -H "Host: <SANDBOX_HOST>" -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/desktop/
curl -sS -H "Host: <SANDBOX_HOST>" -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/desktop
curl -sS -H "Host: <SANDBOX_HOST>" http://127.0.0.1:3000/desktop/ | grep -o 'selkies-core.js'
# WebSocket 握手（经 nginx，期望 101；实际路径 /desktop/api/websockets）
python3 - <<'PY'
import socket
s=socket.create_connection(("127.0.0.1",3000),3)
s.sendall(b"GET /desktop/api/websockets HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n")
print(s.recv(200).decode("latin1","replace").splitlines()[0])
PY
curl -sS http://127.0.0.1:3000/workbench/api/services | grep -o '"name": "desktop"'
curl -sS -H "Host: <SANDBOX_HOST>" http://127.0.0.1:3000/homepage/api/services | grep -o '/desktop/'
```

公网（先访问分享链接换 `__wb_rsc` cookie）：直接打开 `https://<SANDBOX_HOST>/desktop/` 应出现 Selkies 界面并连接到 XFCE 桌面（手机/平板触控、缩放可用；未内置软键盘，可用客户端本地输入法上屏或蓝牙/USB 键盘）；打开终端运行 `run-browser` 加载中文网页；`/workspace/desktop/bin/run-electron` 启动一个测试 Electron 应用确认窗口正常。`wbstack status`/`health`/`check` 正常。桌面内新建终端/输入框应默认处于拼音模式：`fcitx5-remote -n` 输出 `pinyin`，`Ctrl+Space` 切换中/英；也可以直接用客户端本地输入法上屏。

## 排障

| 现象 | 原因/解决 |
| --- | --- |
| `/desktop/` 502 | 6080 未监听：`tail -50 /workspace/desktop/run.log`；`bash /workspace/workbuddy-exec/services/desktop/start.sh`；检查 `venv/bin/selkies` 是否安装成功（重跑 `install.sh`） |
| 页面 200 但白屏/资源 404 | nginx 未剥离 `/desktop` 前缀（`proxy_pass` 必须以 `/` 结尾）或访问的是无尾斜杠 `/desktop`；`wbstack render && wbstack reload`，浏览器用 `/desktop/` |
| 页面加载但 WebSocket 失败/一直重连 | 路由缺 `proxy_http_version 1.1`、`Upgrade`/`Connection $connection_upgrade`、`proxy_buffering off` 或超时过短；DevTools 看 WS URL 是否 `/desktop/api/...`（若为根 `/api/...` 说明打开 URL 不是 `/desktop/` 或前缀被双重改写）；查看 `/workspace/desktop/run.log` 是否有 `Selkies server running` |
| `selkies` 启动即退出 `password`/auth | 缺 `--enable-basic-auth=false`（`start.sh` 已带）；确认未设 `SELKIES_BASIC_AUTH_PASSWORD` 强制开启 |
| 桌面黑屏/无面板 | XFCE 未装完或会话启动失败：确认 `/usr/share/xsessions/xfce.desktop`、`xfce4-session`/`xfce4-panel` 存在；日志看 xfce4-session 报错；必要时重跑 `install.sh` |
| 桌面里 Chromium/Electron 崩溃/沙箱报错 | 缺 `--no-sandbox` 或运行库：用 `run-browser`/`run-electron`（已带标志）；`apt-get install` 补 `libnotify4 libsecret-1-0 libappindicator3-1` 等；确认应用是 x86_64 Linux 构建 |
| AppImage 报 FUSE 错误 | 用 `run-electron`（设 `APPIMAGE_EXTRACT_AND_RUN=1`），或 `--appimage-extract` 后运行 `squashfs-root/AppRun` |
| 桌面卡顿/占 CPU 高 | 软件编码 + 软件渲染；降低分辨率（Selkies 侧栏/浏览器缩放），只开一个 Electron 应用；关闭云内视频；CDP/Displays 设置选 JPEG/WebP 或低码率 |
| 桌面图标/底部 dock 全是齿轮 | 缺 `elementary-xfce-icon-theme` 或面板 launcher 配置未 seed：重跑 `install.sh`（写 `xfce4-panel.xml` 与 `panel/launcher-{17..20}/*.desktop`）；已有旧 HOME 配置时先删 `$APP_DIR/home/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml` 和 `$APP_DIR/home/.config/xfce4/panel/launcher-*` 再重跑并重启会话 |
| 桌面显示英文/不是中文 | 缺 `zh_CN.UTF-8` locale 或未重启会话：运行 `locale -a | grep zh_CN`；缺则 `localedef -i zh_CN -f UTF-8 zh_CN.UTF-8`（或重跑 `install.sh`）；确认 `desktop.env` 有 `DESKTOP_LANG=zh_CN.UTF-8`/`DESKTOP_LANGUAGE=zh_CN:zh`，`start.sh` 已导出 `LANG`/`LANGUAGE`；杀掉 `run.pid` 后 `start.sh` 重启会话 |
| 中文无法输入/没有候选 | Fcitx5 未启动或输入法环境未进会话：`pgrep -x fcitx5`；检查 `$APP_DIR/home/.config/autostart/org.fcitx.Fcitx5.desktop` 与 `$APP_DIR/home/.config/fcitx5/{profile,config}`；`/proc/$(pgrep -x xfce4-session)/environ` 应含 `GTK_IM_MODULE=fcitx`、`XMODIFIERS=@im=fcitx`；重跑 `install.sh` 后重启会话；`fcitx5-remote -n` 应为 `pinyin`（`Ctrl+Space` 切换中/英） |
| 重启沙箱后桌面没起 | `boot.sh watch` 每 30s 调 `services/desktop/start.sh`；检查 `DESKTOP_*` 键在 `/workspace/etc/wb.env` 且 `boot.sh` 已更新；`wbstack status` |
| 工作台报 `unknown placeholder` | 重启 `workbench-api`（kill `workbench.pid` 后 `wbstack start`） |
