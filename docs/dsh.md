# DeepSeek harness（dsh）部署

完整步骤与排障表见 `.agents/skills/dsh-deploy/SKILL.md`；本文件是现网摘要。

## 现网部署

> **2026-12-17 更新**：入口优先级为 **直连 > EasyTier > 隧道/自定义域名**。`*.kanou.ccwu.cc` 与 Cloudflare 隧道已全部关闭，不要重建。
> dsh 首选直连：`https://<sandbox>.app.workbuddy.host/dsh/`（自动登录，浏览器已实测可用，含对话流式响应）；EasyTier `http://10.26.26.4:3000/dsh/` 仅作备用。

| 项 | 值 |
| --- | --- |
| 包 | `@deepseek-ai/dsh@0.3.0-rc.2`（要求 Node ≥ 24.22.3） |
| 安装目录 | `/workspace/dsh/app`；独立 Node 24.24.0 在 `/workspace/dsh/node` |
| 命令包装 | `/usr/local/bin/dsh`：`PATH=/workspace/dsh/node/bin:$PATH exec /workspace/dsh/app/node_modules/.bin/dsh "$@"` |
| 模型后端 | wb2api `http://127.0.0.1:7863/v1`，模型 `cn:deepseek-v4.1-flash`（默认）/ `cn:deepseek-v4-pro`，上下文 1M，maxTokens 128k |
| 监听 | `127.0.0.1:3080`（`--profile web`） |
| 访问地址（主入口） | `https://<sandbox>.app.workbuddy.host/dsh/`（直连，自动登录）；备用 `http://10.26.26.4:3000/dsh/`（EasyTier） |

## 直连 dsh 的实现条件

- nginx 监听 3000，`services/routes.d/dsh.conf` 把 `/dsh/*` 转发到 `127.0.0.1:3080`（`/dsh` 302 补斜杠），并支持 WebSocket/SSE。
- 转发时 `Host`/`X-Forwarded-Host` 设为 `@@SANDBOX_HOST@@`（公开域名），与 dsh `--trusted-host <sandbox>` 对齐，避免 `Origin≠Host` 403。
- 自动登录：`auth_request /_internal/dsh-auth` → edge-helper 检查 `dsh-auth-<base64url(sha256(SANDBOX_HOST))>` cookie；缺失时读取 `/workspace/dsh/web.token` 并 302 到 `/dsh/?token=<TOKEN>`；dsh 完成 303 种 Cookie 后放行。token 轮换自动生效。
- `/sw.js` 固定返回自销毁 worker（清缓存 + `unregister()`），旧 NextTodo Service Worker 会被替换并注销，不再劫持 `/dsh/`。
- 验证命令与浏览器测试见 `.agents/skills/dsh-deploy/SKILL.md`。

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

新架构由 **nginx + edge-helper** 实现（本仓库配置）：

- `services/routes.d/dsh.conf`：`/dsh` → 302 `/dsh/`；`/dsh/` 上 `auth_request /_internal/dsh-auth`，401 时跳到 edge-helper 返回的 `X-Login-Location`；`proxy_pass http://@@DSH_HOST@@:@@DSH_PORT@@/`（去掉 `/dsh` 前缀），保留 Upgrade/Connection，关闭 proxy buffering，SSE/WS 超时 3600s。
- `services/hooks.json`：`/_internal/dsh-auth` 为 `cookie-login` 钩子，检查 `dsh-auth-<base64url(sha256(SANDBOX_HOST))>` cookie；没有且 URL 无 `token=` 时读 `DSH_TOKEN_FILE`，返回 401 + `X-Login-Location: /dsh/?token=<TOKEN>`；文件缺失返回 503。
- 转发 Host 固定为 `@@SANDBOX_HOST@@`；WorkBuddy 分享网关会把入站 `Host` 改写成 `127.0.0.1`，所以必须由反代重写为公开域名，而不是把回环 Host 透传给 dsh。
- 旧 `combined_server.py` / `server.py` 已移除；若仍看到它们说明沙箱未切到 wb-connect 新栈。

## 主入口：直连（推荐）；EasyTier 备用

- 直连：`https://<SANDBOX_HOST>/dsh/`（自动登录，见上）。
- 备用 EasyTier：虚拟网内 `http://10.26.26.4:3000/dsh/`；dsh `--trusted-host` 需包含 `10.26.26.4`，nginx 路由对任意 Host 都按路径转发。
- 沙箱重启自愈：`scripts/boot.sh watch` 拉起 wb2api/dsh 上游并调用 `wbstack` 看护 nginx + Go 服务；上游未监听时 boot 会补拉。

## 公网入口（Cloudflare 命名隧道，历史参考；默认不使用）

