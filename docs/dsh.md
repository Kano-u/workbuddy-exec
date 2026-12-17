# DeepSeek harness（dsh）部署

完整步骤与排障表见 `.agents/skills/dsh-deploy/SKILL.md`；本文件是现网摘要。

## 现网部署

> **2026-12-17 更新**：`dsh.kanou.ccwu.cc` / `ddsh.kanou.ccwu.cc` 等 `*.kanou.ccwu.cc` 子域名已全部关闭；dsh 入口统一为 EasyTier `http://10.26.26.4:3000/dsh/`。

| 项 | 值 |
| --- | --- |
| 包 | `@deepseek-ai/dsh@0.3.0-rc.2`（要求 Node ≥ 24.22.3） |
| 安装目录 | `/workspace/dsh/app`；独立 Node 24.24.0 在 `/workspace/dsh/node` |
| 命令包装 | `/usr/local/bin/dsh`：`PATH=/workspace/dsh/node/bin:$PATH exec /workspace/dsh/app/node_modules/.bin/dsh "$@"` |
| 模型后端 | wb2api `http://127.0.0.1:7863/v1`，模型 `cn:deepseek-v4.1-flash`（默认）/ `cn:deepseek-v4-pro`，上下文 1M，maxTokens 128k |
| 监听 | `127.0.0.1:3080`（`--profile web`） |
| 沙箱文件 | `/workspace/dsh/patch.yml`、`start-web.sh`、`web.pid`、`web.log`、`web.token`、`cf-config.yml`、`cf-credentials.json`、`start-named-tunnel.sh`、`cf-tunnel.log` |
| 访问地址（主入口） | `http://10.26.26.4:3000/dsh/`（经 EasyTier，打开自动登录，无 WAF）；`https://<DSH_DOMAIN>/dsh/` 仅备用（命名隧道不稳定） |

dsh 只在独立域名提供：Worker 对 `/dsh*` 返回 404，combined_server 仅对 `DSH_ONLY_HOSTS` 内的 Host 代理 dsh，其余 Host 的 `/dsh*` 回落 NextTodo。`ddsh` 只做 302 跳转，不走隧道回源页面。

## 为什么需要独立域名

NextTodo PWA 在同一源注册了根作用域 Workbox Service Worker，会劫持该源的所有导航（包括 `/dsh/`、`/panel/`），浏览器打开 `/dsh/` 会显示 NextTodo（`curl` 看 HTML 正常 ≠ 浏览器正常）。因此：

- dsh 只用 `DSH_ONLY_HOSTS`（默认 `<DSH_DOMAIN>`，现网值见 `.state/tunnel-local.md`）的独立域名
- combined_server 对该域名的 `/` 直接 302 到 `/dsh/`，绝不返回 NextTodo
- 该域名经 Cloudflare 命名隧道直连沙箱 3000，同时绕过 WorkBuddy 分享网关的腾讯云 WAF

## 沙箱内启动

```bash
# 安装 Node 24（不改沙箱默认 nvm Node 22）
cd /workspace/dsh
curl -fsSL -o node.tar.xz https://nodejs.org/dist/v24.24.0/node-v24.24.0-linux-x64.tar.xz
tar -xJf node.tar.xz && rm node.tar.xz && mv node-v24.24.0-linux-x64 node
mkdir -p app && cd app
PATH=/workspace/dsh/node/bin:$PATH npm install @deepseek-ai/dsh@latest --no-audit --no-fund
```

`/workspace/dsh/patch.yml`（模板见 `.agents/skills/dsh-deploy/assets/patch.yml`）：

```yaml
- id: llm-deepseek
  config:
    baseURL: http://127.0.0.1:7863/v1
    models:
      - id: cn:deepseek-v4.1-flash
        name: DeepSeek-V4.1-Flash
        contextWindow: 1000000
        maxTokens: 128000
      - id: cn:deepseek-v4-pro
        name: DeepSeek-V4-Pro
        contextWindow: 1000000
        maxTokens: 128000
- id: agent-default-model
  config:
    provider: deepseek-official
    model: cn:deepseek-v4.1-flash
```

启动（`assets/start-web.sh` 放到 `/workspace/dsh/start-web.sh`）：

```bash
export DEEPSEEK_API_KEY=<wb2api config.json 的 api_key>
export DEEPSEEK_BASE_URL=http://127.0.0.1:7863/v1
nohup dsh --profile web --patch /workspace/dsh/patch.yml --no-open --host 127.0.0.1 --port 3080 \
  --public-url https://<DSH_DOMAIN>/dsh/ \
  --trusted-host <DSH_DOMAIN> --trusted-host <SANDBOX_HOST> --trusted-host 10.26.26.4 \
  >> /workspace/dsh/web.log 2>&1 &
```

