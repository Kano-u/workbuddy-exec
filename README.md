# workbuddy-exec（wbexec）— 服务配置仓库

本仓库是 **WorkBuddy 沙箱的服务部署层**：描述同一沙箱里要部署哪些应用（dsh、wb2api、Beszel、Homepage 等）以及它们的 nginx 路由与鉴权钩子。
通用反向代理、控制面与钩子引擎在独立仓库 **`wb-connect`**（默认 `/workspace/wb-connect`）。

```text
公网 https://<SANDBOX_HOST>/...?sharecode=...
  ▼ WorkBuddy 分享网关（鉴权、WAF、Host 改写）
  ▼ wb-connect: nginx :3000（数据面）+ wbexec 控制面 :3101 + edge-helper :3102 + workbench-api :3103
  ├─ /__exec /__jobs /__upload /__download /__pack /__export /__sync /__capabilities /healthz → wbexec :3101
  ├─ /workbench/、/workbench/api/* → 静态工作台 + 只读 JSON（工作台 API）
  ├─ /dsh/*        → dsh :3080        （services/routes.d/dsh.conf）
  ├─ /beszel/      → Beszel hub :8090 （services/routes.d/beszel.conf）
  ├─ /homepage/    → Homepage :3005    （services/routes.d/homepage.conf，basePath=/homepage）
  ├─ /filebrowser/ → FileBrowser :8080 （services/routes.d/filebrowser.conf，baseURL=/filebrowser）
  ├─ /openlist/    → OpenList :5244    （services/routes.d/openlist.conf，site_url=/openlist，保留前缀）
  ├─ /rss/         → WeRSS :8001       （services/routes.d/weress.conf，剥离 /rss 前缀，注入管理员 JWT 免登录）
  ├─ /glances/     → Glances :61208    （services/routes.d/glances.conf，剥离 /glances 前缀）
  ├─ /desktop/     → Selkies 云桌面 :6080（services/routes.d/desktop.conf，剥离 /desktop 前缀，WebSocket）
  ├─ /panel/ /v1/  → wb2api :7863     （services/routes.d/wb2api.conf）
  └─ /_internal/*  → edge-helper 钩子 （services/hooks.json）
```

完整架构见 [docs/architecture.md](docs/architecture.md)；通用网关、控制面 API、工作台、客户端在 wb-connect 仓库。

## 本仓库内容

