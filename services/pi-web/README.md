# Pi Web（pi coding agent 的 Web UI，Kano-u/pi-web 分支 `kano`）

- 来源：<https://github.com/Kano-u/pi-web>（上游 `agegr/pi-web`，fork 分支 `kano`，当前同步 v0.24.1）
- 入口：`https://<SANDBOX_HOST>/pi/`（分享链接需带 `?sharecode=...`，或已持有 `__wb_rsc` Cookie）
- 上游服务：Node 22（`/root/.nvm/versions/node/v22.22.3/bin/node`），`127.0.0.1:30141`
- 应用目录：`/workspace/pi-web/app`（源码 + `node_modules` + `.next` 构建产物）
- 数据：`/workspace/pi-web/agent`（`PI_CODING_AGENT_DIR`，pi 的模型/会话/技能等）、`/workspace/pi-web/home`（`HOME`，新会话默认目录 `~/pi-cwd`）
- 环境：`/workspace/etc/pi-web.env`（`PI_WEB_APP_DIR`、`PI_WEB_PORT=30141`、`PI_WEB_HOST=127.0.0.1`、`PI_WEB_BASE_PATH=/pi`、`PI_CODING_AGENT_DIR`、`PI_WEB_HOME`）
- 路由：`services/routes.d/pi-web.conf` — `/pi` → 302 `/pi/`，`/pi/*` 保留前缀反代（Next.js `basePath=/pi`），WebSocket/SSE 长连接不缓冲
- 拉起：`services/pi-web/start.sh`（`boot.sh` 看护）；构建/更新：`services/pi-web/build.sh`
- 登录：不设 `PI_WEB_PASSWORD`（与 Glances/Desktop 一致，靠分享网关的 sharecode 鉴权；且工作台网关会用自己的 Bearer 覆盖客户端 `Authorization`，Basic Auth 无法透传）

## 模型（WorkBuddy / wb2api）

- `services/pi-web/models.json`（首次启动 seed 到 `/workspace/pi-web/agent/models.json`，不覆盖已有编辑）配置自定义 provider：
  - `providers.workbuddy`：`name: WorkBuddy`，`baseUrl: http://127.0.0.1:7863/v1`（沙箱本机 wb2api），`api: openai-completions`
  - `apiKey`: `!python3 -c "import json; print(json.load(open('/workspace/wb2api/config.json'))['api_key'])"`（命令值，请求时解析，凭据不落入 models.json / 仓库；pi 进程内缓存）
  - `models`: 由 wb2api `/v1/models` 生成的全部 23 个支持工具调用的聊天模型（`cn:deepseek-v4.1-flash`、`cn:balanced-model`、`cn:fast-model`、`cn:deep-model`、`cn:glm-*`、`cn:kimi-*`、`cn:minimax-*`、`cn:qwen4-max`、`cn:hy4*` 等），带 `contextWindow` / `maxTokens` / `reasoning` / `input: ["text","image"]`，`cost` 为 0（WorkBuddy 按 credits 计费，非 USD）
- `services/pi-web/settings.json`（seed 到 `/workspace/pi-web/agent/settings.json`）：`defaultProvider=workbuddy`、`defaultModel=cn:deepseek-v4.1-flash`；`defaultThinkingLevel` 用 pi 默认 `medium`
- 在 Pi Web 里可随时「设置 → 模型」查看/切换 WorkBuddy 模型；新增 wb2api 模型时改云端 `/workspace/pi-web/agent/models.json` 并重新生成模板

## 子路径适配（fork 补丁：`PI_WEB_BASE_PATH`）

补丁已导出到 `services/pi-web/pi-web-basepath.patch`（相对 fork `kano` 分支 v0.24.1；在新 checkout 上 `git apply` 即可复现）。

上游只支持根路径部署，fork 增加了 `PI_WEB_BASE_PATH`（如 `/pi`）：

