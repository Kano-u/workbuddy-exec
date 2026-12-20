# WorkBuddy2API / 沙箱入口部署记录

本文件是当前现网部署的总览。各子系统的完整部署步骤与排障表见对应 Skill（路径见 [README.md](README.md)）。

## 访问地址

> **2026-12-17 更新**：按“不兼容原则”，`*.kanou.ccwu.cc` 全部子域名入口（wb2api / nexttodo / dsh / ddsh / et / cfg / et-9a030f / kiss）已关闭（DNS 记录、Worker 自定义域名、命名隧道均已删除）。现只保留 EasyTier 入口 `http://10.26.26.4:3000`；下表隧道/自定义域名为历史记录。

同一套沙箱 3000 端口服务通过以下公网入口暴露，能力不同：

| 入口 | 地址 | 说明 |
| --- | --- | --- |
| EasyTier 直连（主入口，推荐） | `http://10.26.26.4:3000` | 经 EasyTier 虚拟网直连沙箱 3000，不经 WAF/公网；提供 `/__exec`、`/__upload`、`/__download`、`/healthz`、`/panel/`、`/v1/*`、`/dsh/`、NextTodo；需本机加入 EasyTier 虚拟网 |
| WorkBuddy 分享链接（兜底） | `https://<YOUR_SANDBOX_HOST>/?sharecode=<YOUR_SHARE_CODE>` | 原始入口，首次访问颁发 `__wb_rsc` Cookie；前置腾讯云 WAF |
| Cloudflare 命名隧道（wb2api） | `https://wb2api.kanou.ccwu.cc` | 直连沙箱 `127.0.0.1:3000`，不经过分享网关/WAF；仅提供 `/panel/`、`/v1/*`（`/` 302 到 `/panel/`，其他路径 404）；与 dsh/NextTodo 共用隧道 `wb2api-dsh`，URL 即凭证 |
| Cloudflare 命名隧道（NextTodo） | `https://nexttodo.kanou.ccwu.cc` | 直连沙箱 `127.0.0.1:3000`，不经过分享网关/WAF；提供 NextTodo 网页端 `/`、`/mcp`、`/api/*`、WS；与 wb2api/dsh 共用隧道 `wb2api-dsh`，URL 即凭证 |
| Cloudflare 命名隧道（dsh） | `https://dsh.kanou.ccwu.cc` | 直连沙箱 `127.0.0.1:3000`，不经过分享网关/WAF；专用于 dsh `/dsh/`，URL 即凭证 |
| Cloudflare Worker（备用） | `https://wb2api-worker.<account>.workers.dev` | 仅作备用（`workers.dev` 国内 DNS 常被污染）；校验 `/v1` 的 `CLIENT_KEY`，自动注入 `X-Share-Code`，仍受分享网关 WAF 影响。`wb2api.kanou.ccwu.cc` 已不再绑定 Worker 自定义域名 |

各服务路径：

- **管理面板**：`https://wb2api.kanou.ccwu.cc/panel/`（`wb2api.kanou.ccwu.cc/` 与 `/panel` 302 到 `/panel/`，否则相对资源 404）
- **wb2api 网关（OpenAI 兼容）**：`/v1/*`
  - 分享链接：需带分享凭据（`X-Share-Code` / `?sharecode=` / Cookie），代理会注入 `config.json` 的 `api_key`
  - Worker（备用 workers.dev）：客户端 API Key 必须等于 `CLIENT_KEY`（即 `config.json` 的 `api_key`），Worker 自动注入 `X-Share-Code`
  - 命名隧道（`wb2api.kanou.ccwu.cc`）：直连 3000，不校验 API Key，`combined_server` 会注入 wb2api key
- **NextTodo 网页端 / MCP**：`https://nexttodo.kanou.ccwu.cc/`、`https://nexttodo.kanou.ccwu.cc/mcp`（见 [nexttodo.md](nexttodo.md)）
- **NextTodo MCP 直连**：`https://<YOUR_SANDBOX_HOST>/mcp` + `X-Share-Code` + `X-NextTodo-Authorization`
- **dsh（DeepSeekRuntime）**：`http://10.26.26.4:3000/dsh/`（EasyTier 主入口，免 token 自动登录）或 `https://dsh.kanou.ccwu.cc/dsh/`（隧道备用，见 [dsh.md](dsh.md)）
- **控制接口**：`/__exec`、`/__upload`、`/__download`、`/healthz`（见 `D:/2/wb-connect/connect/README.md`）

