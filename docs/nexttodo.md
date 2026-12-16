# NextTodo 部署与接入

完整步骤与排障表见 `.agents/skills/nexttodo-deploy/SKILL.md`；本文件是现网摘要。

## 目标与入口

在沙箱 3000 端口合并代理中部署 `https://github.com/Kano-u/NextTodo`，数据在 `/workspace/nexttodo/data`，服务端 `/workspace/nexttodo/nexttodo-server`，前端 `/workspace/nexttodo/web`。

| 用途 | 地址 | 鉴权 |
| --- | --- | --- |
| 网页端 | `https://<YOUR_DOMAIN>/` | 浏览器登录（`nt_session` Cookie，Worker 转成 `X-NextTodo-Authorization`） |
| MCP（经 Worker，推荐） | `https://<YOUR_DOMAIN>/mcp` | `Authorization: Bearer <NEXT_TODO_API_TOKEN>` |
| MCP（直连 WorkBuddy，更快） | `https://<YOUR_SANDBOX_HOST>/mcp` | `X-Share-Code: <YOUR_SHARE_CODE>` + `X-NextTodo-Authorization: Bearer <NEXT_TODO_API_TOKEN>` |

## 请求链路

```text
dsh / MCP 客户端
   ├─ 直连：https://<YOUR_SANDBOX_HOST>/mcp
   │         headers: X-Share-Code + X-NextTodo-Authorization
   └─ 经 Worker：https://<YOUR_DOMAIN>/mcp
               headers: Authorization: Bearer <token>
                         ↓
Worker
  - /v1 校验 CLIENT_KEY；/mcp 不校验（交给 NextTodo token）
  - 注入 X-Share-Code、X-NextTodo-Host: url.host
  - 把 X-NextTodo-Authorization / Authorization / nt_session Cookie
    转成 X-NextTodo-Authorization（WorkBuddy 网关会剥离普通 Authorization/Cookie）
  - WebSocket 双向转发 /api/v1/sync
                         ↓
combined_server.py（沙箱 3000）
  - /v1*、/panel* → 127.0.0.1:7863（wb2api）
  - 其余          → 127.0.0.1:8080（NextTodo）；8080 未监听时自动拉起 nexttodo-server serve
  - X-NextTodo-Authorization → Authorization，X-NextTodo-Cookie → Cookie
  - X-NextTodo-Host / X-Forwarded-Host / Host 作为 NextTodo 的 Host 与 X-Forwarded-Host
  - 跳过 X-NextTodo-Host，避免泄漏内部头
```

NextTodo 的 WebSocket `/api/v1/sync` 校验 `same_origin`：浏览器 Origin 必须与 NextTodo 收到的 Host 一致，否则登录后立刻退出。Worker 的 `X-NextTodo-Host` + combined_server 的 Host 还原就是为此；直连分享链接域名时 WorkBuddy 网关会剥离 Cookie，所以网页端必须走 Worker 自定义域名。

## 从 Fork 源码构建

用户 Fork `Kano-u/NextTodo` 可能没有 Release，预编译包可能落后，优先源码构建：

```bash
git clone https://github.com/Kano-u/NextTodo D:/2/nexttodo-inspect
cd D:/2/nexttodo-inspect && git archive --format=tar.gz -o /tmp/nexttodo-src.tgz HEAD
# 上传 tar.gz 到沙箱 /workspace/nexttodo-src.tgz 并解压到 /workspace/nexttodo-src

# 前端
pnpm install --frozen-lockfile
npx vite build --outDir dist        # tsc 可能因缺失 wasm 失败，可跳过；若 vite 依赖 git 先 git init && git add -A && git commit
# 产物复制到 /workspace/nexttodo/web

# 服务端
cargo build --release -p nexttodo-server   # 沙箱无 Rust 时先装工具链或退回上游预编译包
# 产物复制到 /workspace/nexttodo/nexttodo-server
```

## 启动与初始化

```bash
cd /workspace/nexttodo && mkdir -p data web
NEXTTODO_DATA=/workspace/nexttodo/data \
NEXTTODO_WEB=/workspace/nexttodo/web \
NEXTTODO_LISTEN=127.0.0.1:8080 \
nohup ./nexttodo-server serve >>/workspace/nexttodo/run.log 2>&1 &
```

- 首次启动日志打印 **setup code**，用于 `/api/v1/auth/setup` 创建管理员（或 `nexttodo-server create-admin <username>`）
- 登录：`POST https://<YOUR_DOMAIN>/api/v1/auth/login`，响应返回 `secret` 并设置 `nt_session` Cookie
- MCP 需要 `kind: "api"` 的 token：登录后用 `POST /api/v1/tokens {"name":"cloud-mcp","scope":"write"}` 创建，secret 只显示一次；MCP 401 `登录已失效，请重新登录` 时先 `GET /api/v1/tokens` 检查并重建
- 实际管理员/API token 见 `.state/nexttodo-local.md`

## 安卓本机模式 → 云端服务器模式

推荐服务器模式（网盘同步模式只同步多台本机设备；Android 本机模式没有 MCP/agent 接入，云端 dsh 无法操作）：

1. 安卓 NextTodo 本机模式：账号/设置 → 备份，生成 `NextTodo-备份-<日期>.tar`
2. 离开本机模式，连接服务器 `https://<YOUR_DOMAIN>` + 管理员账号密码
3. 网页登录 → 设置 → 账号 → 导入备份；导入追加到账号根目录，不覆盖已有数据，可撤销
4. 给 dsh 配置 MCP（模式 A 直连或模式 B 经 Worker）
5. 本机模式与服务器模式数据互不相通；反向迁移用服务器导出备份 → 本机恢复

## 验证

```bash
U="https://<YOUR_DOMAIN>"; T="<NEXT_TODO_API_TOKEN>"
H="https://<YOUR_SANDBOX_HOST>"; S="<YOUR_SHARE_CODE>"

curl -sS -o /dev/null -w 'web %{http_code}\n' "$U/"
curl -sS -H "Authorization: Bearer $T" "$U/api/v1/me" | head -c 200

# MCP 经 Worker
curl -sS -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' -X POST "$U/mcp" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"1"}}}'

# MCP 直连 WorkBuddy（双自定义头）
curl -sS -H "X-Share-Code: $S" -H "X-NextTodo-Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -X POST "$H/mcp" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"1"}}}'
```

## 关键坑

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 网页登录后瞬间退出 | WS `/api/v1/sync` 的 `same_origin` 校验失败 | Worker 设 `X-NextTodo-Host: url.host`，combined_server 作为 Host/X-Forwarded-Host |
| WS 返回 `unauthenticated` | Cookie/Authorization 被 WorkBuddy 剥离或 Host/Origin 不匹配 | Worker 转换 `X-NextTodo-Authorization`，combined_server 还原 Authorization，Host 用外部域名 |
| 直连 WorkBuddy 网页端登录后 401 | 网关剥离浏览器 Cookie | 网页端用 Worker 自定义域名；直连只用于 MCP/API 自定义头模式 |
| MCP 返回 401 登录已失效 | 用了旧/已删除 token，或用了 session secret | `GET /api/v1/tokens` 检查，`POST /api/v1/tokens` 新建 write API token |
| 沙箱 3000 返回 502 / `__exec` 失联 | 用 `pkill -f` 误杀当前 shell | 用 `scripts/restart-3000.sh` 精确按端口 kill |
| 沙箱重启后 NextTodo 不在了 | 8080 没进程 | `combined_server._ensure_nexttodo()` 自动拉起；也可手动 `serve` |
