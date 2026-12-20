---
name: nexttodo-deploy
description: 在 WorkBuddy 云端沙箱中部署和接入 NextTodo（待办/任务应用）：从 Fork 源码构建服务端与网页端、配置 combined_server 代理自动启动、通过 Cloudflare Worker 暴露网页与 MCP、处理 WebSocket 登录与 Cookie/Authorization 被网关剥离问题，以及给 dsh 配置直连请求头模式的 MCP。当用户要求部署、恢复、迁移、更新 NextTodo，解决登录后立即退出、MCP 401、网页/手机访问、安卓本机模式数据搬迁到服务器时使用。
---

> **架构说明（2026-12-17）**：本 skill 的部分步骤是 Python `combined_server.py` 时代的**旧架构参考**。当前部署使用 wb-connect 的 nginx 单端口网关 + 本仓库 `services/` 配置；新部署/排障优先看 `docs/architecture.md`、`docs/dsh.md` 与 `.agents/skills/dsh-deploy/SKILL.md`。

# 部署 NextTodo 到 WorkBuddy 沙箱（并接入 dsh MCP）

目标：在 WorkBuddy 云端沙箱的 3000 端口合并代理里部署并长期运行
`https://github.com/Kano-u/NextTodo`，同时提供：

- 网页端：`https://<YOUR_DOMAIN>/`（经 Cloudflare Worker 转发）
- MCP：`https://<YOUR_DOMAIN>/mcp`（Authorization Bearer API token）
- 可选的 dsh 直连模式：`https://<sandbox>.app.workbuddy.host/mcp` + 两个自定义请求头
- 数据目录：`/workspace/nexttodo/data`
- 服务端二进制：`/workspace/nexttodo/nexttodo-server`
- 前端产物：`/workspace/nexttodo/web`

关联 skill：
- `.agents/skills/workbuddy2api-deploy/SKILL.md`（`combined_server.py`、WorkBuddy 沙箱控制接口、`wbrun`、`restart-3000.sh`）
- `.agents/skills/cloudflare-worker-gateway/SKILL.md`（Cloudflare Worker 部署与自定义域名）

实际部署值保存在 `.state/nexttodo/nexttodo-local.md`（已 gitignore，不能提交）。

## 架构

```text
dsh / MCP 客户端
   ├─ 直连：https://<sandbox>.app.workbuddy.host/mcp
   │         headers: X-Share-Code + X-NextTodo-Authorization
   └─ 经 Worker：https://<YOUR_DOMAIN>/mcp
               headers: Authorization: Bearer <NextTodo API token>
                         ↓
Cloudflare Worker（仅自定义域名链路）
  - 校验 /v1 的 CLIENT_KEY（wb2api 用）
  - 注入 X-Share-Code
  - 注入 X-NextTodo-Host: 外部域名
  - 非 wb2api 路径：把 X-NextTodo-Authorization / Authorization / nt_session Cookie
    转成 X-NextTodo-Authorization（WorkBuddy 网关会剥离普通 Authorization/Cookie）
  - WebSocket 双向转发（/api/v1/sync）
                         ↓
WorkBuddy 沙箱 3000 端口 combined_server.py
  - /panel*、/v1*  → 127.0.0.1:7863（wb2api）
  - 其余路径       → 127.0.0.1:8080（NextTodo）
  - 把 X-NextTodo-Authorization 还原成 Authorization
  - 把 X-NextTodo-Host 作为 Host / X-Forwarded-Host 传给 NextTodo
  - 若 8080 未监听，自动启动 /workspace/nexttodo/nexttodo-server serve
```

## 从 Fork 源码构建安装包

用户仓库 `Kano-u/NextTodo` 可能没有 GitHub Release 安装包；上游 `JunieXD/NextTodo`
的预编译包（如 `nexttodo-server-linux-x64.tar.gz`）可能落后于 Fork。优先从用户 Fork 源码构建。

本地：

```bash
git clone https://github.com/Kano-u/NextTodo D:/2/nexttodo-inspect
cd D:/2/nexttodo-inspect
git archive --format=tar.gz -o /tmp/nexttodo-src.tgz HEAD
```

上传源码到沙箱（使用旧 skill 的 `__upload` / `wbrun`）：