| 路径 | 作用 |
| --- | --- |
| `services/routes.d/dsh.conf` | `/dsh` 自动登录、WebSocket/SSE 反向代理到 dsh |
| `services/routes.d/wb2api.conf` | `/panel/`、`/v1/` 反向代理，注入本地 wb2api `api_key` |
| `services/routes.d/beszel.conf` | `/beszel/*` 反向代理到 Beszel hub（剥离子路径），WebSocket 转发 |
| `services/hooks.json` | 通用 edge-helper 钩子：dsh `cookie-login`、wb2api `json-header` |
| `services/services.json` | schema 2 服务目录（全部 `route.mode=manual`），供 `/workbench/` 服务入口展示；不生成路由 |
| `services/beszel/start.sh` | 拉起 Beszel hub（`127.0.0.1:8090`，`APP_URL=/beszel/` + `AUTO_LOGIN`） |
| `services/homepage/start.sh` | 拉起 Homepage（`127.0.0.1:3005`，Next.js standalone，`basePath=/homepage`），首次启动复制 `config/` 缺失配置 |
| `services/homepage/build.sh` | 沙箱内构建 Homepage v2.10.0（应用 `homepage-basepath.patch`）到 `/workspace/homepage/app` |
| `services/routes.d/homepage.conf` | `/homepage` → `/homepage/`、`/homepage/*` 保留前缀反代到 Homepage（Next.js basePath） |
| `services/routes.d/filebrowser.conf` | `/filebrowser` → `/filebrowser/`、`/filebrowser/*` 保留前缀反代到 FileBrowser（http.baseURL=/filebrowser） |
| `services/filebrowser/start.sh` | 拉起 FileBrowser Quantum（`127.0.0.1:8080`），首次启动从 `config.yaml` 复制模板 |
| `services/filebrowser/config.yaml` | FileBrowser Quantum 配置模板（`noauth` 免登录、admin 与根目录由 `/workspace/etc/filebrowser.env` 展开） |
| `services/routes.d/openlist.conf` | `/openlist` → `/openlist/`、`/openlist/*` 保留前缀反代到 OpenList（`site_url=/openlist`）；分享网关会用自己的 Bearer 覆盖客户端 `Authorization`，路由无条件注入 admin token 免登录 |
| `services/openlist/start.sh` | 拉起 OpenList（`127.0.0.1:5244`），启动前把 `/workspace/openlist/data/config.json` 规整为回环监听 + `site_url=/openlist`（兼容从 Windows 迁来的数据） |
| `services/routes.d/glances.conf` | `/glances` → `/glances/`、`/glances/*` 剥离前缀反代到 Glances（WebUI/API 使用相对 URL） |
| `services/we-mp-rss/start.sh` | 拉起 WeRSS（we-mp-rss，`127.0.0.1:8001`，venv `/workspace/we-mp-rss/venv`，源码来自 `Kano-u/we-mp-rss` 分支 `deploy/rss-subpath`），首次启动从 `config.example.yaml` 复制 `config.yaml` |
| `services/routes.d/weress.conf` | `/rss` → `/rss/`、`/rss/*` 剥离前缀反代到 WeRSS；分享网关覆盖客户端 `Authorization`，路由无条件注入长期管理员 JWT（`WEMP_ADMIN_JWT`）免登录 |
| `services/we-mp-rss/README.md` | WeRSS 部署说明（分支、`/rss/` 前端重建、环境与本地补丁） |
| `services/glances/start.sh` | 拉起 Glances 5 中文版（`127.0.0.1:61208`，venv `/workspace/glances/venv`，源码来自 `Kano-u/glances` 分支 `feature/zh-cn-localization`），首次启动从 `glances.conf` 复制模板 |
| `services/glances/glances.conf` | Glances Web 配置模板（`127.0.0.1:61208`、`webui_allowed_hosts`） |
| `services/routes.d/desktop.conf` | `/desktop` → `/desktop/`、`/desktop/*` 剥离前缀反代到云桌面（Selkies WebSocket 流式传输） |
| `services/desktop/install.sh` | 安装/刷新云桌面依赖：XFCE、中文字体、Fcitx5 拼音输入法、Electron 运行库、elementary 图标主题、浏览器，建 venv 安装 Selkies，生成桌面启动器与面板 dock 配置 |
| `services/desktop/xfce4-panel.xml` | XFCE 面板布局模板（首次 seed 到桌面 HOME；底部 dock 使用云内浏览器/终端/文件/应用查找器） |
| `services/desktop/start.sh` | 拉起云桌面（`127.0.0.1:6080`，`selkies session --enable-basic-auth=false --session xfce`），幂等看护 |
| `services/desktop/bin/run-browser`、`run-electron` | 云桌面内浏览器与 Electron 应用的启动包装器（`--no-sandbox --disable-gpu` 等容器标志） |
| `services/desktop/README.md` | 云桌面使用说明（访问入口、Electron 应用安装、限制） |
| `services/rustdesk/start.sh` | 拉起 RustDesk direct-IP 服务器（`0.0.0.0:22118`，`direct-server=Y`）和 WS↔TCP 桥（`127.0.0.1:21120`）；从 `/workspace/etc/rustdesk.env` 读 `RUSTDESK_PASSWORD` |
| `services/rustdesk/rd_ws_bridge.py` | WS↔TCP 桥：`server` 沙箱侧（`/rustdesk-ws` → RustDesk 22118），`client` 本机侧（本地 21118 → WSS `/rustdesk-ws`） |
| `services/routes.d/rustdesk.conf` | `/rustdesk-ws` 透传 WebSocket 到本机 RustDesk WS 桥 |
| `scripts/rustdesk-bridge.sh` / `.cmd` | 本机启动 RustDesk 隧道（读取 `.state/rustdesk/local.env` 的分享链接与本地端口，监听 `127.0.0.1:21118`） |
| `services/rustdesk-server/start.sh` | 拉起 RustDesk 自建中转 `hbbs`（21115/21116/21118）+ `hbbr`（21117/21119）；经 `/rustdesk-id`、`/rustdesk-relay` 的 WebSocket 为 PC/安卓两端中转（无需 EasyTier） |
| `services/routes.d/rustdesk-server.conf` | `/rustdesk-id` → hbbs WebSocket 21118、`/rustdesk-relay` → hbbr WebSocket 21119（经分享网关 `?sharecode=...` 鉴权） |
| `services/rustdesk-server/ws-registration.patch` | hbbs `src/rendezvous_server.rs` 补丁：OSS 1.1.16 的 WebSocket 注册/保活/中继路由支持 |
| `services/apollo-relay/start.sh` | 拉起 Apollo/Moonlight 中转的 wstunnel server（`ws://127.0.0.1:21130`），二进制 `/workspace/apollo-relay/wstunnel` |
| `services/routes.d/apollo-relay.conf` | `/apollo-relay` 前缀透传 WebSocket 到 wstunnel server（经分享网关 Cookie 鉴权） |
| `services/apollo-relay/README.md` | Apollo/Moonlight WSS 中转架构与客户端说明 |
| `scripts/apollo-relay-pc.ps1` / `.cmd` | 本机启动 PC 反向隧道（读 `.state/apollo-relay/pc.env`，暴露 Apollo 的 TCP/UDP 端口到沙箱回环） |
| `scripts/apollo-relay-phone.sh` | 手机（root/Termux 管理器）前台运行 wstunnel 客户端，把 `10.66.66.2` 的 Apollo 端口转发进沙箱中转 |
| `scripts/boot.sh` | 拉起 wb2api/dsh 上游，再启动 wb-connect 栈；`watch` 用于保活 |
| `scripts/bootstrap.sh` | 安装 nginx、写 `/workspace/etc/wb.env`、构建 wb-connect 二进制并启动 |
| `stack.env.example` | 配置模板（通用 + dsh/wb2api/Beszel/Homepage/FileBrowser/Glances/Desktop/OpenList/WeRSS） |

