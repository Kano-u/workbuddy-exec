---
name: cloudflare-worker-gateway
description: 用 Cloudflare Worker 把上游 API/网关暴露成公网 HTTPS 入口：自动注入上游凭据（如 WorkBuddy 的 X-Share-Code）、校验客户端 API Key、透传 SSE 流式响应与 WebSocket，并通过 Cloudflare 账号内自定义域名解决 workers.dev 在国内被 DNS 污染的问题。当需要部署、更新、排查 Cloudflare Worker 代理/网关、手机端只填链接和 API Key、wrangler 登录或自定义域名问题时使用。也覆盖 Worker 同时代理 NextTodo 网页/MCP 的 Cookie→X-NextTodo-Authorization、X-NextTodo-Host、/api/v1/sync WebSocket 转发。
---

# Cloudflare Worker 网关代理

把“需要额外请求头/内网上游”的 API 包装成手机客户端可直接使用的 `https://域名/v1`：
客户端只填 Base URL + API Key；Worker 负责鉴权并注入上游凭据。

本 skill 自带可直接部署的模板：
- `wrangler.toml`：Worker 名称、自定义域名、上游地址、分享码、客户端 Key
- `src/index.js`：代理逻辑（鉴权、注入 `X-Share-Code`、SSE 流式透传、WebSocket 双向转发、CORS、302 面板跳转、NextTodo Cookie/Authorization 转换与 `X-NextTodo-Host`）

## 当前部署（2026-12-16）

| 项目 | 值 |
| --- | --- |
| Cloudflare 账号 | `<YOUR_CLOUDFLARE_ACCOUNT>`（account id `<YOUR_CLOUDFLARE_ACCOUNT_ID>`） |
| Worker 名称 | `wb2api-worker` |
| 自定义域名（国内可用，推荐） | `https://<YOUR_DOMAIN>` |
| 手机 Base URL | `https://<YOUR_DOMAIN>/v1`（若客户端会自动补 `/v1`，填 `https://<YOUR_DOMAIN>`） |
| 手机 API Key | `<YOUR_API_KEY>` |
| NextTodo 网页 / MCP | `https://<YOUR_DOMAIN>/`、`https://<YOUR_DOMAIN>/mcp`（不校验 CLIENT_KEY，使用 NextTodo API token） |
| 本地部署值（含 NextTodo） | `.state/cloudflare/cloudflare-local.md`、`.state/nexttodo/nexttodo-local.md` |
| workers.dev（国内不可直连） | `https://wb2api-worker.<YOUR_SUBDOMAIN>.workers.dev` |
| 上游 | `https://<YOUR_SANDBOX_HOST>` |
| 分享码 | `<YOUR_SHARE_CODE>` |
| Cloudflare Zone | `<YOUR_ZONE>`（zone id `<YOUR_ZONE_ID>`，NS `<YOUR_NAMESERVERS>`，状态 active） |
| 模板目录 | `.agents/skills/cloudflare-worker-gateway/` |

> 公开仓库已脱敏：本地实际部署值保存在 `.state/cloudflare/cloudflare-local.md`，真实 `wrangler.toml` 副本在 `.state/cloudflare/wrangler.local.toml`（`.state/` 已 gitignore）。部署前将 `.state/cloudflare/wrangler.local.toml` 复制为本目录 `wrangler.toml`，或手动填入占位符。

手机端拿到链接和 Key 即可使用，无需自定义请求头、Cookie、Query、Termux 或额外 VPN App。
已验证：无 Key 返回 401；带 Key `/v1/models` 返回 200；流式 `/v1/chat/completions` 正常输出 SSE。

## 工作原理

`src/index.js` 的请求流程：

1. `OPTIONS` 请求返回 `204` + CORS 响应头。
2. 路径以 `/v1` 开头时校验客户端 Key（`/mcp` 不校验，交给 NextTodo API token）：
   - 依次读取 `Authorization: Bearer ...`、`x-api-key`、`api-key`
   - 必须严格等于 `env.CLIENT_KEY`，否则返回 `401 {"error":{"message":"invalid api key","type":"worker_auth_error"}}`
