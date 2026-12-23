# 架构：wbexec 配置仓库（服务部署层）

`wbexec` 现在是**配置仓库**：只描述「同一 WorkBuddy 沙箱里部署哪些服务」。
通用反向代理、控制面、鉴权钩子引擎在独立仓库 `wb-connect`（默认 `/workspace/wb-connect`）。

```text
wb-connect（通用基础设施）                 wbexec（本仓库，服务配置）
  nginx 数据面 + wbexec 控制面               services/routes.d/dsh.conf
  edge-helper 钩子引擎          ◄──────────  services/routes.d/wb2api.conf
                                            services/routes.d/beszel.conf
  wbstack 渲染/启动/看护                      services/hooks.json
  workbench 页面 + 只读 API                   services/beszel/start.sh
                                            scripts/boot.sh / bootstrap.sh
                                            stack.env.example
```

## 1. 拓扑

```text
公网 https://<SANDBOX_HOST>/...?sharecode=...
  │
  ▼ WorkBuddy 分享网关（鉴权、WAF、Host 改写为 127.0.0.1）
  │ :3000
  ▼
nginx（wb-connect 提供，唯一公网端口）
  ├─ /__exec、/__jobs、/__upload、/__download、/__pack、/__export、/__sync、/__capabilities、/healthz
  │                                            → wb-connect wbexec :3101
  ├─ /workbench/                               → 静态工作台页面（wb-connect edge/workbench）
  ├─ /workbench/api/*                          → wbstack workbench-api :3103（只读 JSON）
  ├─ /sw.js                                    → 自销毁 Service Worker
  ├─ /dsh/*        → 127.0.0.1:3080  dsh（services/routes.d/dsh.conf，自动登录 + WS/SSE）
  ├─ /panel/* /v1/*→ 127.0.0.1:7863  wb2api（services/routes.d/wb2api.conf）
  ├─ /beszel/*     → 127.0.0.1:8090  Beszel hub（services/routes.d/beszel.conf，剥离 /beszel 前缀）
  ├─ /homepage/*   → 127.0.0.1:3005  Homepage（services/routes.d/homepage.conf，Next.js basePath=/homepage，保留前缀）
  ├─ /filebrowser/*→ 127.0.0.1:8080  FileBrowser（services/routes.d/filebrowser.conf，http.baseURL=/filebrowser，保留前缀）
  ├─ /openlist/*    → 127.0.0.1:5244  OpenList（services/routes.d/openlist.conf，site_url=/openlist，保留前缀 + admin token 免登录）
  ├─ /rss/*         → 127.0.0.1:8001  WeRSS（services/routes.d/weress.conf，剥离 /rss 前缀 + 注入管理员 JWT 免登录）
  ├─ /pi/*          → 127.0.0.1:30141 Pi Web（services/routes.d/pi-web.conf，Next.js basePath=/pi，保留前缀；/pi/ 由 Next 308 到 /pi）
  ├─ /glances/*    → 127.0.0.1:61208  Glances（services/routes.d/glances.conf，剥离 /glances 前缀）
  ├─ /desktop/*    → 127.0.0.1:6080  Selkies 云桌面（services/routes.d/desktop.conf，剥离 /desktop 前缀，WS 流式传输）
  ├─ /              → JSON 404（ROOT_CONF_FILE include，未部署根路径应用时的默认兜底）
  ├─ /_internal/dsh-auth   → edge-helper :3102（cookie-login 钩子，读 /workspace/dsh/web.token）
  ├─ /_internal/wb2api-key → edge-helper :3102（json-header 钩子，读 /workspace/wb2api/config.json）
  └─ 其余 → 404

上游服务（本仓库 scripts/boot.sh 按需拉起）：
  wb2api  /workspace/wb2api/wb2api      → 127.0.0.1:7863
  dsh     /workspace/dsh/start-web.sh   → 127.0.0.1:3080
  Beszel  /workspace/beszel/beszel      → 127.0.0.1:8090（由 services/beszel/start.sh 看护）
  Homepage /workspace/homepage/app/server.js → 127.0.0.1:3005（由 services/homepage/start.sh 看护）
  FileBrowser /workspace/filebrowser/filebrowser → 127.0.0.1:8080（由 services/filebrowser/start.sh 看护）
  OpenList /workspace/openlist/openlist server → 127.0.0.1:5244（由 services/openlist/start.sh 看护）
  Glances /workspace/glances/venv/bin/glances → 127.0.0.1:61208（由 services/glances/start.sh 看护）
  WeRSS   /workspace/we-mp-rss/venv/bin/python main.py → 127.0.0.1:8001（由 services/we-mp-rss/start.sh 看护）
  Desktop /workspace/desktop/venv/bin/selkies session → 127.0.0.1:6080（由 services/desktop/start.sh 看护）
  Pi Web  /workspace/pi-web/app/bin/pi-web.js → 127.0.0.1:30141（由 services/pi-web/start.sh 看护）
```