## 部署

前提：`wb-connect` 已放在 `/workspace/wb-connect`（或配置 `WB_CONNECT_DIR`）。
升级顺序：先更新 `wb-connect`（使 `SERVICES_FILE` 支持 schema 2 与 `route.mode=manual`），再更新本仓库的
`services/services.json` / `SERVICES_FILE`；旧版 wb-connect 会拒绝 schema 2 清单。

```bash
cd /workspace/workbuddy-exec
SANDBOX_HOST=<sandbox>.app.workbuddy.host PUBLIC_SCHEME=https bash scripts/bootstrap.sh
```

`bootstrap.sh` 会：
1. 安装 nginx（`SKIP_INSTALL=1` 可跳过）；
2. 写入 `/workspace/etc/wb.env`（权限 600），已有配置则补齐 `WB_CONNECT_DIR`/`ROUTES_DIR`/`EDGE_HOOKS_FILE`/`SERVICES_FILE`/`WB_STATE_DIR`/`WB_WORKBENCH_BIND`/`WB_WORKBENCH_PORT`/`BESZEL_*`/`HOMEPAGE_*`/`FILEBROWSER_*`/`GLANCES_*`/`DESKTOP_*`/`OPENLIST_*`/`WEMP_*`；
3. 缺少 wb-connect Go 二进制时调用 `/workspace/wb-connect/scripts/build-go.sh`；
4. 调用 `scripts/boot.sh` 拉起 wb2api/dsh 上游并启动 wb-connect 栈。

WorkBuddy 发布 3000 端口时，启动命令用 `bash scripts/boot.sh watch`。

## 管理命令

```bash
WB_CONNECT_DIR=/workspace/wb-connect
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env start
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env status
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env health
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env diagnostics
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env check
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env reload
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env restart
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env stop
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env logs wbexec --lines 80
```

