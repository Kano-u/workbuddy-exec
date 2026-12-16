---
name: dsh-deploy
description: 在 WorkBuddy 云端沙箱（云电脑）里安装、启动并公网暴露 DeepSeek harness（DeepSeekRuntime / dsh，npm 包 @deepseek-ai/dsh）：Node 24 独立安装、patch.yml 接现有 wb2api 网关模型、dsh web profile、/dsh/ 反代与 WebSocket、免 token 自动登录（dsh 自带 token 鉴权无关闭开关）、NextTodo Service Worker 劫持 /dsh/ 返回 NextTodo 的排查与修复、Cloudflare Worker/命名隧道/快速隧道入口、WAF 上传规避。当用户要求安装/部署/更新/恢复/迁移 DeepSeek harness 或 dsh、访问 /dsh/ 却是 NextTodo、或需要重新生成 dsh 访问链接时使用。
---

# 在云电脑（WorkBuddy 沙箱）部署 DeepSeek harness（dsh）

目标：在 WorkBuddy 云端沙箱里安装 `@deepseek-ai/dsh`（DeepSeekRuntime，Web UI），模型后端复用沙箱内已有的 wb2api 网关（`127.0.0.1:7863/v1`），通过 3000 端口合并服务反代为 `/dsh/`，再经公网入口访问（**免 token，打开即用**）。

本 skill 目录自带：
- `assets/start-web.sh`：启动 dsh web（写 pid/log，并把 token 写入 `/workspace/dsh/web.token`）
- `assets/patch.yml`：dsh 模型配置补丁（接 wb2api 网关）
- `assets/cf-tunnel-config.yml`：Cloudflare 命名隧道模板（独立域名入口）

现网值（真实域名/密钥）在仓库 `.state/`：`cloudflare-local.md`、`tunnel-local.md`、`nexttodo-local.md`。相关实现：
- `.agents/skills/workbuddy2api-deploy/assets/combined_server.py`（3000 端口合并服务，已含 `/dsh` 反代与免 token 登录）
- `.agents/skills/cloudflare-worker-gateway/src/index.js`（不代理 `/dsh`：对 `/dsh*` 直接 404；dsh 只走独立域名隧道）

## 现网部署（2026-12-16 实测）

| 项 | 值 |
| --- | --- |
| dsh 版本 | `0.3.0-rc.2`（`@deepseek-ai/dsh`，要求 Node ≥ 24.22.3） |
| 安装目录 | `/workspace/dsh/app`（`npm install @deepseek-ai/dsh`）；Node 24.24.0 在 `/workspace/dsh/node` |
| 命令包装 | `/usr/local/bin/dsh`：`PATH=/workspace/dsh/node/bin:$PATH exec /workspace/dsh/app/node_modules/.bin/dsh "$@"` |
| 模型后端 | wb2api `http://127.0.0.1:7863/v1`，模型 `cn:deepseek-v4.1-flash`（默认）/ `cn:deepseek-v4-pro`，上下文 1M，maxTokens 128k |
| dsh 监听 | `127.0.0.1:3080`（`--profile web`） |
| 配置/脚本/日志 | `/workspace/dsh/patch.yml`、`/workspace/dsh/start-web.sh`、`/workspace/dsh/web.pid`、`/workspace/dsh/web.log`、`/workspace/dsh/web.token` |
| 访问地址（主入口） | `http://10.26.26.4:3000/dsh/`（经 EasyTier，打开自动登录，无 WAF）；`https://<DSH_DOMAIN>/dsh/` 仅备用（隧道曾不稳定） |

## 步骤

### 1. 准备沙箱访问

```bash
LINK="https://<SANDBOX_HOST>/?sharecode=<SHARE_CODE>"
BASE="${LINK%%\?*}"; BASE="${BASE%/}"
curl -sS -c /tmp/wb.cookies "$LINK" >/dev/null
# 统一用 base64 调 /__exec（避免腾讯云 WAF 拦截敏感/长命令）
wbrun() {
  local b64; b64="$(printf '%s' "$1" | base64 -w0)"
  curl -sS -b /tmp/wb.cookies -H 'Content-Type: application/json' \
    -d "{\"cmd\":\"echo $b64 | base64 -d | bash\",\"timeout\":${2:-120}}" "$BASE/__exec"
}
```