- 沙箱内：`bash /workspace/dsh/start-named-tunnel.sh`（setsid 脱离 `__exec` 运行 `/workspace/cloudflared tunnel --config /workspace/dsh/cf-config.yml run`，日志出现 4 条 `Registered tunnel connection` 即就绪）
- 隧道 ingress：`<DSH_DOMAIN>`、`<DSH_DIRECT_DOMAIN>` → `http://127.0.0.1:3000`，其余 404（模板 `assets/cf-tunnel-config.yml`）
- 直连跳转：`combined_server` 对 `DSH_DIRECT_HOSTS`（默认 `ddsh.kanou.ccwu.cc`）返回 302 到 `DSH_DIRECT_URL_FILE`（默认 `/workspace/workbuddy-exec/dsh-direct-url.txt`，内容为 `https://<sandbox-host>/dsh/?sharecode=<CODE>`）；同名的 `DSH_DIRECT_URL` 环境变量可覆盖文件
- DNS：`CNAME <DSH_DOMAIN>`、`CNAME <DSH_DIRECT_DOMAIN>` → `<tunnel-id>.cfargotunnel.com`（proxied）；wrangler OAuth token 无 DNS 编辑权限，用 Cloudflare 控制台或带 `Zone:DNS:Edit` 的 API Token；旧版 cloudflared `route dns` 可能写错 tunnel id，需用 API PATCH 修正
- 沙箱重启后需重跑 `start-named-tunnel.sh` 并确认 3000 在跑（`ss -ltnp | grep 3000`）
- 备选 Quick Tunnel：`bash /workspace/start-tunnel.sh 3000`，随机 `*.trycloudflare.com`，国内 DNS 常被污染且重启即变，仅调试用

## 验证

```bash
LINK="https://<SANDBOX_HOST>/?sharecode=<SHARE_CODE>"
BASE="${LINK%%\?*}"; BASE="${BASE%/}"
curl -sS -c /tmp/dsh.jar "$LINK" -o /dev/null
# 未登录：应 302 到 /dsh/?token=...
curl -sS -b /tmp/dsh.jar -m 20 -o /dev/null -D - "$BASE/dsh/" | grep -iE '^HTTP|location'
# 自动登录全链路：302 -> 303 + Set-Cookie -> 200 SPA
curl -sS -m 25 -L -c /tmp/dsh.jar -b /tmp/dsh.jar -D /tmp/dsh.h -o /tmp/dsh.html "$BASE/dsh/"
grep -iE '^HTTP|location|set-cookie' /tmp/dsh.h | cut -c1-90
head -c 80 /tmp/dsh.html   # 应含 <base href="./">
```

浏览器验证（ego-browser）：`page.goto("https://<SANDBOX_HOST>/dsh/")` 等 5~8s，`page.snapshot()`，title 应为 `DeepSeekRuntime`；首次有「预览版说明」弹窗点「继续」；输入框 `page.fill("ref=50", "只回复这四个字母：DSHOK")`，发送按钮 `button[aria-label="发送消息"]`，等 20~30s 检查 `document.body.innerText` 含 `DSHOK`。

## 关键坑

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 浏览器打开 `/dsh/` 显示 NextTodo | 浏览器残留 NextTodo 根作用域 Service Worker 劫持导航 | nginx 对 `/sw.js` 返回自销毁 worker；强刷或清站点数据后恢复 |
| 浏览器白屏 / 资源 403，`curl` 正常 | 反代改写 Host 导致 `Origin≠Host` | nginx 转发 dsh 时把 `Host`/`X-Forwarded-Host` 设为 `@@SANDBOX_HOST@@`，并确保该域名在 dsh `--trusted-host` 中 |
| dsh 返回 401 / 403 forbidden | Host/Origin 不在 `--trusted-host`，或 cookie 名不匹配 | 加 `--trusted-host`；edge-helper 按 `SANDBOX_HOST` 哈希精确匹配 cookie |
| 自动登录循环 302 | 钩子无条件 302 | 仅无当前 authority cookie 且无 `token=` 时才由钩子返回登录跳转 |
| 启动报 Node engines 不满足 | 沙箱默认 Node 22 | 独立 Node 24 + wrapper，不改 nvm 默认 |
| `__upload` 返回 403 HTML | 腾讯云 WAF 内容拦截 | gzip+base64 上传，`__exec` 命令也用 gzip+base64 |
| 重启 3000 后 `__exec` 非 JSON/超时 | 重启杀掉当前连接 | 用 `wbstack restart` 异步执行，等几秒后验证 |

## 安全提醒

隧道域名等价于直接暴露沙箱 3000：`/v1/*` 无 API Key 校验、`/dsh/` 免 token 自动登录、`/__exec` 无额外鉴权（仅靠 URL 不公开）。务必不要外传 `<DSH_DOMAIN>`；需要对外分享时给 `/dsh/`、`/__exec` 加访问门禁（如 Cloudflare Access 或 Worker 校验一次性口令后种长期 Cookie）。