```bash
BASE="https://<sandbox>.app.workbuddy.host"
curl -sS -c /tmp/wb.cookies "$BASE/?sharecode=<YOUR_SHARE_CODE>" >/dev/null
curl -sS -b /tmp/wb.cookies -H 'Content-Type: application/octet-stream' \
  --data-binary @/tmp/nexttodo-src.tgz \
  "$BASE/__upload?path=/workspace/nexttodo-src.tgz"
wbrun 'mkdir -p /workspace/nexttodo-src && tar -C /workspace/nexttodo-src -xzf /workspace/nexttodo-src.tgz'
```

构建：

```bash
# 前端：在 /workspace/nexttodo-src 下
pnpm install --frozen-lockfile
# 注意：该仓库前端 tsc 可能因为生成的 wasm 模块缺失而失败，
# 跳过 tsc 直接用 vite build 通常足够；vite 配置可能依赖 git，
# 若报 git 相关错误先 git init && git add -A && git commit -m build。
npx vite build --outDir dist
# 将 apps/web/dist 复制到 /workspace/nexttodo/web

# 服务端：
cargo build --release -p nexttodo-server
# 将 target/release/nexttodo-server 复制到 /workspace/nexttodo/nexttodo-server
```

沙箱里如没有 Rust 工具链（WorkBuddy 常见环境），先检查 `which cargo rustc node pnpm`；
必要时安装工具链或改用上游预编译包（注意版本落后于 Fork）。

## 首次初始化服务器

```bash
cd /workspace/nexttodo
mkdir -p data web
NEXTTODO_DATA=/workspace/nexttodo/data \
NEXTTODO_WEB=/workspace/nexttodo/web \
NEXTTODO_LISTEN=127.0.0.1:8080 \
nohup ./nexttodo-server serve >>/workspace/nexttodo/run.log 2>&1 &
sleep 3
tail -50 /workspace/nexttodo/run.log
```

- 首次启动日志会打印 **setup code**，用它访问 `/api/v1/auth/setup` 创建管理员。
- 也可在服务器二进制支持时用 CLI 创建管理员（`nexttodo-server create-admin <username>`）。
- 记录管理员用户名/密码；后续登录接口：

```bash
curl -sS -c /tmp/nt.cookies -X POST "https://<YOUR_DOMAIN>/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"username":"<name>","password":"<password>","device":"cli"}'
```

登录响应返回 `secret`，同时设置 `nt_session` Cookie。

## 接入 combined_server.py（3000 端口）

`combined_server.py` 位于
`.agents/skills/workbuddy2api-deploy/assets/combined_server.py`，同时复制到沙箱
`/workspace/workbuddy-exec/server.py`。核心行为：

- `_is_wb2api(path)` 为真走 7863；否则走 `NEXT_HOST:NEXT_PORT`（默认 `127.0.0.1:8080`）。
- `_ensure_nexttodo()`：端口 8080 未监听时自动启动：
  `NEXTTODO_DATA=/workspace/nexttodo/data`、`NEXTTODO_WEB=/workspace/nexttodo/web`、
  `NEXTTODO_LISTEN=127.0.0.1:8080`、`/workspace/nexttodo/nexttodo-server serve`。
- HTTP 与 WebSocket 转发前：
  - `original_host = X-NextTodo-Host || X-Forwarded-Host || Host`
  - 对 NextTodo 设置 `Host: original_host` 与 `X-Forwarded-Host: original_host`
  - `X-NextTodo-Authorization` → `Authorization`
  - `X-NextTodo-Cookie` → `Cookie`
  - 跳过 `X-NextTodo-Host`，避免泄漏内部头
- 修改后必须上传到沙箱并重启：

```bash
gzip -c combined_server.py | base64 -w0 > /tmp/cs.b64
curl -sS -b /tmp/wb.cookies -H 'Content-Type: application/octet-stream' \
  --data-binary @/tmp/cs.b64 \
  "$BASE/__upload?path=/workspace/workbuddy-exec/combined_server.py.gz.b64"
wbrun '
cd /workspace/workbuddy-exec
base64 -d combined_server.py.gz.b64 | gzip -d > combined_server.py
python3 -m py_compile combined_server.py
cp combined_server.py server.py
setsid bash restart-3000.sh </dev/null >/tmp/restart.log 2>&1 &
echo scheduled
'
```