- 改 `routes.d` / `hooks.json`：`reload` 热加载 nginx（校验失败保留旧配置）；`boot.sh watch` 每 30s 也会自动检测配置版本并热加载。
- 改 `SANDBOX_HOST`、端口、`WB_EXEC_TOKEN`：`restart`（这些变量只在进程启动时读取）。
- 日志按大小自动轮转（`WB_LOG_MAX_BYTES` / `WB_LOG_KEEP`）；`health`/`diagnostics` 输出结构化 JSON。

渲染结果在 `WB_STATE_DIR`（默认 `/workspace/wb-connect/.state`）：
`nginx.conf`、`rendered-routes.d/*.conf`、`services-index.json`、`status.json`、pid 与日志。

## 配置

`/workspace/etc/wb.env` 示例见 `stack.env.example`。关键项：

| 变量 | 说明 |
| --- | --- |
| `WB_CONNECT_DIR` | wb-connect 仓库位置，默认 `/workspace/wb-connect` |
| `ROUTES_DIR` | 本仓库路由片段目录，指向 `/workspace/workbuddy-exec/services/routes.d` |
| `EDGE_HOOKS_FILE` | 本仓库钩子文件，指向 `/workspace/workbuddy-exec/services/hooks.json` |
| `SERVICES_FILE` | 本仓库服务清单，指向 `/workspace/workbuddy-exec/services/services.json`（`manual` 目录，仅工作台展示） |
| `SANDBOX_HOST` / `PUBLIC_SCHEME` | 对外域名与协议；渲染进路由的 Host 与跳转基准 |
| `WB_BIND:WB_PORT` | nginx 公网监听（WorkBuddy 转发到 3000） |
| `WB_CONTROL_BIND:WB_CONTROL_PORT` | wb-connect wbexec 控制面（默认 `127.0.0.1:3101`） |
| `EDGE_BIND:EDGE_PORT` | edge-helper（默认 `127.0.0.1:3102`） |
| `WB_WORKBENCH_BIND:WB_WORKBENCH_PORT` | 工作台只读 JSON API（默认 `127.0.0.1:3103`） |
| `WB_STATE_DIR` | 运行状态，默认 `/workspace/wb-connect/.state` |
| `DSH_HOST:DSH_PORT` | dsh 上游，默认 `127.0.0.1:3080` |
| `DSH_TOKEN_FILE` | dsh token，默认 `/workspace/dsh/web.token` |
| `WB2API_HOST:WB2API_PORT` | wb2api 上游，默认 `127.0.0.1:7863` |
| `WB2API_CONFIG` | wb2api 配置（读取 `api_key`），默认 `/workspace/wb2api/config.json` |
| `WB2API_API_KEY` | 可选；覆盖配置文件里的 `api_key` |
| `BESZEL_HOST:BESZEL_PORT` | Beszel hub 上游，默认 `127.0.0.1:8090` |
| `BESZEL_APP_DIR` / `BESZEL_ENV_FILE` | Beszel 目录与管理员环境文件，默认 `/workspace/beszel`、`/workspace/etc/beszel.env` |
| `HOMEPAGE_HOST:HOMEPAGE_PORT` | Homepage 上游，默认 `127.0.0.1:3005` |
| `HOMEPAGE_APP_DIR` / `HOMEPAGE_ENV_FILE` | Homepage 目录与环境文件，默认 `/workspace/homepage`、`/workspace/etc/homepage.env`（`HOMEPAGE_BASE_PATH=/homepage`、`HOMEPAGE_ALLOWED_HOSTS`） |
| `FILEBROWSER_HOST:FILEBROWSER_PORT` | FileBrowser 上游，默认 `127.0.0.1:8080` |
| `FILEBROWSER_APP_DIR` / `FILEBROWSER_ENV_FILE` | FileBrowser 目录与环境文件，默认 `/workspace/filebrowser`、`/workspace/etc/filebrowser.env`（`FILEBROWSER_BASE_URL=/filebrowser`、`FILEBROWSER_ROOT=/workspace`、`FILEBROWSER_ADMIN_USER`/`FILEBROWSER_ADMIN_PASSWORD`） |
| `GLANCES_HOST:GLANCES_PORT` | Glances 上游，默认 `127.0.0.1:61208` |
| `GLANCES_APP_DIR` / `GLANCES_ENV_FILE` | Glances 目录与环境文件，默认 `/workspace/glances`、`/workspace/etc/glances.env`（venv `/workspace/glances/venv`，`GLANCES_CONFIG=/workspace/glances/glances.conf`） |
| `DESKTOP_HOST:DESKTOP_PORT` | 云桌面上游（Selkies 2.x），默认 `127.0.0.1:6080` |
| `DESKTOP_APP_DIR` / `DESKTOP_ENV_FILE` | 云桌面目录与环境文件，默认 `/workspace/desktop`、`/workspace/etc/desktop.env`（venv `/workspace/desktop/venv`；`desktop.env` 可设 `DESKTOP_LANG=zh_CN.UTF-8`、`DESKTOP_LANGUAGE=zh_CN:zh` 中文界面等；`start.sh` 默认导出 Fcitx5 拼音所需的 GTK/Qt/XIM 输入法环境） |
| `OPENLIST_HOST:OPENLIST_PORT` | OpenList 上游，默认 `127.0.0.1:5244` |
| `OPENLIST_APP_DIR` / `OPENLIST_ENV_FILE` | OpenList 目录与环境文件，默认 `/workspace/openlist`、`/workspace/etc/openlist.env`（`OPENLIST_BIND`、`OPENLIST_DATA_DIR`、`OPENLIST_BASE_PATH=/openlist`） |
| `OPENLIST_ADMIN_TOKEN` | 必填（仅云端 `wb.env`，不入库）：`openlist admin token` 的输出；分享网关会覆盖客户端 `Authorization`，路由无条件注入它实现免登录，缺键会让路由渲染失败 |
| `RUSTDESK_WS_HOST:RUSTDESK_WS_PORT` | RustDesk WS 桥上游，默认 `127.0.0.1:21120`（`/rustdesk-ws` 路由） |
| `RUSTDESK_APP_DIR` / `RUSTDESK_ENV_FILE` | RustDesk 目录与环境文件，默认 `/workspace/rustdesk`、`/workspace/etc/rustdesk.env`（含 `RUSTDESK_PASSWORD`、`RUSTDESK_DIRECT_PORT=22118`、`RUSTDESK_WS_BIND=127.0.0.1`、`RUSTDESK_WS_PORT=21120`；`RustDesk` 配置在 `/workspace/rustdesk/home/.config/rustdesk`） |
| `RUSTDESK_SERVER_RELAY_HOST` 等 | 仅 `/workspace/etc/rustdesk-server.env`：`RUSTDESK_SERVER_RELAY_HOST=10.26.26.4`、`RUSTDESK_SERVER_HBBS_PORT=21116`、`RUSTDESK_SERVER_HBBR_PORT=21117`、`RUSTDESK_SERVER_DATA_DIR=/workspace/rustdesk-server/data`；服务端公钥在 `/workspace/rustdesk-server/data/id_ed25519.pub`。客户端启用 Use WebSocket，ID Server 填 `wss://<SANDBOX_HOST>/rustdesk-id?sharecode=...`，Relay Server 填 `wss://<SANDBOX_HOST>/rustdesk-relay?sharecode=...`，Key 填该公钥 |
| `RUSTDESK_SERVER_WS_HOST` / `RUSTDESK_SERVER_HBBS_WS_PORT` / `RUSTDESK_SERVER_HBBR_WS_PORT` | RustDesk 中转的 WebSocket 上游，默认 `127.0.0.1` / `21118` / `21119`（`/rustdesk-id`、`/rustdesk-relay` 路由占位符） |
| `APOLLO_RELAY_WS_HOST` / `APOLLO_RELAY_WS_PORT` | Apollo/Moonlight 中转的 wstunnel 上游，默认 `127.0.0.1` / `21130`（`/apollo-relay` 路由占位符） |
| `APOLLO_RELAY_APP_DIR` / `APOLLO_RELAY_ENV_FILE` | Apollo 中转目录与环境文件，默认 `/workspace/apollo-relay`、`/workspace/etc/apollo-relay.env`；服务端二进制 `/workspace/apollo-relay/wstunnel` |