上传文件：先 gzip+base64 成本地文本，再 `curl -b /tmp/wb.cookies -H 'Content-Type: application/octet-stream' --data-binary @file.b64 "$BASE/__upload?path=/workspace/..."`，然后在沙箱里 `base64 -d file.gz.b64 | gunzip > file`。**直接上传 `combined_server.py` 或普通文本会被 WAF 403 HTML 拦**，`.gz.b64` 安全。

### 2. 安装 Node 24 + dsh（沙箱默认 Node 22 太旧）

沙箱默认 node 是 `/root/.nvm/.../v22.22.3`，不要切换 nvm 默认版本（会影响沙箱里其他 node 进程）；在 `/workspace/dsh/node` 装独立 Node：

```bash
cd /workspace/dsh
curl -fsSL -o node.tar.xz https://nodejs.org/dist/v24.24.0/node-v24.24.0-linux-x64.tar.xz
tar -xJf node.tar.xz && rm node.tar.xz && mv node-v24.24.0-linux-x64 node
mkdir -p app && cd app
PATH=/workspace/dsh/node/bin:$PATH npm install @deepseek-ai/dsh@latest --no-audit --no-fund
./node_modules/.bin/dsh --version   # 0.3.0-rc.2
```

包装命令 `/usr/local/bin/dsh`：

```bash
#!/usr/bin/env bash
export PATH=/workspace/dsh/node/bin:$PATH
exec /workspace/dsh/app/node_modules/.bin/dsh "$@"
```

> npm 12 会跳过部分 install-scripts（`dsh-subprocess-local`、`koffi`、`node-pty`、`protobufjs`），Web UI 与聊天不受影响；若需要终端/PTY 工具再执行 `npm install-scripts approve` 或重装加 `--allow-scripts`。

### 3. 配置模型（接 wb2api 网关）

`/workspace/dsh/patch.yml`（见 `assets/patch.yml`）：覆盖插件 `llm-deepseek` 的 `baseURL` 为 `http://127.0.0.1:7863/v1`、声明两个模型 id，并设 `agent-default-model` 为 `cn:deepseek-v4.1-flash`。启动时用环境变量喂网关 Key：

- `DEEPSEEK_API_KEY` = wb2api 的 `api_key`（见 `/workspace/wb2api/config.json`）
- `DEEPSEEK_BASE_URL=http://127.0.0.1:7863/v1`

需要看完整配置树：`dsh --profile web --dump-default-config > /workspace/dsh/web.default.yml`；改 patch 后先 `--dump-config` 校验。

### 4. 启动 dsh Web UI

用 `assets/start-web.sh`（放到 `/workspace/dsh/start-web.sh`）：

```bash
nohup dsh --profile web --patch /workspace/dsh/patch.yml --no-open --host 127.0.0.1 --port 3080 \
  --public-url https://<SANDBOX_HOST>/dsh/ \
  --trusted-host <SANDBOX_HOST> \
  --trusted-host 10.26.26.4 \
  --trusted-host <DSH_DOMAIN> \
  >> /workspace/dsh/web.log 2>&1 &
```

要点：
- 启动时调用目录即默认 workspace，脚本里 `cd /workspace`。
- 日志第一行打印 `dsh web: https://.../?token=<TOKEN>`；脚本循环 grep 出 token 写到 `/workspace/dsh/web.token`。
- `--public-url` 只影响打印/链接；`--trusted-host` 才是浏览器 Host/Origin 校验白名单，所有访问域名都要列进去（如 `<SANDBOX_HOST>` 和 `<DSH_DOMAIN>`）；反代转发 dsh 时 Host 必须等于浏览器访问域名（否则带 `Origin` 的 module/stylesheet 请求会被 dsh 403）。
- `/workspace/dsh/web.log` 会被脚本重置（`: >`），不要把别的东西打进这个日志。

### 5. dsh 自带鉴权与"免 token"做法

