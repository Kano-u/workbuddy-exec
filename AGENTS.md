# AGENTS.md

本仓库是 **WorkBuddy 云端沙箱的服务配置仓库**（dsh、wb2api、Beszel、Homepage、WeRSS 等路由与鉴权钩子）。
通用反向代理、控制面、钩子引擎在独立仓库 **wb-connect**（默认 `/workspace/wb-connect`，本机 `D:/2/wb-connect`）。
选择入口时严格遵守以下优先级：

## 本机仓库位置

- **wbexec**（本仓库）：`D:/2/wbexec`（GitHub `Kano-u/workbuddy-exec`）— 沙箱服务配置（routes/hooks/boot/bootstrap/stack.env）。
- **wb-connect**：`D:/2/wb-connect`（GitHub `Kano-u/wb-connect`）— 通用反向代理、控制面、鉴权钩子与客户端。
- **wb-backup**：`D:/2/wb-backup`（GitHub `Kano-u/wb-backup`）— 沙箱备份清单与脚本（restic 本地仓库、每日 03:30 调度、OpenList 镜像），部署到沙箱 `/workspace/wb-backup`，由 `scripts/boot.sh` 拉起调度。

## 访问入口优先级

1. **直连（首选）**：WorkBuddy 分享链接 `https://<sandbox>.app.workbuddy.host/...`（必须带 `?sharecode=...`）。
   能用直连就用直连，不要为了“绕过 WAF”或“稳定”改用隧道。
2. **EasyTier 虚拟网（次选）**：仅当直连不可用、被腾讯云 WAF 拦截或本机网络受限时，使用
   `http://10.26.26.4:3000`（Windows/手机需已加入 EasyTier 虚拟网）。
3. **避免 `*.kanou.ccwu.cc`、Cloudflare Tunnel（命名隧道/Quick Tunnel）、Worker 自定义域名**：
   除非用户明确要求，且直连与 EasyTier 都不可用；不要主动重建已关闭的域名或隧道。

## 各服务入口（nginx 单端口网关）

| 服务 | 首选（直连） | 备用（EasyTier） |
| --- | --- | --- |
| 控制接口 | `https://<sandbox>.app.workbuddy.host/__exec`（另有 `/__jobs`、`/__upload`、`/__download`、`/__pack`、`/__export`、`/__sync`、`/__capabilities`、`/healthz`） | `http://10.26.26.4:3000/__exec` |
| 浏览器工作台 | `https://<sandbox>.app.workbuddy.host/workbench/` | `http://10.26.26.4:3000/workbench/` |
| dsh Web UI | `https://<sandbox>.app.workbuddy.host/dsh/` | `http://10.26.26.4:3000/dsh/` |
| wb2api | `https://<sandbox>.app.workbuddy.host/v1`、`/panel/` | `http://10.26.26.4:3000/v1`、`/panel/` |
| Beszel | `https://<sandbox>.app.workbuddy.host/beszel/`（AUTO_LOGIN 免登录） | `http://10.26.26.4:3000/beszel/` |
| Homepage | `https://<sandbox>.app.workbuddy.host/homepage/` | `http://10.26.26.4:3000/homepage/` |
| FileBrowser | `https://<sandbox>.app.workbuddy.host/filebrowser/`（noauth 免登录，自动以 admin 身份） | `http://10.26.26.4:3000/filebrowser/` |
| OpenList | `https://<sandbox>.app.workbuddy.host/openlist/`（免登录：nginx 注入 admin token，自动以 admin 身份） | `http://10.26.26.4:3000/openlist/` |
| WeRSS | `https://<sandbox>.app.workbuddy.host/rss/`（免登录：nginx 注入长期管理员 JWT） | `http://10.26.26.4:3000/rss/` |
| Glances | `https://<sandbox>.app.workbuddy.host/glances/`（无密码，靠分享网关鉴权） | `http://10.26.26.4:3000/glances/` |
| 云桌面 | `https://<sandbox>.app.workbuddy.host/desktop/`（Selkies+XFCE，免登录，靠分享网关鉴权） | `http://10.26.26.4:3000/desktop/` |