路由片段支持占位符：`@@SANDBOX_HOST@@`、`@@PUBLIC_SCHEME@@`、`@@DSH_HOST@@`、`@@DSH_PORT@@`、`@@WB2API_HOST@@`、`@@WB2API_PORT@@` 等，配置里的任意 `KEY` 都可写成 `@@KEY@@`。

`services/services.json` 使用 wb-connect schema 2，八个现有服务（dsh、wb2api、Beszel、Homepage、FileBrowser、Glances、Desktop、OpenList）均以 `route.mode=manual` 登记，路由仍由
`services/routes.d/*.conf` 提供；清单只用于 `/workbench/` 的服务入口展示，不生成 nginx 配置。
异步任务、操作监控（`WB_AUDIT_FILE`/`WB_AUDIT_RETENTION`）、文件传输、显式目录导出（`WB_SNAPSHOT_TIMEOUT`）、项目目录同步（`WB_SYNC_TIMEOUT`、`WB_SYNC_RCLONE_CONFIG`）、工作台、日志轮转与诊断的可选配置项见 `stack.env.example`（默认值在 wb-connect）。

## 验证

```bash
# 渲染 + nginx 语法检查
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
nginx -t -c /workspace/wb-connect/.state/nginx.conf

# 服务状态与健康检查
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env status
```