## 2. 目录

| 路径 | 作用 |
| --- | --- |
| `services/routes.d/dsh.conf` | `/dsh` → `/dsh/`、自动登录 `auth_request`、流式/WS 转发到 dsh；使用 `@@DSH_HOST@@`、`@@DSH_PORT@@`、`@@SANDBOX_HOST@@`、`@@PUBLIC_SCHEME@@` 占位符 |
| `services/routes.d/wb2api.conf` | `/panel` 重定向、`/panel/`、`/v1`、`/v1/` 转发到 wb2api；注入本地 `api_key` 覆盖客户端 `Authorization` |
| `services/routes.d/beszel.conf` | `/beszel` 重定向、`/beszel/*` 剥离前缀转发到 Beszel hub；支持 WebSocket，超时 360s |
| `services/homepage/start.sh` | 拉起 Homepage 独立构建（Node `server.js`，`127.0.0.1:3005`），首次启动复制 `services/homepage/config/` 缺失配置 |
| `services/homepage/build.sh` | 在沙箱内从 v2.10.0 源码打补丁（`homepage-basepath.patch`，`basePath=/homepage`）并 `pnpm build`，产物落到 `/workspace/homepage/app` |
| `services/routes.d/homepage.conf` | `/homepage` → `/homepage/`、`/homepage/*` 保留前缀转发到 Homepage（Next.js basePath 需要完整前缀） |
| `services/filebrowser/start.sh` | 拉起 FileBrowser Quantum（`127.0.0.1:8080`），首次启动从 `services/filebrowser/config.yaml` 复制配置模板；管理员与根目录来自 `/workspace/etc/filebrowser.env` |
| `services/filebrowser/config.yaml` | FileBrowser Quantum 配置模板（`http.baseURL=/filebrowser`、`trustProxyHeaders`、数据目录、source `/workspace`、`noauth` 免登录 + password admin 回退） |
| `services/routes.d/filebrowser.conf` | `/filebrowser` → `/filebrowser/`、`/filebrowser/*` 保留前缀转发到 FileBrowser（`http.baseURL` 需要完整前缀） |
| `services/openlist/start.sh` | 拉起 OpenList（`127.0.0.1:5244`，`openlist server --data /workspace/openlist/data`）；启动前幂等规整 `data/config.json`：回环监听、`site_url=/openlist`、Windows 反斜杠路径转 POSIX |
| `services/routes.d/openlist.conf` | `/openlist` → `/openlist/`、`/openlist/*` 保留前缀转发到 OpenList（`site_url=/openlist`）；分享网关用自己的 Bearer 覆盖客户端 `Authorization`，路由无条件注入 `OPENLIST_ADMIN_TOKEN` 免登录 |
| `services/glances/start.sh` | 拉起 Glances 5（`glances -w -B 127.0.0.1 -p 61208 -C glances.conf`，venv `/workspace/glances/venv`），首次启动从 `services/glances/glances.conf` 复制模板 |
| `services/glances/glances.conf` | Glances Web 配置模板（`bind_address=127.0.0.1`、`port=61208`、`webui_allowed_hosts=*`；不设 `url_prefix`） |
| `services/routes.d/glances.conf` | `/glances` → `/glances/`、`/glances/*` 剥离前缀转发到 Glances（WebUI/API 用相对 URL） |
| `services/we-mp-rss/start.sh` | 拉起 WeRSS（`127.0.0.1:8001`，venv `/workspace/we-mp-rss/venv`，Python 3.13），首次启动从 `config.example.yaml` 复制 `config.yaml` |
| `services/routes.d/weress.conf` | `/rss` → `/rss/`、`/rss/*` 剥离前缀转发到 WeRSS；无条件注入 `WEMP_ADMIN_JWT`（管理员 JWT）免登录 |
| `services/pi-web/start.sh` | 拉起 Pi Web（`/workspace/pi-web/app/bin/pi-web.js --port 30141 --hostname 127.0.0.1 --no-open`，Node 22），数据 `/workspace/pi-web/agent`（`PI_CODING_AGENT_DIR`）与 `/workspace/pi-web/home`（`HOME`），环境 `/workspace/etc/pi-web.env`（`PI_WEB_BASE_PATH=/pi`，无密码靠分享网关鉴权） |
| `services/pi-web/build.sh` | 在 `/workspace/pi-web/app` 执行 `npm ci` + `PI_WEB_BASE_PATH=/pi npm run build`（源码为 `Kano-u/pi-web` 分支 `kano` + 子路径补丁） |
| `services/routes.d/pi-web.conf` | `/pi` 与 `/pi/*` 保留前缀转发到 Pi Web（Next.js `basePath=/pi`）；`/pi/` 由 Next 308 到 `/pi`，不做 nginx 反向重定向 |
| `services/desktop/install.sh` | 安装/刷新云桌面依赖（apt XFCE/中文字体/Fcitx5 拼音/elementary 图标主题/Electron 运行库/浏览器，venv 安装 Selkies，桌面启动器与 dock 启动器） |
| `services/desktop/xfce4-panel.xml` | XFCE 面板布局模板（首次 seed 到 `/workspace/desktop/home/.config/xfce4/xfconf/xfce-perchannel-xml/`，dock 使用云内应用启动器） |
| `services/desktop/start.sh` | 拉起云桌面（`selkies session --port 6080 --enable-basic-auth=false --session xfce`，`127.0.0.1:6080`），幂等看护 |
| `services/desktop/bin/run-browser`、`bin/run-electron` | 云桌面内浏览器与 Electron 应用启动包装器（`--no-sandbox --disable-gpu --disable-dev-shm-usage`） |
| `services/routes.d/desktop.conf` | `/desktop` → `/desktop/`、`/desktop/*` 剥离前缀转发到 Selkies，WebSocket 升级 + 长超时 + 关闭缓冲 |
| `services/hooks.json` | 声明 `/_internal/dsh-auth`（cookie-login）与 `/_internal/wb2api-key`（json-header） |
| `services/services.json` | schema 2 服务目录：dsh、wb2api、Beszel、Homepage、FileBrowser、Glances、Desktop、OpenList、WeRSS、Pi Web 以 `route.mode=manual` 登记，仅用于工作台展示 |
| `services/beszel/start.sh` | 拉起 Beszel hub（`beszel serve --http 127.0.0.1:8090`）；`APP_URL` 指向 `/beszel/`，`AUTO_LOGIN` 自动登录唯一管理员 |
| `services/routes.d/beszel.conf` | `/beszel` → `/beszel/`、`/beszel/*` 剥离前缀转发到 Beszel hub，支持 Upgrade |
| `scripts/boot.sh` | 拉起 wb2api/dsh 上游，再调用 `$WB_CONNECT_DIR/bin/wbstack start`；`watch` 模式用于发布 3000 端口保活（30s 周期，配置变化自动热加载） |
| `scripts/bootstrap.sh` | 安装 nginx（可跳过）、写 `/workspace/etc/wb.env`、构建 wb-connect Go 二进制、调用 boot.sh |
| `stack.env.example` | 完整配置模板（通用 + 异步任务/上传/导出/同步/工作台/诊断 + dsh/wb2api/Beszel/Homepage/FileBrowser/Glances/Desktop/OpenList/WeRSS/Pi Web） |

