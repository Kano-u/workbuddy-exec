# magpie（yetone/magpie）本地 LLM 网关

在 WorkBuddy 云端沙箱安装 headless 版 magpie（`magpie-cli-linux-amd64`，来自 GitHub
`yetone/magpie-releases`），把云端的 wb2api（WorkBuddy2API，`127.0.0.1:7863/v1`）
注册为自定义 provider `workbuddy2api`。magpie 监听本地回环 `127.0.0.1:3425`，再由
wb-connect nginx 的 `/magpie/*` 路由经分享网关对外提供 API（`https://<SANDBOX_HOST>/magpie/v1`）。

## 目录与文件

- `/workspace/magpie/magpie`：magpie CLI 二进制（v0.1.7338，linux-amd64，约 120 MB）
- `/workspace/magpie/config/magpie/`：配置（`XDG_CONFIG_HOME`），其中
  `providers.json` 含 wb2api API key（0600，仅云端）
- `/workspace/magpie/cache/magpie/`：模型列表缓存（`XDG_CACHE_HOME`）
- `/workspace/magpie/home/`：magpie 子进程 `HOME`
- `/workspace/magpie/run/serve.log`、`run/magpie.pid`：日志与 PID
- `/workspace/etc/magpie.env`：`MAGPIE_APP_DIR` / `MAGPIE_BIND` / `MAGPIE_PORT`
- `services/magpie/start.sh`：由 `scripts/boot.sh`（watch 循环）拉起；端口已监听则跳过

## Provider 配置

自定义 OpenAI-compatible provider：

- `id` / `name`：`workbuddy2api`
- `chat`：`http://127.0.0.1:7863/v1`（wb2api，同沙箱回环）
- `key`：读取 `/workspace/wb2api/config.json` 的 `api_key`（不写入本仓库；
  首次缺少 `providers.json` 时由 `start.sh` 自动 seed）
- `models`：wb2api `/v1/models` 返回的 62 个模型全部显式暴露为
  `workbuddy2api/<model>`（如 `workbuddy2api/cn:deepseek-v4.1-flash`、
  `workbuddy2api/global:gpt-6-astra`）；provider 每 6h 自动刷新模型列表

手动调整模型暴露（在沙箱内）：

```bash
export XDG_CONFIG_HOME=/workspace/magpie/config XDG_CACHE_HOME=/workspace/magpie/cache \
  HOME=/workspace/magpie/home MAGPIE_NO_ACCOUNTS=1 DO_NOT_TRACK=1
/workspace/magpie/magpie provider models workbuddy2api +global:deepseek-v4.1-flash
/workspace/magpie/magpie providers
/workspace/magpie/magpie models
```

## 公网 API 与 magpie web（经 WorkBuddy 分享网关）

路由 `services/routes.d/magpie.conf`（需要 `wb.env` 中的 `MAGPIE_HOST=127.0.0.1`、
`MAGPIE_PORT=3425`、`MAGPIE_WEB_PORT=3430`、`MAGPIE_WEB_KEY=<16+ 字符 key>`，
后两者仅云端、不入库）：

- `/magpie/v1`、`/magpie/v1/*`（及 `/magpie/v1beta/*`）剥离 `/magpie` 前缀反代到
  网关 `127.0.0.1:3425`，SSE/WebSocket 不缓冲、3600s 超时、128m 请求体
- `/magpie/` 剥离 `/magpie` 前缀反代到 magpie web `127.0.0.1:3430`（页面与 `api/`
  均为相对 URL，原生支持子路径）；nginx 无条件注入
  `Cookie "magpie_web_3430=<MAGPIE_WEB_KEY>"` 并把上游 `Location: /` 改写回
  `/magpie/`，所以经分享网关打开 `/magpie/` 即自动登录，无需输入 key
- magpie 以 `MAGPIE_TRUST_PROXY=1` 运行（nginx 带 X-Forwarded-* 转发时仍视为本机请求，
  无需 magpie gateway key）；`MAGPIE_PUBLIC_URL=https://<SANDBOX_HOST>/magpie`、
  `MAGPIE_WEB_URL=https://<SANDBOX_HOST>/magpie/` 供页面显示正确地址

- **magpie web**：`https://<SANDBOX_HOST>/magpie/`（Homepage 的 magpie 卡片跳转到这里；
  需要分享网关凭据，浏览器已有 `__wb_rsc` Cookie 时直接打开）
- **Gateway API**：`https://<SANDBOX_HOST>/magpie/v1`

外部 API 客户端配置：

- Base URL：`https://<SANDBOX_HOST>/magpie/v1`
- 分享网关凭据：请求头 `X-Share-Code: <sharecode>`（或使用支持 Cookie 的
  `__wb_rsc`，参见 wb-connect `assets/local_bridge.py`）
- API Key：任意非空值（例如 `magpie`；经分享网关时客户端 `Authorization` 会被改写，
  magpie 回环侧不校验具体值）

```bash
BASE="https://<Sandbox>.app.workbuddy.host"
SHARE="<sharecode>"
curl -sS -H "X-Share-Code: $SHARE" "$BASE/magpie/v1/models"

curl -sS -H "X-Share-Code: $SHARE" -H 'Authorization: Bearer magpie' \
  -H 'Content-Type: application/json' \
  -d '{"model":"workbuddy2api/cn:deepseek-v4.1-flash","messages":[{"role":"user","content":"你好"}]}' \
  "$BASE/magpie/v1/chat/completions"
```

EasyTier 内网同样可走 `http://10.26.26.4:3000/magpie/v1`。

## 使用（沙箱本机回环）

网关仅监听回环 `127.0.0.1:3425`，本地调用无需真实 key（任何非空值即可）：

```bash
# OpenAI Chat
curl -sS http://127.0.0.1:3425/v1/chat/completions \
  -H 'Authorization: Bearer magpie' -H 'Content-Type: application/json' \
  -d '{"model":"workbuddy2api/cn:deepseek-v4.1-flash","messages":[{"role":"user","content":"你好"}]}'

# OpenAI Responses: http://127.0.0.1:3425/v1/responses
# Anthropic Messages: http://127.0.0.1:3425/v1/messages（ANTHROPIC_BASE_URL=http://127.0.0.1:3425，key=magpie）
# 模型列表: GET http://127.0.0.1:3425/v1/models
```

给 agent / 客户端接入时把 base URL 指向 `http://127.0.0.1:3425/v1`，模型名用
`workbuddy2api/<wb2api-model-id>`。magpie 不做公网暴露，也未接入分享网关路由；
若以后要公开访问，再按仓库惯例让 nginx 反代并处理鉴权/Authorization 被覆盖的问题。

## 安装与升级

本机（Windows，带代理）下载 release 二进制并上传：

```bash
gh release download -R yetone/magpie-releases -p magpie-cli-linux-amd64 -D . --clobber
```

上传后在云端解压到 `/workspace/magpie/magpie`（`chmod 755`），重启：
`pkill -f '/workspace/magpie/magpie serve'; bash /workspace/workbuddy-exec/services/magpie/start.sh`。

## 验证

- 进程：`pgrep -af '/workspace/magpie/magpie serve'`，端口 `127.0.0.1:3425`
- `GET /v1/models` 返回 62 个 `workbuddy2api/...` 模型
- `POST /v1/chat/completions` 模型 `workbuddy2api/cn:deepseek-v4.1-flash` 返回正常补全
  （实测返回「你好」）；上游 wb2api `/v1/chat/completions` 日志对应出现该请求