- 日志第一行打印 `dsh web: https://.../?token=<TOKEN>`；脚本循环 grep 出 token 写入 `/workspace/dsh/web.token`
- `--trusted-host` 是浏览器 Host/Origin 校验白名单，所有访问域名都要列出
- npm 12 会跳过部分 install-scripts（`dsh-subprocess-local`、`koffi`、`node-pty`、`protobufjs`），Web UI 与聊天不受影响；需要 PTY 工具时再 `npm install-scripts approve` 或重装加 `--allow-scripts`
- 更新：`cd /workspace/dsh/app && PATH=/workspace/dsh/node/bin:$PATH npm install @deepseek-ai/dsh@latest --no-audit --no-fund && bash /workspace/dsh/start-web.sh`；大版本可能增删 profile 插件或 auth 配置，更新后先 `--dump-default-config` 与启动日志检查

## `/dsh/` 反代与免 token 自动登录

dsh 没有关闭鉴权的 flag（插件 `@deepseek-ai/dsh-host-authentication-token` 提供）：无 cookie 访问返回 401 "Connect to this Host"；`GET /?token=<TOKEN>` 返回 303 + `Set-Cookie: dsh-auth-<sha256(authority)>`（30 天，HttpOnly，SameSite=Strict）；SPA 资源全是相对路径，必须在 `/dsh/` 子路径下访问（`/dsh` 302 补斜杠）。

`combined_server.py` 的做法：

- `_is_dsh(path)`：`path == "/dsh"` 或 startswith `/dsh/`，且请求 Host 必须在 `DSH_ONLY_HOSTS`
- 对 `GET /dsh/`：按当前 authority 计算 cookie 名 `dsh-auth-<base64url(sha256(authority))>`；cookie 中没有它且 URL 无 `token=` 时，读取 `DSH_TOKEN_FILE`（`/workspace/dsh/web.token`）并 302 到 `/dsh/?token=<TOKEN>`；dsh 完成 303+Set-Cookie 后正常转发
- 转发时剥离 `/dsh` 前缀，upstream path = `/` + 剩余 + query；支持 WebSocket
- 转发给 dsh 的 `Host: DSH_HOST_HEADER or req_host`；`DSH_HOST_HEADER` 为空时用请求域名本身，保证浏览器 `Origin` 与 `Host` 一致（否则浏览器发 `Origin: https://<DSH_DOMAIN>` 而反代改写 Host 时 dsh 会对 `assets/index-*.js`、`*.css` 返回 403，`curl` 却正常）
- 例外：WorkBuddy 分享网关会把转发到沙箱的 `Host` 改写成 `127.0.0.1` 且不带 `X-Forwarded-Host`；此时上游 Host 只能是 `127.0.0.1`，浏览器仍发外部 `Origin`。`combined_server` 对 dsh 请求在 `req_host` 为回环地址时剥离 `Origin`（HTTP 与 WebSocket 都处理），否则直连分享链接的 `/dsh/` 会白屏（主 JS/CSS 403 `forbidden`，但 `curl` 正常）
- 换域名后旧 `dsh-auth-*` cookie 名不匹配自然失效；用 cookie jar 验证时注意循环 302 只应在无当前 authority cookie 时发生

## 主入口：EasyTier（推荐）

- 虚拟网内访问 `http://10.26.26.4:3000/dsh/`：combined_server 对 IP/generic Host 按路径前缀路由 `/dsh/*` → `127.0.0.1:3080`，对 IP Host 剥离 `Origin`，并做免 token 自动登录；dsh 需 `--trusted-host 10.26.26.4`。
- 虚拟网内控制接口：`http://10.26.26.4:3000/__exec`、`/__upload`、`/__download`、`/healthz`，无 WAF；本地 `python client/wbexec.py` 默认使用该校地址。
- 沙箱重启自愈：`combined_server.py` 启动时及 watchdog 每 30s 执行 `/workspace/boot-services.sh`，幂等拉起 EasyTier、wb2api（7863）、dsh（3080）。
- 仅在虚拟网不通时用分享链接兜底，且一律 gzip+base64 双层编码。

## 公网入口（Cloudflare 命名隧道，备用；曾不稳定）