## 3. 配置

`/workspace/etc/wb.env` 同时包含通用配置与本仓库的服务配置，关键项：

```ini
WB_CONNECT_DIR=/workspace/wb-connect
ROUTES_DIR=/workspace/workbuddy-exec/services/routes.d
EDGE_HOOKS_FILE=/workspace/workbuddy-exec/services/hooks.json
SERVICES_FILE=/workspace/workbuddy-exec/services/services.json

SANDBOX_HOST=<sandbox>.app.workbuddy.host
PUBLIC_SCHEME=https
WB_BIND=0.0.0.0
WB_PORT=3000
WB_CONTROL_BIND=127.0.0.1
WB_CONTROL_PORT=3101
EDGE_BIND=127.0.0.1
EDGE_PORT=3102
WB_WORKBENCH_BIND=127.0.0.1
WB_WORKBENCH_PORT=3103
WB_STATE_DIR=/workspace/wb-connect/.state

DSH_HOST=127.0.0.1
DSH_PORT=3080
DSH_TOKEN_FILE=/workspace/dsh/web.token
WB2API_HOST=127.0.0.1
WB2API_PORT=7863
WB2API_CONFIG=/workspace/wb2api/config.json

BESZEL_HOST=127.0.0.1
BESZEL_PORT=8090
BESZEL_APP_DIR=/workspace/beszel
BESZEL_ENV_FILE=/workspace/etc/beszel.env

HOMEPAGE_HOST=127.0.0.1
HOMEPAGE_PORT=3005
HOMEPAGE_APP_DIR=/workspace/homepage
HOMEPAGE_ENV_FILE=/workspace/etc/homepage.env

FILEBROWSER_HOST=127.0.0.1
FILEBROWSER_PORT=8080
FILEBROWSER_APP_DIR=/workspace/filebrowser
FILEBROWSER_ENV_FILE=/workspace/etc/filebrowser.env

GLANCES_HOST=127.0.0.1
GLANCES_PORT=61208
GLANCES_APP_DIR=/workspace/glances
GLANCES_ENV_FILE=/workspace/etc/glances.env

DESKTOP_HOST=127.0.0.1
DESKTOP_PORT=6080
DESKTOP_APP_DIR=/workspace/desktop
DESKTOP_ENV_FILE=/workspace/etc/desktop.env

OPENLIST_HOST=127.0.0.1
OPENLIST_PORT=5244
OPENLIST_APP_DIR=/workspace/openlist
OPENLIST_ENV_FILE=/workspace/etc/openlist.env
OPENLIST_ADMIN_TOKEN=<openlist admin token>   # 仅云端 wb.env，不入库

WEMP_HOST=127.0.0.1
WEMP_PORT=8001
WEMP_APP_DIR=/workspace/we-mp-rss
WEMP_ENV_FILE=/workspace/etc/wemp.env
WEMP_ADMIN_JWT=<长期管理员 JWT>   # 仅云端 wb.env，不入库
```

