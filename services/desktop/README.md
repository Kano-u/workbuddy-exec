# 云桌面（Selkies 2.x + XFCE）

手机/平板或电脑浏览器打开 `https://<SANDBOX_HOST>/desktop/`（先访问带 `?sharecode=...` 的分享链接换取 `__wb_rsc` cookie），免登录直接进入 XFCE 桌面。桌面内可运行 Chromium 浏览器、xterm/xfce4-terminal、Thunar 文件管理器以及任意 Linux x86_64 Electron 应用。

- 上游：`127.0.0.1:6080`（`selkies session --port 6080 --enable-basic-auth=false --session xfce`，nginx 剥离 `/desktop` 前缀反代，WebSocket 透传）。
- 应用目录：`/workspace/desktop`（`venv/` Selkies、`home/` 桌面 HOME 与 XDG、`apps/` Electron 应用、`bin/` 启动包装器、`run/` 会话运行时、`run.log`）。
- 环境文件：`/workspace/etc/desktop.env`（`DESKTOP_APP_DIR`、`DESKTOP_PORT`、`DESKTOP_BIND`、`DESKTOP_SESSION`、`DESKTOP_LANG`、`DESKTOP_LANGUAGE` 等；默认 `DESKTOP_LANG=zh_CN.UTF-8`、`DESKTOP_LANGUAGE=zh_CN:zh` 中文界面）。
- 安装：`bash services/desktop/install.sh`（apt 安装 XFCE/字体/Fcitx5 拼音/Electron 运行库、建 venv 安装 `selkies==2.3.1`、生成桌面启动器）。
- 启动：`services/desktop/start.sh`（由 `scripts/boot.sh` 每 30s 看护调用；幂等，端口 6080 已监听则跳过）。
- 中文输入法：Fcitx5 + 拼音，会话默认启用拼音（`Ctrl+Space` 切换中/英），可在应用菜单打开“Fcitx 5 配置”调整方案。

## 在桌面里运行应用

桌面图标：`Cloud Browser`（云内浏览器）、`Terminal`（终端）、`Files`（`/workspace`）、`ElectronApps`（`/workspace/desktop/apps` 目录）。

安装 Electron 应用（必须是 Linux x86_64 构建）：

```bash
# AppImage：直接放进 apps 目录，然后从终端或 run-electron 启动
/workspace/desktop/bin/run-electron /workspace/desktop/apps/MyApp.AppImage

# .deb：只解包不执行安装脚本
dpkg-deb -x app.deb /workspace/desktop/apps/myapp
/workspace/desktop/bin/run-electron /workspace/desktop/apps/myapp

# tar.gz：解压后运行其中的可执行文件
tar -xzf app.tar.gz -C /workspace/desktop/apps
/workspace/desktop/bin/run-electron /workspace/desktop/apps/myapp-bin
```

`run-electron` 自动附带容器环境标志：`--no-sandbox --disable-gpu --disable-dev-shm-usage`、`ELECTRON_DISABLE_SANDBOX=1`、`LIBGL_ALWAYS_SOFTWARE=1`，并设置 AppImage 无 FUSE 解压运行（`APPIMAGE_EXTRACT_AND_RUN=1`）。缺少运行库时用 `apt-get install` 补（常见如 `libnotify4`、`libsecret-1-0`、`libappindicator3-1` 等）。Windows/macOS 专属 Electron 应用无法在此运行。

## 注意

- 无 GPU、软件渲染：Chromium/Electron 只能用 `--disable-gpu`，同一时间建议只开一个 Electron 应用；云内浏览器播放视频会很吃 CPU。
- 会话共享：所有持分享链接的人看到同一个桌面，无 VNC 密码（靠分享网关鉴权）。
- 桌面界面默认简体中文（`zh_CN.UTF-8` locale，XFCE 中文翻译随包安装，`install.sh` 会生成 locale）；中文输入法为 Fcitx5 + 拼音（默认拼音，`Ctrl+Space` 切换中/英）。也可以用客户端（手机/电脑）本地输入法直接输入，本地输入法在客户端上屏，不经过云桌面 Fcitx5。
- 重启或修改环境：`kill $(cat /workspace/desktop/run.pid)` 后重新执行 `services/desktop/start.sh`；桌面数据在 `/workspace/desktop`，重启沙箱不丢。
