# 架构：wbexec 配置仓库（服务部署层）

`wbexec` 现在是**配置仓库**：只描述「同一 WorkBuddy 沙箱里部署哪些服务」。
通用反向代理、控制面、鉴权钩子引擎在独立仓库 `wb-connect`（默认 `/workspace/wb-connect`）。

```text
wb-connect（通用基础设施）                 wbexec（本仓库，服务配置）
  nginx 数据面 + wbexec 控制面               services/routes.d/dsh.conf
  edge-helper 钩子引擎          ◄──────────  services/routes.d/wb2api.conf
  wbstack 渲染/启动/看护                      services/hooks.json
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
  ├─ /、/__exec、/__upload、/__download、/healthz → wb-connect wbexec :3101
  ├─ /sw.js                                         → 自销毁 Service Worker
  ├─ /dsh/*        → 127.0.0.1:3080  dsh（services/routes.d/dsh.conf，自动登录 + WS/SSE）
  ├─ /panel/* /v1/*→ 127.0.0.1:7863  wb2api（services/routes.d/wb2api.conf）
  ├─ /_internal/dsh-auth   → edge-helper :3102（cookie-login 钩子，读 /workspace/dsh/web.token）
  ├─ /_internal/wb2api-key → edge-helper :3102（json-header 钩子，读 /workspace/wb2api/config.json）
  └─ 其余 → 404

上游服务（本仓库 scripts/boot.sh 按需拉起）：
  wb2api  /workspace/wb2api/wb2api      → 127.0.0.1:7863
  dsh     /workspace/dsh/start-web.sh   → 127.0.0.1:3080
```

## 2. 目录

| 路径 | 作用 |
| --- | --- |
| `services/routes.d/dsh.conf` | `/dsh` → `/dsh/`、自动登录 `auth_request`、流式/WS 转发到 dsh；使用 `@@DSH_HOST@@`、`@@DSH_PORT@@`、`@@SANDBOX_HOST@@`、`@@PUBLIC_SCHEME@@` 占位符 |
| `services/routes.d/wb2api.conf` | `/panel` 重定向、`/panel/`、`/v1`、`/v1/` 转发到 wb2api；注入本地 `api_key` 覆盖客户端 `Authorization` |
| `services/hooks.json` | 声明 `/_internal/dsh-auth`（cookie-login）与 `/_internal/wb2api-key`（json-header） |
| `scripts/boot.sh` | 拉起 wb2api/dsh 上游，再调用 `$WB_CONNECT_DIR/bin/wbstack start`；`watch` 模式用于发布 3000 端口保活 |
| `scripts/bootstrap.sh` | 安装 nginx（可跳过）、写 `/workspace/etc/wb.env`、构建 wb-connect Go 二进制、调用 boot.sh |
| `stack.env.example` | 完整配置模板（通用 + dsh/wb2api） |

## 3. 配置

`/workspace/etc/wb.env` 同时包含通用配置与本仓库的服务配置，关键项：

```ini
WB_CONNECT_DIR=/workspace/wb-connect
ROUTES_DIR=/workspace/workbuddy-exec/services/routes.d
EDGE_HOOKS_FILE=/workspace/workbuddy-exec/services/hooks.json

SANDBOX_HOST=<sandbox>.app.workbuddy.host
PUBLIC_SCHEME=https
WB_BIND=0.0.0.0
WB_PORT=3000
WB_CONTROL_BIND=127.0.0.1
WB_CONTROL_PORT=3101
EDGE_BIND=127.0.0.1
EDGE_PORT=3102
WB_STATE_DIR=/workspace/wb-connect/.state

DSH_HOST=127.0.0.1
DSH_PORT=3080
DSH_TOKEN_FILE=/workspace/dsh/web.token
WB2API_HOST=127.0.0.1
WB2API_PORT=7863
WB2API_CONFIG=/workspace/wb2api/config.json
```

`wb-connect/bin/wbstack` 会用配置里所有 `KEY` 渲染 `ROUTES_DIR/*.conf` 中的 `@@KEY@@` 占位符，再启动 nginx。

## 4. 鉴权与 Host

- 分享网关会把外部 `Host` 改写成 `127.0.0.1`。dsh/wb2api 路由把上游 `Host`/`X-Forwarded-Host` 设为
  `@@SANDBOX_HOST@@`，避免 dsh 的 `Origin != Host` 403，并让 cookie 名按公开域名哈希。
- dsh 自动登录：nginx `auth_request /_internal/dsh-auth` → edge-helper 检查
  `dsh-auth-<base64url(sha256(SANDBOX_HOST))>` cookie；没有则读取 `DSH_TOKEN_FILE` 返回 401 +
  `X-Login-Location: /dsh/?token=<TOKEN>`，nginx 302 到该地址；dsh 完成登录后浏览器带 cookie。token 轮换自动生效。
- wb2api：nginx `auth_request /_internal/wb2api-key` → edge-helper 读取 `WB2API_CONFIG` 的 `api_key`
  （`WB2API_API_KEY` 可覆盖），返回 `X-WB-Api-Key`；nginx 用 `Authorization: Bearer $wb2api_key` 覆盖客户端头。
- `/sw.js` 固定返回自销毁 worker，防止根作用域 Service Worker 劫持 `/dsh/`、`/panel/`。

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
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env check
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env stop
```

验证配置渲染：

```bash
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
nginx -t -c "$WB_STATE_DIR/nginx.conf"
```

控制面 `/__exec`、`/__upload`、`/__download` 的 API 与客户端见 wb-connect 仓库：
`client/wbexec.py`、`connect/README.md`、`docs/architecture.md`。