`wb-connect/bin/wbstack` 会用配置里所有 `KEY` 渲染 `ROUTES_DIR/*.conf` 中的 `@@KEY@@` 占位符，再启动 nginx。
异步任务（`WB_MAX_JOBS`/`WB_JOB_TIMEOUT` 等）、操作监控（`WB_AUDIT_FILE`/`WB_AUDIT_RETENTION`）、上传上限、显式目录导出（`WB_SNAPSHOT_TIMEOUT`）、项目目录同步（`WB_SYNC_TIMEOUT`、`WB_SYNC_RCLONE_CONFIG`）、日志轮转与诊断阈值等可选键见 `stack.env.example`。
`services/services.json`（schema 2）中的九个服务全部使用 `route.mode=manual`：dsh/wb2api 需要手写路由里的
自动登录、Authorization 注入与跳转，Beszel 使用 `/beszel/` 子路径与 `AUTO_LOGIN`，Homepage 使用 `/homepage/` 子路径并保留前缀（Next.js `basePath`），FileBrowser 使用 `/filebrowser/` 子路径并保留前缀（`http.baseURL` + `noauth` 免登录），Glances 使用 `/glances/` 子路径并剥离前缀（Glances 5 WebUI 用相对 URL，`glances.conf` 不设 `url_prefix`），Desktop 使用 `/desktop/` 子路径并剥离前缀（Selkies 2.x 客户端从页面 URL 推导前缀，WebSocket `/api/websockets` 相对当前前缀，`--enable-basic-auth=false` 免登录），OpenList 使用 `/openlist/` 子路径并保留前缀（`site_url=/openlist`，分享网关会覆盖客户端 `Authorization`，nginx 无条件注入 admin token 免登录），WeRSS 使用 `/rss/` 子路径并剥离前缀（we-mp-rss 前端 base=/rss/，分享网关覆盖 Authorization，nginx 无条件注入长期管理员 JWT）。`manual` 条目
只写入 `services-index.json` 供 `/workbench/` 展示，不生成 `rendered-services.d/*.conf`；现有路由与行为不变。
升级时先更新 `wb-connect`，再让本仓库的 `SERVICES_FILE` 指向 schema 2 清单；旧版 wb-connect 不支持 schema 2。