## 架构

```text
手机浏览器 / OpenAI 客户端 / NextTodo 客户端
   │
   ├─ 分享链接 https://<YOUR_SANDBOX_HOST>  ── WorkBuddy 网关（校验 sharecode，剥离 Cookie/Authorization；腾讯云 WAF）
   ├─ Worker   https://wb2api-worker.<account>.workers.dev（备用）── Worker（校验 /v1 CLIENT_KEY；注入 X-Share-Code；
   │                                            非 wb2api 路径把 Cookie/Authorization 转成 X-NextTodo-Authorization；
   │                                            设置 X-NextTodo-Host；WS 双向转发；/dsh* 直接 404）
   └─ 隧道     https://wb2api.kanou.ccwu.cc    ── Cloudflare 命名隧道（wb2api 面板/网关）
               https://nexttodo.kanou.ccwu.cc   ── 同一隧道 wb2api-dsh（NextTodo 独立入口）
               https://dsh.kanou.ccwu.cc        ── 同一隧道 wb2api-dsh（dsh 独立入口）
                         │
                         ▼
沙箱 :3000  combined_server.py（由 wbexec_server.py 继承控制接口）
   ├─ /v1*、/panel*                  → 127.0.0.1:7863 wb2api-panel（删除入站 Authorization，注入本地 api_key）
   ├─ /dsh*（仅 DSH_ONLY_HOSTS）      → 127.0.0.1:3080 dsh（剥离 /dsh 前缀；自动登录 302；Host 保持请求域名）
   ├─ nexttodo.kanou.ccwu.cc 全部      → 127.0.0.1:8080 NextTodo（自动拉起；X-NextTodo-* 还原为 Authorization/Cookie；
   │                                       Host/X-Forwarded-Host 用 X-NextTodo-Host 或原 Host）
   ├─ wb2api/dsh 专用域名的其他路径    → 404（`/` 分别 302 到 `/panel/`、`/dsh/`）
   ├─ 其他 Host（分享链接等）其余路径  → 127.0.0.1:8080 NextTodo（兼容旧入口）
   └─ /__exec /__upload /__download /healthz 等控制接口保留在 3000
```

## 沙箱内部组件

| 端口 | 进程 | 说明 |
| --- | --- | --- |
| 3000 | `/workspace/workbuddy-exec/server.py` | 合并代理（由 `combined_server.py` 复制），导入同目录 `wbexec_server.py`（原版 server.py 备份，首次部署时保留，不能覆盖） |
| 7863 | `/workspace/wb2api/wb2api` | wb2api-panel，数据在 `/workspace/wb2api/`（`config.json`、`auths/`、`data/`） |
| 8080 | `/workspace/nexttodo/nexttodo-server serve` | NextTodo，数据 `/workspace/nexttodo/data`、前端 `/workspace/nexttodo/web`；8080 未监听时由 `combined_server._ensure_nexttodo()` 自动拉起 |
| 3080 | `dsh --profile web` | dsh Web UI，运行目录 `/workspace/dsh/`，配置 `/workspace/dsh/patch.yml`，token `/workspace/dsh/web.token` |