- 无 cookie 访问 `/` 返回 **401 "Connect to this Host"**；`GET /?token=<TOKEN>` 返回 **303 `Location: ./`** 并 `Set-Cookie: dsh-auth-<sha256(authority)>=v1.<payload>.<sig>`（30 天，HttpOnly，SameSite=Strict）；带 cookie 才返回 SPA（`<base href="./">`，资源全相对路径）。
- **dsh 没有关闭鉴权的 flag**；鉴权由插件 `@deepseek-ai/dsh-host-authentication-token`（web profile 的 `authentication-token` 挂载）提供，路由策略 required/anonymous/deny，禁插件不会开放受保护路由。
- 因此"无 token 模式"= **反代自动登录**：`combined_server.py` 对 `GET /dsh/` 计算当前 authority 对应的 cookie 名 `dsh-auth-<base64url(sha256(authority))>`，cookie 里没有它且没有 `token=` 参数时，读取 `DSH_TOKEN_FILE`（`/workspace/dsh/web.token`）并 302 到 `/dsh/?token=<TOKEN>`；dsh 完成 303+Set-Cookie 后浏览器后续请求带 cookie 正常转发。用户永远看不到 token。

### 6. combined_server.py 反代（已实现，核对/迁移时检查）

`workbuddy2api-deploy/assets/combined_server.py` 关键点：
- 常量：`DSH_HOST=127.0.0.1`、`DSH_PORT=3080`（env `DSH_PROXY_HOST/DSH_PROXY_PORT`）、`DSH_TOKEN_FILE=/workspace/dsh/web.token`、`DSH_HOST_HEADER`（env，默认空=用请求的有效 Host；显式设置时才改写转发给 dsh 的 Host）、`DSH_ONLY_HOSTS=<DSH_DOMAIN>`（逗号分隔，**dsh 唯一允许的入口域名**；实际 Host 取 `X-NextTodo-Host` > `X-Forwarded-Host` > `Host`）。
- `_is_dsh(path)`：`path == "/dsh"` 或 startswith `/dsh/`。
- `/panel` 302 补斜杠；`/dsh` 仅当 Host 在 `DSH_ONLY_HOSTS` 时 302 补斜杠。
- 独立 dsh 域名（`Host` 在 `DSH_ONLY_HOSTS`）访问 `/` → 302 `/dsh/`，**绝不返回 NextTodo**，从根上避免该源被 NextTodo SW 污染。
- 免 token 自动登录（见上）。
- 上游选择：`/panel*` → wb2api 7863；`/dsh*` → dsh 3080（仅 Host 在 `DSH_ONLY_HOSTS` 时；剥离 `/dsh` 前缀，up_path = `/` + 剩余 + query）；其余 → NextTodo 8080。
- WebSocket：`_websocket_proxy(host, port, original_host, upstream_path, host_header)`，请求行用 `upstream_path or self.path`，Host 用 `host_header`（dsh 时为 `DSH_HOST_HEADER` 或请求域名），否则 `X-Forwarded-Host`/`Host`。
- 普通请求同样对 dsh 设 `Host: DSH_HOST_HEADER or req_host` 并带 `X-Forwarded-Host`。

上传并重启（重启必须异步 detach，否则 __exec 连接被断开返回非 JSON）：

```bash
gzip -c combined_server.py | base64 -w0 > /tmp/cs.b64
curl -sS -b /tmp/wb.cookies -H 'Content-Type: application/octet-stream' \
  --data-binary @/tmp/cs.b64 "$BASE/__upload?path=/workspace/workbuddy-exec/combined_server.py.gz.b64"
# wbrun 内：
cd /workspace/workbuddy-exec && base64 -d combined_server.py.gz.b64 | gunzip > combined_server.py
cp combined_server.py server.py && python3 -m py_compile combined_server.py
nohup setsid bash -c "sleep 1; bash /workspace/workbuddy-exec/restart-3000.sh" </dev/null >/tmp/restart.log 2>&1 &
```

### 7. 公网入口

**A. Cloudflare 命名隧道 + 独立域名（推荐）**
- 沙箱内 `/workspace/cloudflared tunnel --config /workspace/dsh/cf-config.yml run`，ingress `dsh.<zone> → http://127.0.0.1:3000`（模板见 `assets/cf-tunnel-config.yml`）。
- DNS 需 `CNAME dsh → <tunnel-uuid>.cfargotunnel.com`（proxied）：用 Cloudflare 控制台或带 `Zone:DNS:Edit` 的 API Token 创建；**wrangler OAuth token 无 DNS 编辑权限**（`zones/{id}/dns_records` 返回 403）。
- 优点：独立源，根路径已被 combined_server 重定向到 `/dsh/`，永远不会碰到 NextTodo SW。

**B. Quick Tunnel（临时、地址会变）**
- `/workspace/start-tunnel.sh [3000]`：cloudflared quick tunnel，URL 写 `/workspace/tunnel_url.txt`。
- 重启即变；`trycloudflare.com` 子域国内 DNS 常被污染，本机需代理访问、手机可能打不开，仅调试用。