- `next.config.ts`：读取 `PI_WEB_BASE_PATH`（构建时与运行时都要一致），设置 Next.js `basePath` 与 `NEXT_PUBLIC_BASE_PATH`。
- `lib/base-path.ts`：`BASE_PATH` / `withBasePath()` / `stripBasePath()`。
- `app/layout.tsx`：`<head>` 注入前缀 shim，在客户端脚本运行前包装 `fetch`、`EventSource`、`XMLHttpRequest.open`（及 `Request` URL），把根相对路径（`/api/...`）补上 `/pi`；Next 自己的路由/静态资源由 `basePath` 处理。
- `proxy.ts`：按去掉 `BASE_PATH` 后的路径判断登录/API，重定向目标与 `next` 参数带前缀；matcher 用正则同时匹配带前缀与不带前缀的页面/API，跳过 `/_next/static`、图标、manifest、`sw.js`、`offline.html`。
- `lib/request-security.ts`、`lib/html-preview.ts`、`lib/html-preview-pick-client.ts`、`lib/file-links.ts`：比较路径前先 `stripBasePath`；HTML 预览 URL 返回带前缀路径。
- `app/manifest.webmanifest/route.ts`、`app/layout.tsx`、`components/PwaRegistration.tsx`、`public/sw.js`：manifest 的 `id`/`start_url`/`scope`/icons、Service Worker 注册与 scope、SW 内缓存/导航/通知 URL 全部按部署前缀生成（SW 从自身 `registration.scope` 推导前缀）。
- 其余浏览器直接发起的 URL：`hooks/useFileWatch.ts` 的 `getFileApiUrl`、`components/MarkdownBody.tsx` 媒体 src、`components/FileExplorer.tsx` 下载链接、`components/AppShell.tsx` 导出 `window.open`、`components/ProviderIcon.tsx`、`components/FileIcons.tsx`、`lib/favicon-badge.ts`、`lib/file-upload-client.ts`、`app/login/page.tsx`、`components/SettingsPanel.tsx` 登出跳转、`components/ChatWindow.tsx` logo 等均使用 `withBasePath()`。
- **Next router 防重复前缀（2026-12-24 修复 `/pi` → `/pi/pi`）**：`next/navigation` 的 `router.replace()` 会自动补 `basePath`，所以传给它的地址必须是去掉前缀后的路径。`components/AppShell.tsx`（3 处 `window.location.pathname`）与 `lib/forget-requested-cwd.ts` 改为 `stripBasePath(window.location.pathname)`；否则访问 `/pi` 后一旦同步地址（恢复上次会话/切换项目/侧栏参数），就会跳到 `/pi/pi` 404。相对地址（`?session=...`、`?cwd=...`）本身不受影响。

## 验证记录（2026-12-24）

- 构建：`PI_WEB_BASE_PATH=/pi npm run build`（Node 22.22.3，沙箱内构建，`node_modules` 约 906 MB，编译 + TypeScript 检查通过）
- `node bin/pi-web.js --port 30141 --hostname 127.0.0.1 --no-open` 监听 `127.0.0.1:30141`；`/pi` 200、`/pi/` 308→`/pi`、`/` 404
- 回环 nginx（3000）：`/pi` 200、`/pi/api/sessions` 200、`/pi/manifest.webmanifest` 200（`id`/`start_url`/`scope` 均为 `/pi/`，icons 为 `/pi/icons/...`）、`/pi/sw.js` 200、`/pi/icons/icon-192.png` 200
- 公网分享链接（Cookie `__wb_rsc`）：`/pi` 200、`/pi/` 308→`https://<host>/pi`、API `/pi/api/web-auth` `{"enabled":false,"authenticated":true}`、`/pi/api/home`、`/pi/api/default-project`、`/pi/api/agent/running`、`/pi/api/app-update` 均 200；带 `Origin`/`Sec-Fetch-Site: same-origin` 的 POST `/pi/api/cwd/validate` 200
- 浏览器（ego-browser）：打开 `/pi/?sharecode=...` 完成 hydration，页面中文界面正常；客户端 `window.fetch` 为 shim；欢迎页 → 新手项目（starter）加载 `/pi/api/starter-project`、`/pi/api/files/...?type=list`、`/pi/api/git/status`、`/pi/api/models`、`/pi/api/project-trust` 全部 200；打开工作区终端成功（xterm 显示 `cubebox-#` 提示符，`/pi/api/terminal` SSE 正常）
- 进程：`bin/pi-web.js` launcher 约 50 MB RSS；启动脚本幂等；`wbstack status` 健康，`services.json` 已登记 Pi Web
- 测试（沙箱上 `npm test`）：4483 通过；修改涉及的 133 个定向测试全通过（`lib/file-links*`、`lib/markdown`、`app/manifest`、`components/SettingsPanel`、`lib/html-preview*`、`lib/request-security`、`lib/favicon-badge`、`lib/file-upload-client`）；整包剩余失败均为云端瘦身部署/环境原因（未上传 `demo/`、`docs/`、`e2e/` 导致 2 项找不到文件，root 下只读目录测试 1 项，npm 镜像 404 测试 1 项），与子路径补丁无关
- 待办公网/浏览器的 HTML 预览与文件下载可后续随会话再验；核心页面/API/终端已通