## 4. 鉴权与 Host

- 分享网关会把外部 `Host` 改写成 `127.0.0.1`。dsh/wb2api 路由把上游 `Host`/`X-Forwarded-Host` 设为
  `@@SANDBOX_HOST@@`，避免 dsh 的 `Origin != Host` 403，并让 cookie 名按公开域名哈希。
- dsh 自动登录：nginx `auth_request /_internal/dsh-auth` → edge-helper 检查
  `dsh-auth-<base64url(sha256(SANDBOX_HOST))>` cookie；没有则读取 `DSH_TOKEN_FILE` 返回 401 +
  `X-Login-Location: /dsh/?token=<TOKEN>`，nginx 302 到该地址；dsh 完成登录后浏览器带 cookie。token 轮换自动生效。
- wb2api：nginx `auth_request /_internal/wb2api-key` → edge-helper 读取 `WB2API_CONFIG` 的 `api_key`
  （`WB2API_API_KEY` 可覆盖），返回 `X-WB-Api-Key`；nginx 用 `Authorization: Bearer $wb2api_key` 覆盖客户端头。
- `/sw.js` 固定返回自销毁 worker，防止根作用域 Service Worker 劫持 `/dsh/`、`/panel/`。
- Beszel：`services/beszel/start.sh` 读取 `/workspace/etc/beszel.env`（`BESZEL_EMAIL`/`BESZEL_PASSWORD`，以及
  本机 agent 的 `BESZEL_AGENT_KEY`/`BESZEL_AGENT_TOKEN`）并以 `APP_URL=https://@@SANDBOX_HOST@@/beszel/`、`AUTO_LOGIN=<email>`
  启动；PocketBase 前端与 API 都走 `/beszel/` 子路径，`AUTO_LOGIN` 让分享网关后唯一管理员免登录（网关会剥离客户端
  `Authorization`）。本机 `beszel-agent` 通过 `http://127.0.0.1:8090` WebSocket 上报，并用 universal token 自动登记
  `cloud-sandbox` 系统。
- Homepage：`services/homepage/start.sh` 读取 `/workspace/etc/homepage.env`，以 `HOMEPAGE_BASE_PATH=/homepage`
  启动 standalone Node 服务（`server.js`）；nginx 保留 `/homepage` 前缀转发（不做前缀剥离）。`basePath` 是
  Next.js 构建期配置，需用 `services/homepage/build.sh` 打补丁后重新构建；浏览器端 `fetch('/api/...')`
  由补丁统一加 `/homepage` 前缀，`HOMEPAGE_ALLOWED_HOSTS` 允许 `SANDBOX_HOST` 与本地回环。
- FileBrowser：`services/filebrowser/start.sh` 读取 `/workspace/etc/filebrowser.env`，以 `http.baseURL=/filebrowser`
  启动 FileBrowser Quantum（`127.0.0.1:8080`）；nginx 保留 `/filebrowser` 前缀转发。`trustProxyHeaders` +
  `trustedProxies` 信任本机 nginx 的 `X-Forwarded-*`，`externalUrl` 只填 `https://@@SANDBOX_HOST@@`。
  配置 `auth.methods.noauth: true` 免登录：每个请求直接认证为 `FILEBROWSER_ADMIN_USER` 对应的管理员（bypass 需要
  `filebrowser_quantum_jwt` Cookie 的登录流程，也不依赖网关会剥离的 `Authorization`）；`password` 块保留作为回退，
  `adminPassword` 每次启动重新应用，改密码需改 env 并重启。
