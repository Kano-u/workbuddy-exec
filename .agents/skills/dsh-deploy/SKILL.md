---
name: dsh-deploy
description: 在 WorkBuddy 云端沙箱（云电脑）里安装、启动并暴露 DeepSeek harness（DeepSeekRuntime / dsh，npm 包 @deepseek-ai/dsh）：Node 24 独立安装、patch.yml 接现有 wb2api 网关模型、dsh web profile、nginx `/dsh/` 反代与 WebSocket/SSE、edge-helper 免 token 自动登录、`/sw.js` 自毁 Service Worker、WAF 上传规避、直连分享链接验证与排障。当用户要求安装/部署/更新/恢复/迁移 DeepSeek harness 或 dsh、访问 `/dsh/` 却是 NextTodo、或需要重新生成 dsh 访问链接时使用。
---

# 在云电脑（WorkBuddy 沙箱）部署 DeepSeek harness（dsh）

目标：在 WorkBuddy 云端沙箱安装 `@deepseek-ai/dsh`，模型后端复用 wb2api（`127.0.0.1:7863/v1`），由 wb-connect 的 **nginx 3000 端口**暴露 `/dsh/`，通过 WorkBuddy 分享链接**直连**访问（打开即自动登录）。

入口优先级：**直连 `https://<SANDBOX_HOST>/dsh/` > EasyTier `http://10.26.26.4:3000/dsh/` > 隧道/自定义域名（默认禁用、已关闭）**。

本 skill 自带：
- `assets/start-web.sh`：启动 dsh web（写 pid/log，并把 token 写入 `/workspace/dsh/web.token`）
- `assets/patch.yml`：dsh 模型配置补丁（接 wb2api 网关）
- `assets/cf-tunnel-config.yml`：Cloudflare 命名隧道模板（历史参考，默认不使用）

架构与实现：
- 本仓库（wbexec）提供服务配置：`services/routes.d/dsh.conf`、`services/hooks.json`（`cookie-login` 钩子）、`scripts/boot.sh`。
- 通用基础设施工厂在 **wb-connect**（`/workspace/wb-connect`）：nginx 模板、Go `wbexec` 控制面、Go `edge-helper`、`bin/wbstack`。

## 现网部署

| 项 | 值 |
| --- | --- |
| dsh 版本 | `0.3.0-rc.2`（`@deepseek-ai/dsh`，要求 Node ≥ 24.22.3） |
| 安装目录 | `/workspace/dsh/app`；Node 24.24.0 在 `/workspace/dsh/node` |
| 命令包装 | `/usr/local/bin/dsh`：`PATH=/workspace/dsh/node/bin:$PATH exec /workspace/dsh/app/node_modules/.bin/dsh "$@"` |
| 模型后端 | wb2api `http://127.0.0.1:7863/v1`，模型 `cn:deepseek-v4.1-flash`（默认）/ `cn:deepseek-v4-pro`，上下文 1M，maxTokens 128k |
| dsh 监听 | `127.0.0.1:3080`（`--profile web`） |
| 配置/脚本/日志 | `/workspace/dsh/patch.yml`、`/workspace/dsh/start-web.sh`、`/workspace/dsh/web.pid`、`/workspace/dsh/web.log`、`/workspace/dsh/web.token` |
| 访问地址（主入口） | `https://<SANDBOX_HOST>/dsh/`（直连，自动登录）；备用 `http://10.26.26.4:3000/dsh/`（EasyTier） |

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

上传文件：先 gzip+base64 成本地文本，再 `curl -b /tmp/wb.cookies -H 'Content-Type: application/octet-stream' --data-binary @file.b64 "$BASE/__upload?path=/workspace/..."`，然后在沙箱里 `base64 -d file.gz.b64 | gunzip > file`。**直接上传文本/脚本可能被 WAF 403 HTML 拦截**，`.gz.b64` 安全。

### 2. 安装 Node 24 + dsh

沙箱默认 Node 22 太旧，不要切换 nvm 默认版本；在 `/workspace/dsh/node` 装独立 Node：

```bash
cd /workspace/dsh
curl -fsSL -o node.tar.xz https://nodejs.org/dist/v24.24.0/node-v24.24.0-linux-x64.tar.xz
tar -xJf node.tar.xz && rm node.tar.xz && mv node-v24.24.0-linux-x64 node
mkdir -p app && cd app
PATH=/workspace/dsh/node/bin:$PATH npm install @deepseek-ai/dsh@latest --no-audit --no-fund
./node_modules/.bin/dsh --version
```

包装命令 `/usr/local/bin/dsh`：

```bash
#!/usr/bin/env bash
export PATH=/workspace/dsh/node/bin:$PATH
exec /workspace/dsh/app/node_modules/.bin/dsh "$@"
```

> npm 12 会跳过部分 install-scripts（`dsh-subprocess-local`、`koffi`、`node-pty`、`protobufjs`），Web UI 与聊天不受影响；需要终端/PTY 工具时再 `npm install-scripts approve` 或重装加 `--allow-scripts`。

### 3. 配置模型（接 wb2api 网关）