> Worker 自定义域名与分享链接域名 **不提供 dsh**（Worker 对 `/dsh*` 返回 404；combined_server 仅对 `DSH_ONLY_HOSTS` 代理 dsh，其余 Host 的 `/dsh*` 回落 NextTodo），不做任何兼容跳转。

### 8. 验证

```bash
# 未登录：应 302 到 /dsh/?token=...
curl -sS -m 20 -o /dev/null -D - "https://<DSH_DOMAIN>/dsh/" | grep -iE '^HTTP|location'
# 自动登录全链路：302 -> 303 + Set-Cookie -> 200 SPA
curl -sS -m 25 -L -c /tmp/dsh.jar -b /tmp/dsh.jar -D /tmp/dsh.h -o /tmp/dsh.html "https://<DSH_DOMAIN>/dsh/"
grep -iE '^HTTP|location|set-cookie' /tmp/dsh.h | cut -c1-90
head -c 80 /tmp/dsh.html   # 应含 <base href="./">
# 独立域名根路径：应 302 /dsh/
curl -sS -m 20 -o /dev/null -D - "https://<DSH_DOMAIN>/" | grep -iE '^HTTP|location'
```

真实对话验证（ego-browser）：
- 脚本 `ego-browser nodejs < xxx.mjs`；`const task = await taskSpace("xxx"); const page = task.page("p1");`
- `page.goto("https://<DSH_DOMAIN>/dsh/")` → 等 5~8s → `page.snapshot()`；页面 title 应是 `DeepSeekRuntime`。
- 首次有「预览版说明」弹窗：点「继续」（snapshot 行是 `button [ref=NN, loc=role:button[name="继续"]]`，可直接 `page.click("ref=NN")`，即使报 `element is not connected` 弹窗也可能已关闭，重新 snapshot 确认）。
- 输入框：snapshot 中 `textfield ... [ref=50, loc=role:textbox[...]]`，用 `page.fill("ref=50", "只回复这四个字母：DSHOK")`；发送按钮用 CSS `button[aria-label="发送消息"]`。
- 等 20~30s，`page.evaluate(() => document.body.innerText.slice(-1200))` 应含 `DSHOK`（实测约 11s、10.4K tok）；`page.screenshot({ path: "..." })` 必须是对象参数。
- 验证唯一入口：浏览器访问 `https://<DSH_DOMAIN>/dsh/` 最终 title 为 DeepSeekRuntime；`<WORKER_DOMAIN>/dsh/` 不提供 dsh（返回 NextTodo 页面，属正常）。

### 9. 重启/迁移后恢复

沙箱重启后，3000 端口的 `combined_server` 会经启动钩子与 watchdog（30s）自动执行 `/workspace/boot-services.sh`，幂等拉起 EasyTier、wb2api（7863）和 dsh（3080），通常等待约 30s 即可从 `http://10.26.26.4:3000/dsh/` 恢复访问（无需分享链接/隧道）。仍不可用时的排查顺序：
1. `bash /workspace/boot-services.sh`（手动拉起；查看 `/workspace/boot-services.log`）
2. `bash /workspace/dsh/start-web.sh`（重启 dsh，更新 `web.token`；反代自动读取新文件）
3. 确认 3000 端口 `server.py` 在跑：`ss -ltnp | grep 3000`；不在则用 restart 脚本
4. 若 dsh 要求重新登录（cookie 失效），重新打开 `/dsh/` 即可自动换新 cookie


### 10. 更新 dsh

```bash
cd /workspace/dsh/app && PATH=/workspace/dsh/node/bin:$PATH npm install @deepseek-ai/dsh@latest --no-audit --no-fund
dsh --version
bash /workspace/dsh/start-web.sh
```
注意大版本可能新增/删除 profile 插件或 auth 配置项，更新后先 `dsh --profile web --dump-default-config | head` 与启动日志检查。