- OpenList：`services/openlist/start.sh` 读取 `/workspace/etc/openlist.env`，以 `openlist server --data /workspace/openlist/data`
  启动（`127.0.0.1:5244`），启动前把 `data/config.json` 规整为 `scheme.address=127.0.0.1`、`site_url=/openlist`、`force=true`
  并把迁移自 Windows 的反斜杠路径（`data\data.db` 等）转成 POSIX；nginx 保留 `/openlist` 前缀转发（OpenList 用 `site_url`
  原生支持子路径）。OpenList 后端只认 `Authorization` 头，而分享网关不会透传它——实测（2026-12-20）网关会把自己的
  `Bearer …`（54 字符）覆盖到客户端 `Authorization` 上，不论客户端是否发送，OpenList 收到后报 `token is invalidated`；
  前端只靠 `GET /api/me` 判断登录态，因此路由**无条件**注入 `OPENLIST_ADMIN_TOKEN`（`openlist admin token`，随 `data.db`
  迁移不变），所有入口都自动以 admin 身份登录（同 FileBrowser `noauth`）。不要写成“为空才注入”：经网关的请求该头永不为空。
  缺 `OPENLIST_ADMIN_TOKEN` 键会让路由占位符渲染失败，部署时先把 token 写入 `wb.env` 再上传路由文件。
- WeRSS（we-mp-rss）：`services/we-mp-rss/start.sh` 读取 `/workspace/etc/wemp.env`，以
  `/workspace/we-mp-rss/venv/bin/python main.py -job True -init True` 启动（`127.0.0.1:8001`，SQLite `data/db.db`）。
  源码为 `Kano-u/we-mp-rss` 分支 `deploy/rss-subpath`，前端以 `/rss/` 为 base 构建并覆盖 `static/`，nginx 剥离 `/rss/`
  前缀转发（`/rss/api/v1/...` → `/api/v1/...`、`/rss/feed/...` → `/feed/...`）。分享网关覆盖客户端 `Authorization`，
  所以路由无条件注入 `WEMP_ADMIN_JWT`（用 `SECRET_KEY` 签发、`sub=admin`、exp=2100），前端路由守卫无本地 token 时直接
  `verifyToken()`、WebSocket 回退读取 `Authorization`，实现免登录。`RSS_BASE_URL=https://<SANDBOX_HOST>/rss/` 让生成的
  feed/OPML 链接带部署前缀；`HOST=127.0.0.1` 限制只监听回环；抓取正文的 Playwright 复用系统 `/usr/bin/google-chrome`
  （`BROWSER_TYPE=chromium`，无需下载 Playwright 浏览器）；`REDIS_SERVER_ENABLED=False`/`REDIS_URL=` 用进程内队列状态。
  缺 `WEMP_ADMIN_JWT` 键会让路由占位符渲染失败。README 见 `services/we-mp-rss/README.md`。
- Glances：`services/glances/start.sh` 以 `/workspace/glances/venv/bin/glances -w -B 127.0.0.1 -p 61208 -C /workspace/glances/glances.conf`
  启动（venv 从 `Kano-u/glances` 分支 `feature/zh-cn-localization` 源码安装 `glances[web]` 5.0.1_dev1，默认界面语言 `zh_CN`，Python ≥3.11）；nginx 剥离 `/glances` 前缀转发到 `127.0.0.1:61208`
  （Glances 5 WebUI/API 使用相对 URL，文档 Option A，无需 `url_prefix`）。上游只绑回环，Glances 默认只接受
  localhost/127.0.0.1 的 `Host`，`start.sh` 用 `GLANCES_OUTPUTS__WEBUI_ALLOWED_HOSTS=<SANDBOX_HOST>,127.0.0.1,localhost`
  放行 nginx 转发的 `Host: @@SANDBOX_HOST@@`；不设密码/不接 edge-helper，由分享网关鉴权（网关会剥离 `Authorization`）。