`combined_server.py` 关键环境变量：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WB_PROXY_HOST` / `WB_PROXY_PORT` | `127.0.0.1` / `7863` | wb2api 上游 |
| `WB2API_CONFIG` | `/workspace/wb2api/config.json` | 读取注入用 `api_key` |
| `NEXTTODO_HOST` / `NEXTTODO_PORT` | `127.0.0.1` / `8080` | NextTodo 上游 |
| `DSH_PROXY_HOST` / `DSH_PROXY_PORT` | `127.0.0.1` / `3080` | dsh 上游 |
| `DSH_TOKEN_FILE` | `/workspace/dsh/web.token` | 自动登录读取的 dsh token |
| `DSH_HOST_HEADER` | 空 | 转发给 dsh 的 Host；为空时用请求域名本身（保证 Origin 与 Host 一致） |
| `DSH_ONLY_HOSTS` | `dsh.kanou.ccwu.cc`（逗号分隔） | 仅这些 Host 才代理 dsh；其 `/` 302 到 `/dsh/` |
| `NEXTTODO_ONLY_HOSTS` | `nexttodo.kanou.ccwu.cc`（逗号分隔） | 仅这些 Host 全部代理到 NextTodo（含 `/`、`/mcp`、WS） |
| `WB_ONLY_HOSTS` | `wb2api.kanou.ccwu.cc`（逗号分隔） | 这些 Host 的 `/` 302 到 `/panel/`；仅允许 `/panel*`、`/v1*`，其他路径 404 |

## 鉴权链路

### 分享链接（WorkBuddy 网关）

网关在请求到达沙箱前校验分享凭据，只带 Base URL 会得到 `403 链接不完整`。支持：

- 请求头 `X-Share-Code: <YOUR_SHARE_CODE>`（推荐）
- Query `?sharecode=<YOUR_SHARE_CODE>`
- Cookie `__wb_rsc=<打开分享链接后获得的 Cookie>`（约 30 天）

分享网关还会改写/剥离普通 `Authorization` 与 `Cookie`，因此：
- wb2api：`combined_server` 删除入站 `Authorization` 并注入本地 `api_key`，客户端 API Key 可填任意非空值（经 Worker 时例外，必须等于 `CLIENT_KEY`）
- NextTodo：凭据走自定义头 `X-NextTodo-Authorization` / `X-NextTodo-Cookie`，由 `combined_server` 还原

### 第三方客户端接入 `/v1`

- 分享链接：Base URL `https://<YOUR_SANDBOX_HOST>/v1` + `X-Share-Code`；不支持自定义头的客户端用 `assets/local_bridge.py` 本地桥接（默认 `127.0.0.1:8787/v1`）
- 手机端：命名隧道 `https://wb2api.kanou.ccwu.cc/v1` + 任意非空 API Key（经隧道不校验 key），无需自定义头/Cookie/Query；备用 Worker 则需 `CLIENT_KEY`
- 模型 ID 用 `/v1/models` 返回的完整 ID，例如 `cn:deepseek-v4.1-flash`

验证：

```bash
curl https://wb2api.kanou.ccwu.cc/v1/models -H "Authorization: Bearer <YOUR_API_KEY>"
```

### Worker 关键点（`.agents/skills/cloudflare-worker-gateway/src/index.js`）

1. `/v1*` 校验 `CLIENT_KEY`（`Authorization: Bearer` / `x-api-key` / `api-key`）；`/mcp` 不校验，交给 NextTodo token
2. `/dsh`、`/dsh/*` 直接返回 404（dsh 只在独立域名提供）
3. 转发上游时设置 `X-Share-Code`、`X-NextTodo-Host: url.host`，删除 `host`
4. 非 wb2api 路径把 `X-NextTodo-Authorization` / `Authorization` / `nt_session` Cookie 规范为 `X-NextTodo-Authorization` 并删除 `authorization`
5. 非 GET/HEAD 透传 `request.body`；响应直接 `new Response(resp.body, ...)` 透传 SSE
6. WebSocket（`Upgrade: websocket`）清掉 `sec-websocket-*` 后 fetch 上游取 `webSocket`，双 `WebSocketPair` 双向转发（NextTodo `/api/v1/sync` 依赖）
7. 上游 `Location` 重写为 Worker 域名；`*.workers.dev` 国内 DNS 被污染，Worker 仅作备用（现网 `wb2api.kanou.ccwu.cc` 已改为命名隧道）

部署前把 `.state/cloudflare/wrangler.local.toml` 复制为技能目录的 `wrangler.toml` 再 `npx --yes wrangler@latest deploy`；公开仓库中的 `wrangler.toml` 只有占位符。

## WAF 与 Cloudflare 命名隧道

WorkBuddy 分享网关前置腾讯云 WAF，按请求**内容特征**拦截（非频率）：经分享链接或 Worker 的 `/v1` 请求也可能返回 403 HTML。彻底绕开需让流量不经过分享网关：
- **主通道：EasyTier 虚拟网 `http://10.26.26.4:3000`**（无 WAF、无公网暴露、不依赖隧道）。云端 3000 端口在平台重启后会由 `combined_server.py` 启动钩子 + watchdog 自动执行 `/workspace/boot-services.sh` 拉起 EasyTier/wb2api/dsh；虚拟网络内所有控制接口与管理页面均走该地址。