架构：wb-connect 提供 nginx（监听 3000 并按 `services/routes.d/*.conf` 路径路由）、Go `wbexec`（`127.0.0.1:3101` 控制面，含异步任务 `/__jobs` 与 SSE 日志、显式目录导出 `/__export`、项目目录同步 `/__sync`）、Go `edge-helper`（`127.0.0.1:3102` 鉴权钩子）、`wbstack workbench-api`（`127.0.0.1:3103`，工作台只读 JSON）；dsh 上游 3080，wb2api 上游 7863，Beszel 上游 8090（`/beszel/` 子路径，`APP_URL` + `AUTO_LOGIN`），Homepage 上游 3005（Next.js standalone，`basePath=/homepage`，完整路径反代不剥离前缀），FileBrowser 上游 8080（FileBrowser Quantum v2，`http.baseURL=/filebrowser`，完整路径反代，源目录 `/`（source 名 `Root`，`/proc`/`/sys`/`/dev`/`/run`/`/tmp` 配 `viewable: true` 不索引但可浏览），`auth.methods.noauth: true` 免登录自动以 admin 身份），OpenList 上游 5244（OpenList v4.2.6，`site_url=/openlist`，完整路径反代不剥离前缀，nginx 无条件注入 admin token 免登录，数据由本机 OpenList 迁移），Glances 上游 61208（Python venv 从 `Kano-u/glances` 分支 `feature/zh-cn-localization` 源码安装 `glances[web]` 5.0.1_dev1，默认中文界面，nginx 剥离 `/glances` 前缀，WebUI 用相对 URL，`GLANCES_OUTPUTS__WEBUI_ALLOWED_HOSTS` 允许 `SANDBOX_HOST`），云桌面上游 6080（Selkies 2.3.1 venv + XFCE 虚拟桌面，`selkies session --enable-basic-auth=false --session xfce`，nginx 剥离 `/desktop` 前缀并透传 WebSocket，桌面目录 `/workspace/desktop`，免密码靠分享网关鉴权）；RustDesk 云桌面直连（`/rustdesk-ws` -> `rd_ws_bridge.py` 127.0.0.1:21120 -> RustDesk direct server `0.0.0.0:21118`，不依赖公共中转，见下方注意事项）；`/sw.js` 固定返回自销毁 worker；`/workbench/` 是静态工作台。配置由 `wbstack render` 生成版本哈希，`start`/`watch` 发现版本变化会自动热加载 nginx。WeRSS 上游 8001（`/rss/` 剥离前缀，we-mp-rss 前端 base=/rss/，nginx 注入长期管理员 JWT）；NextTodo 暂不部署。本仓库服务均使用手写路由/钩子；`services/services.json`（`SERVICES_FILE`，schema 2）只以 `route.mode=manual` 登记服务目录供工作台展示，不生成 nginx 路由。

## 注意事项