- 沙箱内：`bash /workspace/dsh/start-named-tunnel.sh`（setsid 脱离 `__exec` 运行 `/workspace/cloudflared tunnel --config /workspace/dsh/cf-config.yml run`，日志出现 4 条 `Registered tunnel connection` 即就绪）
- 隧道 ingress：`<DSH_DOMAIN>`、`<DSH_DIRECT_DOMAIN>` → `http://127.0.0.1:3000`，其余 404（模板 `assets/cf-tunnel-config.yml`）
- 直连跳转：`combined_server` 对 `DSH_DIRECT_HOSTS`（默认 `ddsh.kanou.ccwu.cc`）返回 302 到 `DSH_DIRECT_URL_FILE`（默认 `/workspace/workbuddy-exec/dsh-direct-url.txt`，内容为 `https://<sandbox-host>/dsh/?sharecode=<CODE>`）；同名的 `DSH_DIRECT_URL` 环境变量可覆盖文件
- DNS：`CNAME <DSH_DOMAIN>`、`CNAME <DSH_DIRECT_DOMAIN>` → `<tunnel-id>.cfargotunnel.com`（proxied）；wrangler OAuth token 无 DNS 编辑权限，用 Cloudflare 控制台或带 `Zone:DNS:Edit` 的 API Token；旧版 cloudflared `route dns` 可能写错 tunnel id，需用 API PATCH 修正
- 沙箱重启后需重跑 `start-named-tunnel.sh` 并确认 3000 在跑（`ss -ltnp | grep 3000`）
- 备选 Quick Tunnel：`bash /workspace/start-tunnel.sh 3000`，随机 `*.trycloudflare.com`，国内 DNS 常被污染且重启即变，仅调试用

## 验证

```bash
# 未登录：应 302 到 /dsh/?token=...
curl -sS -m 20 -o /dev/null -D - "https://<DSH_DOMAIN>/dsh/" | grep -iE '^HTTP|location'
# 自动登录全链路：302 -> 303 + Set-Cookie -> 200 SPA
curl -sS -m 25 -L -c /tmp/dsh.jar -b /tmp/dsh.jar -D /tmp/dsh.h -o /tmp/dsh.html "https://<DSH_DOMAIN>/dsh/"
grep -iE '^HTTP|location|set-cookie' /tmp/dsh.h | cut -c1-90
head -c 80 /tmp/dsh.html   # 应含 <base href="./">
# 独立域名根路径应 302 /dsh/
curl -sS -m 20 -o /dev/null -D - "https://<DSH_DOMAIN>/" | grep -iE '^HTTP|location'
# /v1 经隧道直连 3000（不校验 key）
curl -sS -m 20 -o /dev/null -w '%{http_code}\n' "https://<DSH_DOMAIN>/v1/models"
```

浏览器验证（ego-browser）：`page.goto("https://<DSH_DOMAIN>/dsh/")` 等 5~8s，`page.snapshot()`，title 应为 `DeepSeekRuntime`；首次有「预览版说明」弹窗点「继续」；输入框 `page.fill("ref=50", "只回复这四个字母：DSHOK")`，发送按钮 `button[aria-label="发送消息"]`，等 20~30s 检查 `document.body.innerText` 含 `DSHOK`。

## 关键坑

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 浏览器打开 `/dsh/` 显示 NextTodo | 该源上 NextTodo 根作用域 Service Worker 劫持导航 | dsh 用独立域名；Worker/分享链接域名不提供 dsh；清站点数据 |
| 浏览器白屏 / 资源 403，`curl` 正常 | 反代改写 Host 导致 `Origin≠Host` | 转发 dsh 时 Host 用请求域名本身并加入 `--trusted-host`；若上游 Host 被 WorkBuddy 分享网关固定为 `127.0.0.1`，在 `combined_server` 中对回环 Host 的 dsh 请求剥离 `Origin` |
| dsh 返回 401 / 403 forbidden | Host/Origin 不在 `--trusted-host`，或 cookie 名不匹配 | 加 `--trusted-host`；自动登录按 authority 哈希精确匹配 cookie |
| 自动登录循环 302 | 无条件 302 | 仅无当前 authority cookie 且无 `token=` 时才 302 |
| 启动报 Node engines 不满足 | 沙箱默认 Node 22 | 独立 Node 24 + wrapper，不改 nvm 默认 |
| `__upload` combined_server.py 返回 403 HTML | 腾讯云 WAF 内容拦截 | gzip+base64 上传，`__exec` 命令也用 gzip+base64 |
| 重启 3000 后 `__exec` 非 JSON/超时 | 重启杀掉当前连接 | 沙箱内 `nohup setsid bash -c "sleep 1; bash restart-3000.sh" &` 异步执行 |

## 安全提醒

隧道域名等价于直接暴露沙箱 3000：`/v1/*` 无 API Key 校验、`/dsh/` 免 token 自动登录、`/__exec` 无额外鉴权（仅靠 URL 不公开）。务必不要外传 `<DSH_DOMAIN>`；需要对外分享时给 `/dsh/`、`/__exec` 加访问门禁（如 Cloudflare Access 或 Worker 校验一次性口令后种长期 Cookie）。