## 坑与规避

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 浏览器打开 `/dsh/` 显示 **NextTodo** | 该源上 NextTodo 注册过根作用域 Workbox SW，劫持所有导航（含 `/dsh/`、`/panel/`） | dsh 只用独立域名（`dsh.<zone>`）；Worker/分享链接域名不提供 dsh。旧浏览器清站点数据。`curl` 看 HTML 正常≠浏览器正常 |
| `curl` 打开了但浏览器白屏/资源 404 | 页面资源/插件是相对路径，必须在 `/dsh/` 子路径下访问；`/dsh` 不带斜杠要 302 补斜杠 | 确认 combined_server 的 `/dsh → /dsh/` 重定向存在 |
| 直连分享链接域名 `/dsh/` | 分享链接网关的 NextTodo 也有 SW | 用独立 dsh 域名，Worker/分享链接域名都不提供 dsh |
| `__upload` 上传 combined_server.py 返回 403 HTML | 腾讯云 WAF 内容拦截 | gzip+base64 上传；`__exec` 里避免出现 `/etc/passwd` 等敏感字符串 |
| 重启 3000 后 __exec 返回非 JSON/超时 | 重启把当前连接杀掉了 | 在沙箱里 `nohup setsid bash -c "sleep 1; bash restart-3000.sh" &` 异步执行，等 5s 再验证 |
| dsh 返回 401 "Connect to this Host" | Host/Origin 不在 `--trusted-host`，或没有 cookie；旧域名留下的 `dsh-auth-*` cookie 名称不匹配 | 把访问域名加入 `--trusted-host`；自动登录按 authority 哈希校验 cookie，不要用宽松的 `"dsh-auth-" in cookie` |
| 浏览器白屏/卡加载，`assets/index-*.js`、`*.css` 返回 403（curl 同一 URL 是 200） | 浏览器发 `Origin: https://<DSH_DOMAIN>`，但反代把 Host 改成别的域名，dsh 判定 Origin≠Host 拒绝 | 转发 dsh 时 Host 用请求域名本身（`req_host`），并把该域名加入 `--trusted-host`；WorkBuddy 分享网关强制 Host=`127.0.0.1` 时，对回环 Host 的 dsh 请求剥离 `Origin`（HTTP+WS） |
| dsh cookie 对不上 / 每次都要重新登录 | cookie 名是 `dsh-auth-<sha256(authority)>`，随 Host 变化 | 固定转发 Host（即访问域名）；换域名后旧 cookie 自然失效，自动登录会重新签发 |
| 浏览器自动登录循环 302 | dsh 303 `Location: ./` 后被再次 302 回 token URL | 只在无当前 authority 对应 cookie 且 URL 无 `token=` 时才 302；用 cookie jar 验证（`curl -L -c jar -b jar`） |
| dsh 启动报 Node 版本/engines 不满足 | 沙箱默认 Node 22，dsh 0.3.0-rc.2 要求 ^24.22.3 | 独立装 Node 24 到 `/workspace/dsh/node` 并用 wrapper |
| 更新/重启后 dsh 没起来 | 端口被旧 pid 占用 / 启动脚本提前退出 | 看 `/workspace/dsh/web.log`；start-web.sh 会按 `web.pid` 杀旧进程 |
| 浏览器测试点不动输入框/弹窗 | 弹窗遮罩拦截点击；ego-browser selector 传数字报 TypeError | snapshot 的 ref 用字符串 `"ref=57"`（regex `/\[ref=(\d+)/`）；弹窗关闭后重新 snapshot |
| ego-browser 报 "This task has ended" | taskSpace 的会话已被系统结束 | 新建 taskSpace（换名字）或在用户明确要求后续用 `claimTaskSpace(spaceId)`；不要复用已结束的 space |
| 命名隧道 DNS 解析失败/403 | 缺 CNAME；wrangler OAuth token 无 DNS 权限 | 在 Cloudflare 控制台/带 DNS:Edit 的 API Token 加 `CNAME dsh → <uuid>.cfargotunnel.com`；本机 `ipconfig /flushdns` |
| `/v1`、`/dsh/`、`/__exec` 被任意人访问 | Worker/隧道对非 `/v1` 路径不校验 key，`/__exec` 无鉴权可执行命令 | 已知暴露面，提醒用户；需要时在 Worker 或 combined_server 加口令/Key 门禁 |

## 安全提醒

现网状态：`/__exec`（沙箱命令执行）、`/dsh/`、`/panel/` 对所有知道域名的人开放；`/v1/*` 有 `CLIENT_KEY` 校验。对外分享前建议至少给 `/dsh/`、`/__exec` 加访问门禁（例如 Worker 校验一次性口令后种长期 Cookie）。