- 云桌面：`services/desktop/start.sh` 读取 `/workspace/etc/desktop.env`，设置桌面隔离的 `HOME`/XDG（`/workspace/desktop/home`、`/workspace/desktop/run`）、软件 GL 与中文界面语言（`DESKTOP_LANG=zh_CN.UTF-8`、`DESKTOP_LANGUAGE=zh_CN:zh`，导出为 `LANG`/`LANGUAGE`；`install.sh` 负责生成 `zh_CN.UTF-8` locale，XFCE 中文翻译随包安装），并导出 Fcitx5 拼音的 `GTK_IM_MODULE=fcitx`、`QT_IM_MODULE=fcitx`、`XMODIFIERS=@im=fcitx`、`SDL_IM_MODULE=fcitx`；`install.sh` 安装 Fcitx5/Pinyin 并 seed XFCE autostart 与默认拼音 profile（`ActiveByDefault=True`），
  以 `selkies session --port 6080 --addr 127.0.0.1 --enable-basic-auth=false --session xfce` 启动（同进程拉起 Xvfb/dbus/PulseAudio 与 XFCE）；
  nginx 剥离 `/desktop` 前缀转发到 `127.0.0.1:6080`，保留 WebSocket 升级、关闭缓冲、读写超时 3600s。Selkies web 客户端用相对资源路径并从页面 URL
  推导前缀，WebSocket 为同前缀的 `/desktop/api/websockets`（实测直连公网 101）；`/desktop/api/status` 返回当前模式（默认 `websockets`，`/desktop/api/webrtc/signaling` 此时返回 409）。不设密码/不接 edge-helper，由分享网关鉴权。Electron 应用由
  `/workspace/desktop/bin/run-electron` 启动（自动带 `--no-sandbox --disable-gpu --disable-dev-shm-usage`、`ELECTRON_DISABLE_SANDBOX=1`、`APPIMAGE_EXTRACT_AND_RUN=1`），
  云内浏览器由 `/workspace/desktop/bin/run-browser` 启动。

## 5. 使用

```bash
# 先准备 wb-connect（/workspace/wb-connect）并构建二进制
bash /workspace/wb-connect/scripts/build-go.sh

# 首次部署/重建配置（会安装 nginx、写 /workspace/etc/wb.env 并启动）
SANDBOX_HOST=<sandbox>.app.workbuddy.host PUBLIC_SCHEME=https bash scripts/bootstrap.sh

# 日常保活（适合作为 WorkBuddy 发布 3000 端口的启动命令）
bash scripts/boot.sh watch

# 管理 wb-connect 栈
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env status
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env health
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env diagnostics
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env check
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env reload
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env restart
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env stop
```

- 改路由片段/钩子用 `reload`；改 `SANDBOX_HOST`、端口、`WB_EXEC_TOKEN` 等进程环境变量用 `restart`。
- `wbstack start` 幂等，`boot.sh watch` 每 30s 调用它，配置版本变化时自动热加载并轮转日志。
- 日志写入 `WB_STATE_DIR/{nginx-access,nginx-error,wbexec,edge,workbench}.log`，按大小轮转。
- 浏览器工作台：`https://<SANDBOX_HOST>/workbench/`（服务状态、任务/SSE 日志、上传下载、诊断）；
  `workbench-api` 监听 `127.0.0.1:3103`，nginx `/workbench/api/*` 转发，配置版本头带 `X-WB-Config`。

验证配置渲染：

```bash
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
nginx -t -c "$WB_STATE_DIR/nginx.conf"
```

控制面 `/__exec`、`/__jobs`、`/__upload`、`/__download`、`/__pack`、`/__export`、`/__sync`、`/__capabilities`、`/healthz` 的 API 与客户端见 wb-connect 仓库：
`client/wbexec.py`、`connect/README.md`、`docs/architecture.md`。远程命令请使用 `client/wbexec.py`
（自动 gzip+base64 包装绕过 WAF，支持异步任务、上传下载续传、显式目录导出与 rsync/rclone 项目同步）。

- 目录导出（`/__export`）：仅导出显式列出的路径，归档内嵌 `.wb-export/manifest.json` 与 `SHA256SUMS`，旁边生成 `.manifest.json`/`.sha256` sidecar，不覆盖已有输出。
- 项目同步（`/__sync`）：只同步单个项目目录，支持 `push`/`pull`、本地路径/ssh/rsync daemon/rclone/s3/gs/sftp 地址；默认不删除目标多余文件，失败/超时清理暂存目录。

文档基线：本仓库文档与配置对齐 wb-connect 提交 `e23ed05`（阶段 D1/D2）。下次更新前对比 `git -C D:/2/wb-connect log e23ed05..HEAD`。