禁止 `pkill -f 'python3 server.py'`（当前命令自身包含该字符串会自杀，导致 502 并丢失
`__exec` 通道）；使用 `scripts/restart-3000.sh` 精确按 3000 端口 PID 重启。

## Cloudflare Worker 配置要点

Worker 源码：`.agents/skills/cloudflare-worker-gateway/src/index.js`。

必须保留的点：

1. `/v1/*` 仍校验 wb2api 的 `CLIENT_KEY`；`/mcp` 不校验该 key，交给 NextTodo token。
2. 请求头设置：
   - `headers.set("X-Share-Code", env.SHARE_CODE)`
   - `headers.delete("host")`
   - `headers.set("X-NextTodo-Host", url.host)`
3. 非 wb2api 路径：
   - 取 `X-NextTodo-Authorization`、`Authorization` 或 `nt_session` Cookie
   - 规范成 `X-NextTodo-Authorization: Bearer ...`
   - 删除普通 `authorization`（WorkBuddy 网关会剥离）
4. WebSocket（`Upgrade: websocket`）：
   - 删除 `sec-websocket-*` / `connection` 后重设 `Upgrade: websocket`
   - `fetch` 上游后取 `upstreamResp.webSocket`
   - `new WebSocketPair()`，双向转发 `message` 与 `close`
5. 部署前临时使用真实配置：

```bash
cp .state/cloudflare/wrangler.local.toml .agents/skills/cloudflare-worker-gateway/wrangler.toml
cd .agents/skills/cloudflare-worker-gateway
HTTPS_PROXY=http://127.0.0.1:10808 HTTP_PROXY=http://127.0.0.1:10808 \
  npx --yes wrangler@latest deploy
cd D:/2/wbexec && git checkout -- .agents/skills/cloudflare-worker-gateway/wrangler.toml
rm -rf .agents/skills/cloudflare-worker-gateway/.wrangler
```

## MCP 接入

### 模式 A：dsh 直连 WorkBuddy 地址（更快，用户当前选择）

URL：

```text
https://<sandbox>.app.workbuddy.host/mcp
```

Headers：

```text
X-Share-Code: <YOUR_SHARE_CODE>
X-NextTodo-Authorization: Bearer <NEXT_TODO_API_TOKEN>
```

原因：

- WorkBuddy 分享网关要求分享凭据，缺少返回 403；`X-Share-Code` 可用。
- WorkBuddy 网关会剥离普通 `Authorization` 与 `Cookie`；自定义头
  `X-NextTodo-Authorization` 可以穿透，并由 combined_server 还原为 `Authorization`。
- 实测 `POST /mcp` `initialize` 返回 200。

注意：直连方式依赖 WorkBuddy 沙箱主机名与 sharecode；沙箱重建/分享链接失效后需更新。
回退方式是自定义域名 + 普通 `Authorization`。

### 模式 B：自定义域名（推荐给网页端；MCP 也可用）

URL：`https://<YOUR_DOMAIN>/mcp`

Headers：

```text
Authorization: Bearer <NEXT_TODO_API_TOKEN>
```

Worker 会自动把该 token 转成 `X-NextTodo-Authorization`。

### 创建 / 检查 NextTodo API Token

MCP 需要 `kind: "api"` 的 token，不是登录 session。通过已登录 session 调用：

```bash
# 登录
curl -sS -c /tmp/nt.cookies -X POST "https://<YOUR_DOMAIN>/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"username":"<name>","password":"<password>","device":"cli"}'

# 列出 token（确认旧 token 是否仍存在；只显示元信息）
curl -sS -b /tmp/nt.cookies "https://<YOUR_DOMAIN>/api/v1/tokens"

# 新建 write 权限 API token，返回 secret 只显示一次
curl -sS -b /tmp/nt.cookies -H 'Content-Type: application/json' \
  -X POST "https://<YOUR_DOMAIN>/api/v1/tokens" \
  -d '{"name":"cloud-mcp","scope":"write"}'
```

排障：MCP 返回 `401 {"code":"unauthenticated","message":"登录已失效，请重新登录"}` 时，
先检查 token 列表中是否还有对应 `api` token；旧 token 可能已被删除/失效，重新创建一个即可。