- 命名隧道 `wb2api-dsh`：`https://wb2api.kanou.ccwu.cc`、`https://nexttodo.kanou.ccwu.cc`、`https://dsh.kanou.ccwu.cc` → `http://127.0.0.1:3000`
- 沙箱启动：`bash /workspace/dsh/start-named-tunnel.sh`（cloudflared + `/workspace/dsh/cf-config.yml`，凭据 `/workspace/dsh/cf-credentials.json`）
- DNS：三条 `CNAME wb2api.kanou.ccwu.cc / nexttodo.kanou.ccwu.cc / dsh.kanou.ccwu.cc → <tunnel-id>.cfargotunnel.com`（proxied）；旧版 cloudflared `route dns` 可能写错 tunnel id，需用 API 修正
- 性能：隧道首请求含 DNS/TCP/TLS，后续复用 HTTP/2 keep-alive 与 4 条隧道连接
- 备选 Quick Tunnel：`bash /workspace/start-tunnel.sh 3000`，URL 随机且国内常被 DNS 污染，仅调试用
- 安全：隧道域名 `wb2api.kanou.ccwu.cc` / `nexttodo.kanou.ccwu.cc` / `dsh.kanou.ccwu.cc` 等价于直接暴露沙箱 3000（`/v1` 不校验 key、`/dsh` 免 token 自动登录、`/__exec` 无额外鉴权），URL 即凭证，勿外传

## 当前部署情况

- 沙箱部署位置：`/workspace/wb2api/`、`/workspace/nexttodo/`、`/workspace/dsh/`、`/workspace/workbuddy-exec/`
- wb2api 版本：`wb2api-panel v2026.12.16.1225`（linux-amd64）
- 本地数据来源：`D:\0\Downloads\wb2api-panel - 复制`
- 已导入 `config.json`、`auths/`、`data/`；共 3 个账号（2 个可用、1 个禁用，禁用账号 `0534c42e…`）
- NextTodo：从用户 Fork `Kano-u/NextTodo` 构建，数据 `/workspace/nexttodo/data`，管理员/API token 见 `.state/nexttodo/nexttodo-local.md`
- dsh：`@deepseek-ai/dsh@0.3.0-rc.2`，独立 Node 24 在 `/workspace/dsh/node`，模型走 wb2api `http://127.0.0.1:7863/v1`（默认 `cn:deepseek-v4.1-flash`）
- 命名隧道入口：`https://wb2api.kanou.ccwu.cc`（wb2api）、`https://nexttodo.kanou.ccwu.cc`（NextTodo）、`https://dsh.kanou.ccwu.cc`（dsh），共用隧道 `wb2api-dsh`
- 入口汇总见 `.state/cloudflare/cloudflare-local.md`、`.state/nexttodo/nexttodo-local.md`、`.state/cloudflare/tunnel-local.md`
- 更新日期：2026-12-16

## 重新部署

沙箱可能随时被回收。按顺序使用：

1. `.agents/skills/workbuddy2api-deploy/SKILL.md` — 恢复 wb2api + 3000 合并代理（`wbrun` 用 gzip+base64 绕 WAF；重启 3000 用 `restart-3000.sh`，禁止 `pkill -f`）
2. `.agents/skills/nexttodo-deploy/SKILL.md` — 恢复 NextTodo 与 MCP
3. `.agents/skills/dsh-deploy/SKILL.md` — 恢复 dsh 与 `/dsh/`
4. `.agents/skills/cloudflare-worker-gateway/SKILL.md` — 重建命名隧道（ingress 同时配置 `wb2api.kanou.ccwu.cc`、`nexttodo.kanou.ccwu.cc`、`dsh.kanou.ccwu.cc`）；Worker 仅作 workers.dev 备用

上传 `combined_server.py` 需 gzip+base64（直接上传文本会被 WAF 403）；重启 3000 需在沙箱内 `nohup setsid bash -c "sleep 1; bash /workspace/workbuddy-exec/restart-3000.sh" &` 异步执行。