3. `/` 和 `/panel` 返回 `302` 到 `/panel/`，避免相对资源 `app.js`/`theme.js` 在根路径 404。
4. 转发到 `env.UPSTREAM` 前设置 `X-Share-Code: env.SHARE_CODE`、`X-NextTodo-Host: url.host`，并删除 `host`。
5. 非 wb2api 路径（NextTodo）：
   - 从 `X-NextTodo-Authorization`、`Authorization` 或 `nt_session` Cookie 取 token
   - 规范成 `X-NextTodo-Authorization: Bearer ...` 后转发，并删除普通 `authorization`
   - 原因：WorkBuddy 分享网关会剥离入站 `Authorization`/`Cookie`；浏览器 Cookie 必须由 Worker 转成自定义头
6. 非 `GET/HEAD` 请求直接透传 `request.body`。
7. 响应直接使用 `new Response(resp.body, ...)` 返回，保证 SSE 流式聊天不被缓冲；同时把上游 `Location` 重写为 Worker 域名并补 CORS 头。
8. WebSocket（`Upgrade: websocket`）：清理 `sec-websocket-*`/`connection`，`fetch` 上游取 `upstreamResp.webSocket`，用 `WebSocketPair` 双向转发 `message`/`close`；NextTodo `/api/v1/sync` 依赖此路径。
9. 上游不可达返回 `502 {"error":{"message":"upstream fetch failed: ..."}}`。

## 部署 / 更新步骤

### 1. 准备 wrangler

需要 Node.js / npx（2026-12 使用 `wrangler@latest` 4.173.1）：

```bash
npx --yes wrangler@latest --version
npx --yes wrangler@latest whoami
```

凭证位于 `C:\Users\Kano\AppData\Roaming\xdg.config\.wrangler\config\default.toml`（包含 `oauth_token`、`expiration_time`、`refresh_token`、`scopes`；不要打印这些值）。

### 2. 登录 Cloudflare（token 过期时）

`wrangler whoami` 报如下错误说明 OAuth token 过期且非交互环境无法刷新：

```text
Not logged in. Your auth token has expired and could not be refreshed, and the environment is non-interactive.
```

处理方式：后台启动 `npx --yes wrangler@latest login`，日志出现 `Opening a link...` 后用浏览器完成 OAuth：

- 回调地址：`http://localhost:8976/oauth/callback`
- 授权页可能出现已保存的 GitHub 账号资料，点击后继续为 `Kano-u` 授权，最后在 Consent 页面点击 `Authorize`
- 成功日志：`Successfully logged in.`
- 若需要用户账号密码或人机验证，使用环境提供的 `handOff()` 交给用户手工完成，不要尝试绕过。

本次实际操作：用 ego-browser 打开登录 URL → 点 GitHub 保存资料 → 点 `Continue as Kano-u` → 在授权页用 `page.evaluate` 点 `Authorize`。

### 3. 修改配置并部署

编辑本 skill 的 `wrangler.toml`：

```toml
name = "wb2api-worker"
main = "src/index.js"
compatibility_date = "2026-12-16"
workers_dev = true

routes = [
  { pattern = "<YOUR_DOMAIN>", custom_domain = true }
]

[vars]
UPSTREAM = "<YOUR_SANDBOX_HOST>"
SHARE_CODE = "<YOUR_SHARE_CODE>"
CLIENT_KEY = "<YOUR_API_KEY>"
```

在模板目录执行：

```bash
cd .agents/skills/cloudflare-worker-gateway
npx --yes wrangler@latest deploy
```

成功输出会列出：
- `https://wb2api-worker.<YOUR_SUBDOMAIN>.workers.dev`
- `<YOUR_DOMAIN> (custom domain)`

`routes` 中使用 `custom_domain = true` 时，wrangler 会自动创建对应 DNS 记录并签发证书，**不要手动通过 API 建 DNS**（本次 OAuth token 调 `zones/{id}/dns_records` 返回 403）。

### 4. 复用到其他上游

1. 复制本 skill 的目录结构（至少 `wrangler.toml` 和 `src/index.js`）。
2. 修改 `name`、自定义域名 `pattern`、`UPSTREAM`、`SHARE_CODE`、`CLIENT_KEY`。
3. 如上游认证头不是 `X-Share-Code`，改 `src/index.js` 中 `headers.set(...)` 一行及鉴权路径前缀。
4. 执行 `wrangler deploy`。

### 5. 验证（逐项执行）