## 安卓本机模式 → 云端服务器模式迁移

推荐**服务器模式**，不要用网盘同步模式（网盘同步只同步多台本机模式设备，Android 本机
模式没有 MCP/agent 接入，云端 dsh 无法操作）。

1. 安卓 NextTodo 本机模式：账号/设置 → 备份，生成 `NextTodo-备份-<日期>.tar`。
2. 离开本机模式，连接服务器：`https://<YOUR_DOMAIN>` + 管理员账号密码。
3. 网页登录 → 设置 → 账号 → 导入备份，选择 `.tar`；导入会追加到账号根目录，不覆盖已有数据，可撤销。
4. 给 dsh 配置 MCP（模式 A 或 B）。
5. 备注：服务器模式/本机模式数据互不相通；反向迁移用服务器导出备份 → 本机恢复。

## 验证清单

```bash
U="https://<YOUR_DOMAIN>"
T="<NEXT_TODO_API_TOKEN>"
H="https://<sandbox>.app.workbuddy.host"
S="<YOUR_SHARE_CODE>"

# 1) 网页与 API
curl -sS -o /dev/null -w 'web %{http_code}\n' "$U/"
curl -sS -H "Authorization: Bearer $T" "$U/api/v1/me" | head -c 200; echo

# 2) MCP 经自定义域名
curl -sS -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' -X POST "$U/mcp" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"1"}}}' | head -c 300; echo

# 3) MCP 直连 WorkBuddy 地址（双自定义头）
curl -sS -H "X-Share-Code: $S" -H "X-NextTodo-Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -X POST "$H/mcp" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"1"}}}' | head -c 300; echo

# 4) 登录后 WebSocket 鉴权（应返回 changes，而不是 error/unauthenticated）
# 用浏览器打开网页登录，确认不会立即退回登录页；或参考调试脚本用 cookie+Origin 发 hello。
```

## 坑与规避

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 网页登录后瞬间退出 | WS `/api/v1/sync` 的 `same_origin` 校验失败：沙箱收到的是内部 Host，和浏览器 Origin 不一致 | Worker 设置 `X-NextTodo-Host: url.host`；combined_server 将其作为 Host/X-Forwarded-Host |
| WS 返回 `{"type":"error","code":"unauthenticated"}` | WorkBuddy 剥离 Cookie/Authorization，或 Host/Origin 不匹配 | 确认 Worker 转换 `X-NextTodo-Authorization`，combined_server 还原 Authorization，且 Host 与外部域名一致 |
| 直连 WorkBuddy 网页端登录后 401 | WorkBuddy 网关剥离浏览器 Cookie | 网页端用自定义域名 Worker；直连只用于 MCP/API 自定义头模式 |
| MCP 返回 401 登录已失效 | 用了旧 token/已删除 token，或用了 session secret 而非 API token | 用 session 登录后 `GET /api/v1/tokens` 检查，`POST /api/v1/tokens` 新建 write API token |
| 分享地址访问返回 403 链接不完整 | 缺 `?sharecode=` 或 `X-Share-Code` | 浏览器带 `?sharecode=<code>`；API/MCP 带 `X-Share-Code` |
| 沙箱 3000 返回 502 / `__exec` 失联 | 使用 `pkill -f` 误杀当前 shell | 用 `restart-3000.sh` 精确 kill 3000 端口进程 |
| 面板根路径资源 404 | 相对路径打到根路径 | `/` 和 `/panel` 302 到 `/panel/` |
| 沙箱重启后 NextTodo 不在了 | 8080 没进程 | combined_server 的 `_ensure_nexttodo()` 会自动拉起；也可手动 `serve` |
| 网页端 https 慢 | 自定义域名经过 Cloudflare 免费链路 | dsh MCP 用直连 + 自定义头；网页端可保留自定义域名或另备 VPS/线路 |

## 本地文件

- Skill：`.agents/skills/nexttodo-deploy/SKILL.md`
- 代理与自动启动：`.agents/skills/workbuddy2api-deploy/assets/combined_server.py`
- Worker：`.agents/skills/cloudflare-worker-gateway/src/index.js`
- 实际部署值（不提交）：`.state/nexttodo/nexttodo-local.md`