## 调用示例

控制接口由 wb-connect 提供（`/__exec`、`/__jobs`、`/__upload`、`/__download`、`/__pack`、`/__export`、`/__sync`、`/__capabilities`、`/healthz`），客户端在 wb-connect 的 `client/wbexec.py`（自动 gzip+base64 包装命令以绕过 WAF，并处理 Cookie、上传/下载续传、显式目录导出与 rsync/rclone 项目同步）：

```bash
LINK="https://<sandbox>.app.workbuddy.host/?sharecode=XXXX"
python D:/2/wb-connect/client/wbexec.py --url "$LINK" -- "uname -a && ls -la /workspace"
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload local.tgz --remote /tmp/local.tgz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --download /tmp/x.tgz --output local.tgz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --export /workspace/project --output project.tar.gz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --sync /workspace/project --sync-to /mnt/nas/project
```

- `--export`：显式导出目录/文件（`tar.gz`/`tar`/`tar.zst`，内嵌 `.wb-export/manifest.json` 与 `SHA256SUMS`，并下载 `.manifest.json`/`.sha256` sidecar）。
- `--sync`：`--sync-to` 推送或 `--sync-from` 拉取单个项目目录，底层调用系统 `rsync` 或 `rclone`；支持 `--sync-delete`、`--sync-dry-run`、`--sync-exclude`、`--sync-config`、`--sync-ssh-key`/`--sync-ssh-port`，大目录可加 `--timeout 600`。

文档基线：本仓库文档与配置已对齐 wb-connect 提交 `2ccd1fe`（操作监控 `/__activity` 与工作台「操作监控」面板）；下次更新前先对比 `git -C D:/2/wb-connect log 2ccd1fe..HEAD`。

浏览器访问 `https://<sandbox>.app.workbuddy.host/workbench/` 可使用工作台（服务状态、操作监控、异步任务与 SSE 日志、上传下载、诊断）。长任务可直接调用 `/__jobs`，API 见 `D:/2/wb-connect/connect/README.md`。

## 安全说明

- **分享链接 = 该沙箱的 root 远程执行权限**，只用于临时/一次性沙箱，不要发到公开场所。
- 默认依赖 WorkBuddy 网关做访问控制；如需额外一层，可在 wb.env 设置 `WB_EXEC_TOKEN`。
- 首选用直连分享链接；不默认使用 `*.kanou.ccwu.cc`、Cloudflare Tunnel 或 Worker 自定义域名。