- 直连经 WorkBuddy 分享网关（腾讯云 WAF）：上传文件或执行命令请使用 gzip+base64 双层编码，避免敏感/长载荷字符。
- EasyTier 只在直连确实不可用时启用，不要反向覆盖直连配置。
- 本仓库只放服务配置（`services/`（含 `services.json` 服务目录）、`scripts/boot.sh`、`scripts/bootstrap.sh`、`stack.env.example`）；通用代码在 wb-connect。
- 具体命令用法与 API 说明见 wb-connect 的 `connect/README.md`（客户端 `client/wbexec.py`）；部署细节见 `docs/architecture.md`。Glances 由 `services/glances/start.sh` 拉起（`/workspace/glances/venv/bin/glances -w -B 127.0.0.1 -p 61208 -C /workspace/glances/glances.conf`），应用目录 `/workspace/glances`（`venv/`、`glances.conf`），环境 `/workspace/etc/glances.env`（`GLANCES_APP_DIR`、`GLANCES_PORT`、`GLANCES_BIND`、`GLANCES_CONFIG`）；不设密码（分享网关已鉴权，且网关剥离 Authorization），不经 edge-helper。Beszel 由 `services/beszel/start.sh` 拉起（`beszel serve --http 127.0.0.1:8090` + 本机 `beszel-agent` 通过本地 WebSocket 上报），应用目录 `/workspace/beszel`，环境 `/workspace/etc/beszel.env`（`BESZEL_EMAIL`/`BESZEL_PASSWORD`，`AUTO_LOGIN` 自动登录唯一管理员；`BESZEL_AGENT_KEY`/`BESZEL_AGENT_TOKEN` 为本机 agent 凭据，universal token 自动登记 `cloud-sandbox` 系统）。Homepage 由 `services/homepage/start.sh` 拉起（Node 22 standalone `server.js`，`HOMEPAGE_BASE_PATH=/homepage`，`HOMEPAGE_ALLOWED_HOSTS` 需含 `SANDBOX_HOST`），应用目录 `/workspace/homepage`（源码 `src/`、构建产物 `app/`、配置 `config/`），环境 `/workspace/etc/homepage.env`；源码补丁与构建脚本在 `services/homepage/`，配置模板在 `services/homepage/config/`（`start.sh` 仅补齐缺失文件）。FileBrowser 由 `services/filebrowser/start.sh` 拉起（`/workspace/filebrowser/filebrowser -c config.yaml`，`127.0.0.1:8080`，`config.yaml` 首次从 `services/filebrowser/config.yaml` 复制，值由环境变量展开），应用目录 `/workspace/filebrowser`（数据 `data/filebrowser.sqlite`、缓存 `data/tmp`），环境 `/workspace/etc/filebrowser.env`（`FILEBROWSER_BASE_URL=/filebrowser`、`FILEBROWSER_ROOT=/`、`FILEBROWSER_ADMIN_USER`/`FILEBROWSER_ADMIN_PASSWORD`；`config.yaml` 用 `auth.methods.noauth: true` 免登录，每个请求自动认证为 `adminUsername` 对应管理员，`password` 块保留作回退；`adminPassword` 每次启动重新应用，改密码需改 env 并重启）；不经 edge-helper。OpenList 由 `services/openlist/start.sh` 拉起（`/workspace/openlist/openlist server --data /workspace/openlist/data`，`127.0.0.1:5244`），应用目录 `/workspace/openlist`（二进制、`run.log`、`run.pid`），数据 `/workspace/openlist/data`（`config.json`、`data.db`，由本机 scoop 实例 `C:\Users\Kano\scoop\persist\openlist\data` 迁移），环境 `/workspace/etc/openlist.env`（`OPENLIST_APP_DIR`、`OPENLIST_PORT`、`OPENLIST_BIND`、`OPENLIST_DATA_DIR`、`OPENLIST_BASE_PATH=/openlist`）；`start.sh` 每次启动前把 `config.json` 规整为回环监听 + `site_url=/openlist`（Windows 反斜杠路径转 POSIX）。OpenList 后端只认 `Authorization` 头，而分享网关不透传它——实测网关会用自己的 `Bearer …`（54 字符）**覆盖**客户端 `Authorization`（不是置空），并把 Host 改写成 `127.0.0.1`；前端只靠 `GET /api/me` 判断登录态，所以 `services/routes.d/openlist.conf` **无条件**注入 `OPENLIST_ADMIN_TOKEN`（`openlist admin token` 的输出，只放云端 `wb.env`，不入库）实现免登录，所有入口都自动以 admin 身份登录。不要写成“为空才注入”（经网关该头永不为空）。缺该键会让路由占位符渲染失败，部署顺序必须是先写 token 再上传路由。不经 edge-helper。WeRSS（we-mp-rss）由 `services/we-mp-rss/start.sh` 拉起（`/workspace/we-mp-rss/venv/bin/python main.py -job True -init True`，监听 `127.0.0.1:8001`，源码为 `Kano-u/we-mp-rss` 分支 `deploy/rss-subpath`，web_ui 以 `/rss/` 为 base 构建；依赖 Python 3.13 venv `/workspace/we-mp-rss/venv`），环境 `/workspace/etc/wemp.env`（`SECRET_KEY`、`USERNAME`/`PASSWORD`、`RSS_BASE_URL=https://<SANDBOX_HOST>/rss/`、`HOST=127.0.0.1`、`BROWSER_TYPE=chromium`、`CHROME_EXECUTABLE_PATH=/usr/bin/google-chrome`、`REDIS_SERVER_ENABLED=False`、`REDIS_URL=`、`WEMP_AUTH_REFRESH=True`（start.sh 通过 `env "WE_RSS.AUTH=True"` 传入，开启 `driver/auth.py` 每日 09:23 的授权定时刷新；`driver/success.py` 启动时从 wx.lic 过期时间恢复登录态））；路由 `services/routes.d/weress.conf` 把 `/rss/*` 剥离前缀反代到 8001 并**无条件**`proxy_set_header Authorization "Bearer @@WEMP_ADMIN_JWT@@"`（分享网关会覆盖客户端 Authorization；该 JWT 用 wemp.env 的 `SECRET_KEY` 签发、`sub=admin`、长期有效，只放云端 `/workspace/etc/wb.env`，不入库），前端路由守卫改为直接 `verifyToken()`，API 与 WebSocket 都靠注入 JWT 自动以 admin 身份工作（无需登录页）。`WEMP_ADMIN_JWT` 缺失会让路由占位符渲染失败，部署顺序是先写 `wb.env` 再上传路由。不经 edge-helper。云桌面由 `services/desktop/start.sh` 拉起（`/workspace/desktop/venv/bin/selkies session --port 6080 --enable-basic-auth=false --session xfce`，nginx 剥离 `/desktop` 前缀并透传 WebSocket），应用目录 `/workspace/desktop`（`venv/`、`home/`、`apps/`、`bin/run-browser`、`bin/run-electron`），环境 `/workspace/etc/desktop.env`（`DESKTOP_APP_DIR`、`DESKTOP_PORT`、`DESKTOP_BIND`、`DESKTOP_SESSION`、`DESKTOP_LANG=zh_CN.UTF-8`、`DESKTOP_LANGUAGE=zh_CN:zh`）；首次依赖由 `services/desktop/install.sh` 安装（apt XFCE/中文字体/中文 locale/Fcitx5 拼音/Electron 运行库 + venv `selkies==2.3.1`），会话默认启用 Fcitx5 拼音（`Ctrl+Space` 切换中/英，`start.sh` 导出 GTK/Qt/XIM 输入法环境），免登录、不接 edge-helper；Electron 应用须为 Linux x86_64 并用 `run-electron` 启动（`--no-sandbox --disable-gpu` 等）。
- 操作监控：wbexec 把控制面写操作（`/__exec`、`/__jobs` 创建/取消/完成、`/__upload`、`/__download`、`/__pack`、`/__export`、`/__sync`）的元数据（命令/路径、cwd、退出码、耗时、来源 UA/IP，不含命令输出）记到 `$WB_STATE_DIR/audit.jsonl`（`WB_AUDIT_FILE`、`WB_AUDIT_RETENTION`，默认保留 1000 条）；工作台 `/workbench/` 的「操作监控」面板经 `workbench-api` 的 `GET /workbench/api/activity` 读取（转发本机 wbexec `GET /__activity`，带 `X-Exec-Token`）。`/__activity` 不配置公网 nginx 路由。
- RustDesk 云桌面（可选）：`services/rustdesk/start.sh` 从桌面 `xfce4-session` 进程环境读取 `DISPLAY`/`XAUTHORITY`，以 `HOME=/workspace/rustdesk/home` 启动 `/usr/bin/rustdesk --server`（启动前在 `RustDesk2.toml` 预写 `direct-server = 'Y'`、`custom-rendezvous-server = '127.0.0.1'`，禁止注册公共服务器，监听 `0.0.0.0:22118`，避开 hbbs 的 21118），占位 `RUSTDESK_PASSWORD` 取自 `/workspace/etc/rustdesk.env` 并用 `rustdesk --password` 写入；同时启动 `services/rustdesk/rd_ws_bridge.py server`（`127.0.0.1:21120` -> `127.0.0.1:22118`），nginx `/rustdesk-ws` 透传 WebSocket（`services/routes.d/rustdesk.conf`）。本机运行 `scripts/rustdesk-bridge.sh`（或 `.cmd`，读取 `.state/rustdesk/local.env` 的 `RUSTDESK_SHARE_URL`）监听 `127.0.0.1:21118`，RustDesk 客户端以直连地址 `127.0.0.1:21118` + 该密码连接；不经 `rs-ny:21117` 公共中转（国内直连该端口被拒/超时，且沙箱 NAT 为 `SYMMETRIC`）。桌面未起时脚本直接退出，由 `boot.sh watch` 30s 后重试。
- RustDesk 自建中转（PC ↔ 安卓，无需 EasyTier）：`services/rustdesk-server/start.sh` 拉起 `/workspace/rustdesk-server/{hbbs,hbbr}`（工作目录 `/workspace/rustdesk-server/data`，密钥 `id_ed25519`/`id_ed25519.pub`，`db_v2.sqlite3`）；`hbbs -r 10.26.26.4:21117` 监听 21115/21116(TCP+UDP)/21118，`hbbr -p 21117` 监听 21117/21119；环境 `/workspace/etc/rustdesk-server.env`（`RUSTDESK_SERVER_APP_DIR`、`RUSTDESK_SERVER_RELAY_HOST`、`RUSTDESK_SERVER_HBBS_PORT`、`RUSTDESK_SERVER_HBBR_PORT`）。**经分享网关走 WebSocket**：`services/routes.d/rustdesk-server.conf` 把 `/rustdesk-id` 反代到 hbbs WebSocket 21118、`/rustdesk-relay` 反代到 hbbr WebSocket 21119（`RUSTDESK_SERVER_WS_HOST`、`RUSTDESK_SERVER_HBBS_WS_PORT`、`RUSTDESK_SERVER_HBBR_WS_PORT`）；网关任一路径带 `?sharecode=...` 即可完成 WS 升级（无需 Cookie）。客户端启用 Use WebSocket（`allow-websocket = 'Y'`），custom-rendezvous-server 填 `wss://<SANDBOX_HOST>/rustdesk-id?sharecode=...`，relay-server 填 `wss://<SANDBOX_HOST>/rustdesk-relay?sharecode=...`，Key 填 `/workspace/rustdesk-server/data/id_ed25519.pub`；WS 客户端由 RustDesk 自身强制走中继。OSS 版 hbbs 1.1.16 原生不支持 WS 客户端注册（`RegisterPk` 回 `NOT_SUPPORT`），当前 `/workspace/rustdesk-server/hbbs` 是用 `services/rustdesk-server/ws-registration.patch` 打补丁后从源码编译的（原版备份 `hbbs.orig`，构建说明见 `services/rustdesk-server/README.md`）；重装/升级 hbbs 时必须重新打补丁。该服务同时仍绑定 `0.0.0.0:21115-21119`（EasyTier 内网可直连，但客户端默认走网关 WS）；hbbs 占用 TCP 21118，所以云桌面直连端口为 22118。
- 改 `routes.d/*.conf` 或 `hooks.json` 后运行 `wbstack reload`（或等 `boot.sh watch` 30s 自动热加载）；改端口、`WB_EXEC_TOKEN`、`SANDBOX_HOST`（决定 edge-helper cookie 名）等传给 wbexec/edge-helper 的环境变量后用 `wbstack restart`。新增配置项见本仓库 `stack.env.example` 与 wb-connect 的 `stack.env.example`（异步任务、上传上限、快照导出/项目同步超时 `WB_SNAPSHOT_TIMEOUT`/`WB_SYNC_TIMEOUT`/`WB_SYNC_RCLONE_CONFIG`、工作台 `WB_WORKBENCH_*`、日志轮转、诊断）。注意：`workbench-api` 在进程启动时缓存 `wb.env`，新增路由占位符键（如 `BESZEL_*`、`HOMEPAGE_*`）后仅 `reload` 不更新它，工作台会误报 `unknown placeholder`；需 kill `workbench.pid` 后 `wbstack start`（或完整 `restart`）重启 `workbench-api`。
- 旧的 Python `combined_server.py` / `server.py` 已弃用；构建 wb-connect Go 二进制用 `bash /workspace/wb-connect/scripts/build-go.sh`。

