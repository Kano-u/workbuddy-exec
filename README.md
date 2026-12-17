# workbuddy-exec（wbexec）— 服务配置仓库

本仓库是 **WorkBuddy 沙箱的服务部署层**：描述同一沙箱里要部署哪些应用（dsh、wb2api、WeRSS 等）以及它们的 nginx 路由与鉴权钩子。
通用反向代理、控制面与钩子引擎在独立仓库 **`wb-connect`**（默认 `/workspace/wb-connect`）。

```text
公网 https://<SANDBOX_HOST>/...?sharecode=...
  ▼ WorkBuddy 分享网关（鉴权、WAF、Host 改写）
  ▼ wb-connect: nginx :3000（数据面）+ wbexec 控制面 :3101 + edge-helper :3102
  ├─ /dsh/*        → dsh :3080        （services/routes.d/dsh.conf）
  ├─ /              → we-mp-rss :8001   （services/we-mp-rss/start.sh）
  ├─ /panel/ /v1/  → wb2api :7863     （services/routes.d/wb2api.conf）
  └─ /_internal/*  → edge-helper 钩子 （services/hooks.json）
```

完整架构见 [docs/architecture.md](docs/architecture.md)；通用网关、控制面 API、客户端在 wb-connect 仓库。

## 本仓库内容

| 路径 | 作用 |
| --- | --- |
| `services/routes.d/dsh.conf` | `/dsh` 自动登录、WebSocket/SSE 反向代理到 dsh |
| `services/routes.d/wb2api.conf` | `/panel/`、`/v1/` 反向代理，注入本地 wb2api `api_key` |
| `services/hooks.json` | 通用 edge-helper 钩子：dsh `cookie-login`、wb2api `json-header` |
| `services/we-mp-rss/start.sh` | 渲染根路径 nginx include（注入长期管理员 JWT）并拉起 WeRSS（`127.0.0.1:8001`） |
| `scripts/boot.sh` | 拉起 wb2api/dsh/WeRSS 上游，再启动 wb-connect 栈；`watch` 用于保活 |
| `scripts/bootstrap.sh` | 安装 nginx、写 `/workspace/etc/wb.env`、构建 wb-connect 二进制并启动 |
| `stack.env.example` | 配置模板（通用 + dsh/wb2api/WeRSS） |

## 部署

前提：`wb-connect` 已放在 `/workspace/wb-connect`（或配置 `WB_CONNECT_DIR`）。

```bash
cd /workspace/workbuddy-exec
SANDBOX_HOST=<sandbox>.app.workbuddy.host PUBLIC_SCHEME=https bash scripts/bootstrap.sh
```

`bootstrap.sh` 会：
1. 安装 nginx（`SKIP_INSTALL=1` 可跳过）；
2. 写入 `/workspace/etc/wb.env`（权限 600），已有配置则补齐 `WB_CONNECT_DIR`/`ROUTES_DIR`/`EDGE_HOOKS_FILE`/`WB_STATE_DIR`/`WEMP_*`；
3. 缺少 wb-connect Go 二进制时调用 `/workspace/wb-connect/scripts/build-go.sh`；
4. 调用 `scripts/boot.sh` 拉起 wb2api/dsh/WeRSS 上游并启动 wb-connect 栈。

WorkBuddy 发布 3000 端口时，启动命令用 `bash scripts/boot.sh watch`。

## 管理命令

```bash
WB_CONNECT_DIR=/workspace/wb-connect
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env start
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env status
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env check
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env stop
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env logs wbexec --lines 80
```

渲染结果在 `WB_STATE_DIR`（默认 `/workspace/wb-connect/.state`）：
`nginx.conf`、`rendered-routes.d/*.conf`、`hooks.json` 路径引用、pid 与日志。

## 配置

`/workspace/etc/wb.env` 示例见 `stack.env.example`。关键项：

| 变量 | 说明 |
| --- | --- |
| `WB_CONNECT_DIR` | wb-connect 仓库位置，默认 `/workspace/wb-connect` |
| `ROUTES_DIR` | 本仓库路由片段目录，指向 `/workspace/workbuddy-exec/services/routes.d` |
| `EDGE_HOOKS_FILE` | 本仓库钩子文件，指向 `/workspace/workbuddy-exec/services/hooks.json` |
| `SANDBOX_HOST` / `PUBLIC_SCHEME` | 对外域名与协议；渲染进路由的 Host 与跳转基准 |
| `WB_BIND:WB_PORT` | nginx 公网监听（WorkBuddy 转发到 3000） |
| `WB_CONTROL_BIND:WB_CONTROL_PORT` | wb-connect wbexec 控制面（默认 `127.0.0.1:3101`） |
| `EDGE_BIND:EDGE_PORT` | edge-helper（默认 `127.0.0.1:3102`） |
| `WB_STATE_DIR` | 运行状态，默认 `/workspace/wb-connect/.state` |
| `DSH_HOST:DSH_PORT` | dsh 上游，默认 `127.0.0.1:3080` |
| `DSH_TOKEN_FILE` | dsh token，默认 `/workspace/dsh/web.token` |
| `WB2API_HOST:WB2API_PORT` | wb2api 上游，默认 `127.0.0.1:7863` |
| `WB2API_CONFIG` | wb2api 配置（读取 `api_key`），默认 `/workspace/wb2api/config.json` |
| `WB2API_API_KEY` | 可选；覆盖配置文件里的 `api_key` |

路由片段支持占位符：`@@SANDBOX_HOST@@`、`@@PUBLIC_SCHEME@@`、`@@DSH_HOST@@`、`@@DSH_PORT@@`、`@@WB2API_HOST@@`、`@@WB2API_PORT@@` 等，配置里的任意 `KEY` 都可写成 `@@KEY@@`。

## 验证

```bash
# 渲染 + nginx 语法检查
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
nginx -t -c /workspace/wb-connect/.state/nginx.conf

# 服务状态与健康检查
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env status
```

## 调用示例

控制接口由 wb-connect 提供（`/__exec`、`/__upload`、`/__download`），客户端在 wb-connect 的 `client/wbexec.py`：

```bash
LINK="https://<sandbox>.app.workbuddy.host/?sharecode=XXXX"
BASE="${LINK%%\?*}"; BASE="${BASE%/}"
curl -sS -c /tmp/wb.cookies "$LINK" >/dev/null
curl -sS -b /tmp/wb.cookies -H 'Content-Type: application/json' \
  -d '{"cmd":"uname -a && ls -la /workspace"}' "$BASE/__exec"
```

## 安全说明

- **分享链接 = 该沙箱的 root 远程执行权限**，只用于临时/一次性沙箱，不要发到公开场所。
- 默认依赖 WorkBuddy 网关做访问控制；如需额外一层，可在 wb.env 设置 `WB_EXEC_TOKEN`。
- 首选用直连分享链接；不默认使用 `*.kanou.ccwu.cc`、Cloudflare Tunnel 或 Worker 自定义域名。