`/workspace/dsh/patch.yml`（见 `assets/patch.yml`）：`llm-deepseek` 的 `baseURL` 为 `http://127.0.0.1:7863/v1`，声明模型 id，`agent-default-model` 为 `cn:deepseek-v4.1-flash`。启动环境变量：

- `DEEPSEEK_API_KEY` = wb2api 的 `api_key`（见 `/workspace/wb2api/config.json`）
- `DEEPSEEK_BASE_URL=http://127.0.0.1:7863/v1`

查看/校验配置：`dsh --profile web --dump-default-config > /workspace/dsh/web.default.yml`；`dsh --profile web --patch /workspace/dsh/patch.yml --dump-config`。

### 4. 启动 dsh Web UI

用 `assets/start-web.sh`（放到 `/workspace/dsh/start-web.sh`）：

```bash
nohup dsh --profile web --patch /workspace/dsh/patch.yml --no-open --host 127.0.0.1 --port 3080 \
  --public-url https://<SANDBOX_HOST>/dsh/ \
  --trusted-host <SANDBOX_HOST> \
  --trusted-host 10.26.26.4 \
  >> /workspace/dsh/web.log 2>&1 &
```

要点：
- 启动时调用目录即默认 workspace，脚本里 `cd /workspace`。
- 日志第一行打印 `dsh web: https://.../?token=<TOKEN>`；脚本循环 grep 出 token 写入 `/workspace/dsh/web.token`。
- `--public-url` 只影响打印/链接；`--trusted-host` 是 Host/Origin 白名单，所有访问域名都要列出（直连的 `<SANDBOX_HOST>`、备用 `10.26.26.4`）。
- `/workspace/dsh/web.log` 会被启动脚本重置，不要把其他日志写进去。

### 5. dsh 自带鉴权与自动登录

- 无 cookie 访问 `/` 返回 **401 "Connect to this Host"**；`GET /?token=<TOKEN>` 返回 **303 `Location: ./`** 并 `Set-Cookie: dsh-auth-<sha256(authority)>=...`（30 天，HttpOnly，SameSite=Strict）；带 cookie 返回 SPA（`<base href="./">`）。
- dsh 没有关闭鉴权的 flag；鉴权由 `@deepseek-ai/dsh-host-authentication-token` 插件提供。
- 自动登录由 nginx `auth_request` + edge-helper 完成：访问 `/dsh/` 时若没有 `dsh-auth-<base64url(sha256(SANDBOX_HOST))>` cookie 且没有 `token=`，edge-helper 读 `/workspace/dsh/web.token` 返回 401 + `X-Login-Location: /dsh/?token=<TOKEN>`，nginx 302 过去；dsh 303 种 cookie 后正常访问。用户看不到 token，token 轮换自动生效。

### 6. nginx 路由与钩子（本仓库配置）

`services/routes.d/dsh.conf`：
- `/_internal/dsh-auth` → edge-helper；`/dsh` 302 `/dsh/`；`/dsh/` `auth_request /_internal/dsh-auth`，401/503 走 `@dsh_login` 或报错。
- `proxy_pass http://@@DSH_HOST@@:@@DSH_PORT@@/`（剥离 `/dsh` 前缀）；`Host`/`X-Forwarded-Host` 设为 `@@SANDBOX_HOST@@`；`X-Forwarded-Proto @@PUBLIC_SCHEME@@`；保留 `Upgrade`/`Connection`；关闭请求/响应缓冲；超时 3600s。

`services/hooks.json`：
```json
{"path":"/_internal/dsh-auth","type":"cookie-login","config":{
  "token_file":"/workspace/dsh/web.token","cookie_prefix":"dsh-auth-",
  "login_path":"/dsh/","token_param":"token",
  "login_header":"X-Login-Location","redirect_status":401,"missing_status":503}}
```

配置渲染与启动由 wb-connect 的 `bin/wbstack` 完成；本仓库 `scripts/bootstrap.sh` 首次写 `/workspace/etc/wb.env` 并构建 Go 二进制，`scripts/boot.sh` 负责拉起 wb2api/dsh 上游与启动/看护栈。

更新配置后：

```bash
python3 /workspace/wb-connect/bin/wbstack --config /workspace/etc/wb.env render
nginx -t -c /workspace/wb-connect/.state/nginx.conf
python3 /workspace/wb-connect/bin/wbstack --config /workspace/etc/wb.env restart
```

### 7. 访问入口（优先级：直连 > EasyTier > 隧道）

**A. 直连 WorkBuddy 分享链接（首选）**
- `https://<SANDBOX_HOST>/dsh/`（`<SANDBOX_HOST>` 如 `afc0df4ffc93bae10.app.workbuddy.host`）。
- 打开即自动登录；分享网关把入站 `Host` 改写成 `127.0.0.1`，nginx 转发时重写为 `<SANDBOX_HOST>` 并关闭缓冲，匹配 `--trusted-host`。
- `/sw.js` 固定返回自销毁 worker，旧 NextTodo Service Worker 会被替换并注销，不再劫持 `/dsh/`。