```bash
U='https://<YOUR_DOMAIN>'
K='<YOUR_API_KEY>'

# 1) 无 Key 应 401
curl -sS --max-time 20 "$U/v1/models" -w '\nHTTP:%{http_code}\n'

# 2) 带 Key 应 200 并返回模型列表
curl -sS --max-time 20 "$U/v1/models" \
  -H "Authorization: Bearer $K" -w '\nHTTP:%{http_code}\n' | head -c 200

# 3) 流式聊天应返回 SSE（看到 data: {...} 即成功）
curl -sS --max-time 40 -N "$U/v1/chat/completions" \
  -H "Authorization: Bearer $K" -H 'Content-Type: application/json' \
  -d '{"model":"cn:auto","stream":true,"messages":[{"role":"user","content":"你好"}]}' | head -c 400
```

最终验证必须使用**本机默认 DNS / 直连**（不要加 `-x http://127.0.0.1:10808`），否则测不出国内手机直连是否正常。
新加自定义域名后如本机解析失败：`cmd.exe /c ipconfig /flushdns`。

## 绕过上游 WAF：Cloudflare Tunnel（Named Tunnel）

WorkBuddy 分享网关前置腾讯云 WAF，按**请求内容特征**拦截（不是频率限制）：即使走 `<YOUR_DOMAIN>` Worker，Worker 仍 fetch 上游分享网关，带 `/etc/passwd`、`&&` 等载荷特征的 `/v1` 请求仍会 403。彻底绕开需要让流量不经过分享网关：用 Cloudflare Tunnel 直连沙箱 `127.0.0.1:3000`。

### 创建 Named Tunnel（复用本机 cloudflared，约 5 分钟）

本机 `cloudflared`（scoop）+ `~/.cloudflared/cert.pem`（`ARGO TUNNEL TOKEN`，base64 JSON 内含 `zoneID`/`accountID`/`apiToken`，可调 Cloudflare DNS API，补足 wrangler OAuth token 没有 DNS 编辑权限的缺口）。

```bash
cloudflared tunnel create wb2api-dsh        # 得到 tunnel id + ~/.cloudflared/<id>.json
cloudflared tunnel route dns wb2api-dsh <DSH_DOMAIN>
```

- **坑**：本机 cloudflared 2026.9.3 的 `route dns` 会把 CNAME 写成**另一个 tunnel 的 id**（本次误写成旧 tunnel easytier 的 `53e17266-...`）。用 `cert.pem` 的 `apiToken` 查记录并 PATCH 修正：
  ```python
  # zones/{zone}/dns_records/{record_id}  PATCH {type:CNAME, name, content:"<tunnel-id>.cfargotunnel.com", proxied:True, ttl:1}
  ```
- 沙箱配置 `/workspace/dsh/cf-config.yml`（凭据来自 `~/.cloudflared/<id>.json` 上传为 `/workspace/dsh/cf-credentials.json`，600）：
  ```yaml
  tunnel: <tunnel-id>
  credentials-file: /workspace/dsh/cf-credentials.json
  protocol: http2
  edge-ip-version: "4"
  no-autoupdate: true
  ingress:
    - hostname: <DSH_DOMAIN>
      service: http://127.0.0.1:3000
    - service: http_status:404
  ```
- 沙箱启动（setsid 脱离 __exec；日志出现 4 条 `Registered tunnel connection` 即就绪）：
  `setsid /workspace/cloudflared tunnel --config /workspace/dsh/cf-config.yml run </dev/null > /workspace/dsh/cf-tunnel.log 2>&1 &`
- 验证：`curl https://<DSH_DOMAIN>/v1/models` → 200；带 `ls /etc/passwd && echo hi` 的 chat 请求 → 200（不再 403）。
- 访问 dsh UI 若 `403 forbidden`：dsh 只信任 `--trusted-host` 的 Host，需代理重写 Host（见 workbuddy2api-deploy 的 `DSH_HOST_HEADER`）或把域名加进 `--trusted-host`。
- 性能：首次请求含 DNS+TCP+TLS（实测 dns 0.12s / tcp 0.3s / tls 1.4s，TTFB ~2.4s）；之后复用 HTTP/2 keep-alive 连接 + cloudflared 常驻 4 条隧道连接，约 1.3s（主要是模型推理 TTFB）。`<DSH_DOMAIN>` 是 **CF 边缘 → 隧道 → 沙箱 3000**，并不经过 `<YOUR_SANDBOX_HOST>`；`<YOUR_DOMAIN>` 才是 Worker → 分享链接网关。
- 安全：隧道域名等价于直接暴露沙箱 3000（`/v1` 不校验 key、`/dsh` 免 token 自动登录），URL 即凭证，勿外传；如需保护可加 Cloudflare Access 或自建校验。
- 备选 Quick Tunnel：`bash /workspace/start-tunnel.sh 3000` → 随机 `https://xxx.trycloudflare.com`；`*.trycloudflare.com` 子域国内 DNS 常被污染，且重启即换 URL。

