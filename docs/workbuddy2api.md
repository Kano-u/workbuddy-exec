# WorkBuddy2API 部署记录

## 访问地址

- **分享入口（含 sharecode，首次访问获取 Cookie）**：
  https://<YOUR_SANDBOX_HOST>/?sharecode=<YOUR_SHARE_CODE>
- **管理面板**：
  https://<YOUR_SANDBOX_HOST>/panel/
- **网关 Base URL（OpenAI 兼容）**：
  https://<YOUR_SANDBOX_HOST>/v1
  - 无需填写 Authorization，代理会从沙箱 `config.json` 自动注入 API Key
- **控制接口**：`/__exec`、`/__upload`、`/__download`、`/healthz`（与分享链接共用 Cookie 鉴权）

## 第三方客户端鉴权

WorkBuddy 分享网关在到达沙箱前会校验分享凭据：只带 Base URL 的请求会被网关直接返回 `403 链接不完整`，不会到达 wb2api，因此客户端会提示“检测不到模型/连接失败”。支持以下任一方式：

- 请求头：`X-Share-Code: <YOUR_SHARE_CODE>`（推荐，客户端需支持自定义请求头）
- Query 参数：每个请求 URL 带 `?sharecode=<YOUR_SHARE_CODE>`
- Cookie：`__wb_rsc=<打开分享链接后获得的 Cookie>`（有效期约 30 天）

客户端里的 API Key 可填 `config.json` 中的 `<YOUR_API_KEY>`（或任意非空值，代理会统一注入正确 Key）。模型 ID 请使用 `/v1/models` 返回的完整 ID，例如 `cn:deepseek-v4.1-flash`。

验证命令：

```bash
curl https://<YOUR_SANDBOX_HOST>/v1/models \
  -H "X-Share-Code: <YOUR_SHARE_CODE>"
```

## 不支持自定义请求头的客户端

用本地桥接脚本 `local_bridge.py`（仅 Python 标准库）自动代填 `X-Share-Code`：

```bash
python .agents/skills/workbuddy2api-deploy/assets/local_bridge.py \
  --link "https://<YOUR_SANDBOX_HOST>/?sharecode=<YOUR_SHARE_CODE>"
```

客户端 Base URL 填 `http://127.0.0.1:8787/v1`，API Key 任意非空，无需自定义请求头、无需 Query 或 Cookie。默认只监听本机 `127.0.0.1:8787`，可用 `--port` 修改。已本地验证 `/v1/models` 和流式对话正常。

## 手机客户端（只填链接 + API Key）

已部署 Cloudflare Worker 代理，手机端无需自定义请求头、Cookie、Query、Termux 或 VPN：

- **手机填写的 Base URL**：`https://<YOUR_DOMAIN>/v1`
  - 如果客户端会自动补 `/v1`，填 `https://<YOUR_DOMAIN>`
- **API Key**：`<YOUR_API_KEY>`（即 `config.json` 的 `api_key`）
- 不需要自定义请求头、Cookie 或 Query 参数

已验证：
- 无 Key 请求 `/v1/models` 返回 `401 invalid api key`
- 带 Key 请求 `/v1/models` 返回模型列表
- 流式 `/v1/chat/completions` 正常输出 SSE

说明：
- Worker 名称 `wb2api-worker`，绑定自定义域名 `<YOUR_DOMAIN>`；`*.workers.dev` 域名在国内被 DNS 污染，不能直连
- Worker 自动注入上游 `X-Share-Code: <YOUR_SHARE_CODE>`，并校验客户端 API Key
- 原理、部署/更新命令、wrangler 登录与排障见 Skill：`.agents/skills/cloudflare-worker-gateway/SKILL.md`
- 不再使用沙箱内的 Cloudflare Quick Tunnel（进程已停止）；如临时需要可运行 `bash /workspace/start-tunnel.sh`，但 URL 随机且沙箱重启即变
## 当前部署情况

- 部署位置：WorkBuddy 云端沙箱 `/workspace/wb2api/`
- 版本：`wb2api-panel v2026.12.16.1225`（linux-amd64）
- 本地数据来源：`D:\0\Downloads\wb2api-panel - 复制`
- 已导入 `config.json`、`auths/`、`data/`；共 3 个账号（2 个可用、1 个禁用，禁用账号 `0534c42e…`）
- wb2api 监听：`127.0.0.1:7863`
- 对外端口：3000（`/workspace/workbuddy-exec/server.py`，合并版 workbuddy-exec + wb2api 反向代理）
- 手机端公网入口：Cloudflare Worker 自定义域名 `https://<YOUR_DOMAIN>/v1`（Worker `wb2api-worker`，自动注入 `X-Share-Code` 并校验 API Key；API Key 为 `config.json` 的 `api_key`）
- 更新日期：2026-12-16

## 代理说明

`/workspace/workbuddy-exec/server.py` 由 `combined_server.py` 生成，负责：

1. 保留 workbuddy-exec 控制接口（`/__exec` 等）
2. 根路径 `/` 和 `/panel` 302 跳转到 `/panel/`，保证前端脚本正常加载
3. 其余请求反向代理到 `http://127.0.0.1:7863`
4. 删除请求原有 `Authorization`，从 `/workspace/wb2api/config.json` 读取 `api_key` 并注入

## Cloudflare Worker（手机端公网入口）

- 手机端 Base URL：`https://<YOUR_DOMAIN>/v1`
- Worker 名称：`wb2api-worker`，绑定自定义域名 `<YOUR_DOMAIN>`（`*.workers.dev` 在国内被 DNS 污染，不能直连）
- Worker 源码与配置：`.agents/skills/cloudflare-worker-gateway/`（`src/index.js`、`wrangler.toml`）
- 更新 Worker：修改 `wrangler.toml` 的 `[vars]` 后，在技能目录执行 `npx --yes wrangler@latest deploy`
- 原理、wrangler 登录、OAuth 过期处理、自定义域名与排障见 `.agents/skills/cloudflare-worker-gateway/SKILL.md`
- 公开仓库中敏感值已替换为占位符；本地实际值保存在 `.state/cloudflare-local.md`（`.state/` 已 gitignore，不提交）

## 重新部署

沙箱可能随时被回收。重新部署请使用项目 Skill：

```
.agents/skills/workbuddy2api-deploy/SKILL.md
```

在 Pi 中可直接调用 `/skill:workbuddy2api-deploy`，按文档上传新分享链接与本地数据目录即可恢复。