**B. EasyTier 虚拟网（备用）**
- 虚拟网内访问 `http://10.26.26.4:3000/dsh/`，`--trusted-host 10.26.26.4`，仅直连不可用时使用。

**C. Cloudflare 隧道 + 自定义域名（默认禁用，已关闭）**
- `*.kanou.ccwu.cc`、Worker 自定义域名和命名隧道均已删除；除非用户明确要求且直连/EasyTier 均不可用，不要重建。

### 8. 验证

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

浏览器验证（ego-browser）：
- `page.goto("https://<SANDBOX_HOST>/dsh/")` → 等 5~8s → `page.snapshot()`，title 应为 `DeepSeekRuntime`。
- 首次「预览版说明」弹窗点「继续」；输入框 `page.fill("ref=50", "只回复这四个字母：DSHOK")`，发送按钮 `button[aria-label="发送消息"]`；等 20~30s，`document.body.innerText` 应含 `DSHOK`。
- 先访问过根 NextTodo 后，SW 列表应清空（`navigator.serviceWorker.getRegistrations()` 长度为 0），`/dsh/` 仍正常。

### 9. 重启/迁移后恢复

```bash
# 看护模式（WorkBuddy 发布 3000 端口的启动命令）
bash /workspace/workbuddy-exec/scripts/boot.sh watch
# 查看状态
python3 /workspace/wb-connect/bin/wbstack --config /workspace/etc/wb.env status
```

`boot.sh` 会按需拉起 wb2api（7863）和 dsh（3080），再启动 wb-connect 栈（nginx :3000 + wbexec :3101 + edge-helper :3102）。排查顺序：
1. `bash /workspace/dsh/start-web.sh` 重启 dsh 并刷新 `/workspace/dsh/web.token`；
2. `wbstack status` 看 nginx/wbexec/edge-helper 是否存活；
3. `ss -ltnp | grep -E ':3000|:3080|:7863'`；
4. 若 dsh 要求重新登录，打开 `/dsh/` 自动换新 cookie。

### 10. 更新 dsh

```bash
cd /workspace/dsh/app && PATH=/workspace/dsh/node/bin:$PATH npm install @deepseek-ai/dsh@latest --no-audit --no-fund
dsh --version
bash /workspace/dsh/start-web.sh
```

大版本可能增删 profile 插件或 auth 配置；更新后先 `dsh --profile web --dump-default-config | head` 与启动日志检查。

## 坑与规避

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 浏览器打开 `/dsh/` 显示 NextTodo | 浏览器残留 NextTodo 根作用域 Service Worker 劫持导航 | nginx 对 `/sw.js` 返回自销毁 worker（清缓存+unregister）；强刷或清站点数据后恢复 |
| `curl` 打开了但浏览器白屏/资源 404 | 资源是相对路径，必须在 `/dsh/` 子路径下访问 | 确认 `/dsh` → `/dsh/` 302 存在，页面含 `<base href="./">` |
| 浏览器白屏 / 资源 403，`curl` 正常 | 浏览器 `Origin` 与转发 Host 不一致 | nginx 转发 dsh 时 Host/X-Forwarded-Host 用 `<SANDBOX_HOST>`，且该域名在 `--trusted-host` 中 |
| dsh 返回 401 "Connect to this Host" | Host/Origin 不在 `--trusted-host`，或 cookie 名不匹配 | 加 `--trusted-host`；edge-helper 按 `SANDBOX_HOST` 哈希生成 cookie 名 |
| 自动登录循环 302 | 无条件重定向 | 仅无当前 authority cookie 且 URL 无 `token=` 时由钩子返回登录跳转 |
| dsh 启动报 Node engines 不满足 | 沙箱默认 Node 22 | 独立装 Node 24 + wrapper，不改 nvm 默认 |
| `__upload` 返回 403 HTML | 腾讯云 WAF 内容拦截 | gzip+base64 上传；`__exec` 里避免敏感字符串 |
| 重启 3000 后 `__exec` 非 JSON/超时 | 重启杀掉当前连接 | 用 `wbstack restart` 异步执行，等 5s 再验证 |
| 更新/重启后 dsh 没起来 | 端口被旧 pid 占用 / 启动脚本提前退出 | 看 `/workspace/dsh/web.log`；`start-web.sh` 按 `web.pid` 杀旧进程 |
| 浏览器测试点不动输入框/弹窗 | 弹窗遮罩拦截点击；ref 需字符串 | snapshot 的 ref 用 `"ref=57"`；弹窗关闭后重新 snapshot |
| 命名隧道 DNS 解析失败/403 | 历史入口已关闭 | 不要重建；改用直连或 EasyTier |

## 安全提醒

- 分享链接 = 沙箱访问权限；不要公开分享。
- `/dsh/` 打开即自动登录；`/__exec` 可执行 shell 命令（默认依赖 WorkBuddy 网关鉴权，可配 `WB_EXEC_TOKEN`）。
- `/v1/*` 由 nginx 注入本地 wb2api `api_key` 并覆盖客户端 `Authorization`。