## 部署与协作流程

- 通用基础设施 **wb-connect** 是单独的应用（本机 `D:/2/wb-connect`），由用户在 WorkBuddy 中部署该仓库并提供一个分享链接；本仓库（wbexec）只放服务配置（routes/hooks/boot/bootstrap/stack.env）。
- WorkBuddy 部署 wb-connect 的启动命令是 `bash scripts/boot.sh`（前台看护；首次自动 bootstrap，默认 `SANDBOX_HOST=localhost`）。
- 用户发来 wb-connect 的分享链接后：先用该链接验证 `/healthz` 与 `/__exec`；把链接域名写入 `/workspace/etc/wb.env` 的 `SANDBOX_HOST`（以及本仓库 `scripts/bootstrap.sh` 生成配置时的默认值）；再部署/启动本仓库的 dsh、wb2api 路由与上游，验证 `/dsh/`、`/v1`、`/panel/`。
- wbexec 与 wb-connect 是两个独立项目，各自提交；不要在本仓库重复放通用代理/控制面 Go 代码。

## 沙箱访问与调用

完整分享链接必须带 `?sharecode=...`（缺少会 403）。**远程命令一律通过本地 Python 客户端发送，不要手写 curl 明文命令**：腾讯云 WAF 会按内容拦截明文命令载荷（403 HTML），`client/wbexec.py` 会自动把命令 gzip+base64 包装后再 POST（同时处理 Cookie 换取、上传、下载、导出、同步）：

```bash
LINK="https://<sandbox>.app.workbuddy.host/?sharecode=XXXX"
python D:/2/wb-connect/client/wbexec.py --url "$LINK" -- "pwd && ls -la /workspace"
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload local.tgz --remote /tmp/local.tgz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --download /tmp/x.tgz --output local.tgz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --export /workspace/project --output project.tar.gz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --sync /workspace/project --sync-to /mnt/nas/project
```

控制接口 `/__exec`、`/__jobs`、`/__upload`、`/__download`、`/__pack`、`/__export`、`/__sync`、`/__capabilities`、`/healthz` 由 wb-connect 提供；长任务用 `/__jobs`（日志支持 `?follow=1` SSE），目录快照导出用 `/__export`（内嵌清单与 SHA-256 sidecar），项目目录同步用 `/__sync`（调用系统 `rsync`/`rclone`），也可在 `/workbench/` 页面操作任务、上传下载与诊断。字段与 API 说明见 `D:/2/wb-connect/connect/README.md`。