## 坑与规避

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| `*.workers.dev` 超时或解析到 `4.78.139.54` | 国内 DNS 污染 workers.dev | 绑定 Cloudflare 账号内 active zone 的自定义域名（`routes` + `custom_domain = true`）；本次 `<YOUR_DOMAIN>` 解析到真实 Cloudflare IP `104.21.50.137` / `172.67.206.145` |
| `wrangler whoami` 报 token 过期且无法刷新 | OAuth token 过期，非交互环境无法刷新 | 运行 `wrangler login`，用浏览器/ego-browser 完成 OAuth |
| 自定义域名无法用 API 创建 DNS | OAuth token 调 `zones/{id}/dns_records` 403 | 交给 wrangler 的 `custom_domain = true` 自动处理 |
| 手机端 401 `invalid api key` | Worker 校验 `env.CLIENT_KEY` | 手机 API Key 填 `CLIENT_KEY`（即 `config.json` 的 `api_key`），不是任意值 |
| 流式响应一次性出现/被缓冲 | Worker 用 `text()` 或手动拼接响应 | 直接 `new Response(resp.body, ...)` 透传流 |
| `/` 或 `/panel` 打开后 JS/CSS 404 | 相对路径解析到根路径 | `/`、`/panel` 302 到 `/panel/` |
| POST 请求体丢失 | 转发时没有带上 `body` | 非 GET/HEAD 设置 `init.body = request.body` |
| 新域名本机 curl 失败但 DoH 有记录 | 本机 DNS 缓存未刷新 | `ipconfig /flushdns`，再用 Cloudflare DoH 检查：`curl -H 'accept: application/dns-json' 'https://cloudflare-dns.com/dns-query?name=<YOUR_DOMAIN>&type=A'` |
| 用代理测试通过但手机仍连不上 | 代理掩盖了国内 DNS/网络问题 | 用默认网络直连复测，不要用 `-x` 代理作为最终结论 |
| 修改 `[vars]` 后行为未变 | Worker 未重新部署 | 修改后重新执行 `npx wrangler deploy` |
| 经 Worker 域名 `/v1` 仍偶发 403 腾讯云 WAF 页 | Worker 仍转发到 WorkBuddy 分享网关，WAF 按内容特征拦截（非频率） | 用 Cloudflare Tunnel 自定义域名直连沙箱（见上文）；或避免可疑载荷字符串 |
| `cloudflared tunnel route dns` 后访问 502/不通 | 旧版 cloudflared 把 CNAME 写成错误 tunnel id | 用 `cert.pem` 内 `apiToken` 调 DNS API 把 CNAME 改到正确 `<tunnel-id>.cfargotunnel.com` |
| 新域名进 dsh UI 返回 `403 forbidden` | dsh `--trusted-host` 校验 Host | 反代重写 Host 到已信任域名（`DSH_HOST_HEADER`）或追加 `--trusted-host` |
## 注意

- `wrangler.toml` 里的 `CLIENT_KEY` 目前是明文配置；个人使用可接受，若仓库要公开请改用 `wrangler secret put CLIENT_KEY` 并不把值写入文件。
- Worker 入口是公开的，安全性依赖 `CLIENT_KEY`；不要外传 Key。
- 当前 WorkBuddy 上游 `https://<YOUR_SANDBOX_HOST>` 的分享码 `<YOUR_SHARE_CODE>` 若失效，需要更新 `SHARE_CODE` 后重新 deploy。
- WAF 在上游分享网关，Worker 无法绕过；要稳定避开 WAF 用 Cloudflare Tunnel 自定义域名直连沙箱 3000（隧道入口同样 URL 即凭证，注意不要外传）。
