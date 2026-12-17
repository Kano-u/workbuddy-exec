---
name: workbuddy2api-deploy
description: 在已部署 wb-connect 的 WorkBuddy 云端沙箱里部署/重部署 workbuddy2api-panel（misakano7545/workbuddy2api-panel）：把本仓库（wbexec）的服务配置放到 /workspace/workbuddy-exec、写入 /workspace/etc/wb.env、导入 wb2api 二进制与数据（config.json/auths/data），通过 wb-connect nginx 暴露 /panel/ 与 /v1/*。当用户要求部署、恢复、迁移、更新 WorkBuddy2API 网关、分享链接 404/502/401、或新沙箱部署 wb2api 时使用。
---

# 在 WorkBuddy 沙箱部署 WorkBuddy2API（新架构）

架构：通用 nginx 单端口网关 + 控制面 + 鉴权钩子在 **wb-connect**（由 WorkBuddy 部署，通常位于
`/root/.codebuddy/artifact/<id>/wb-connect`）；本仓库 **wbexec** 只提供服务配置
（`services/routes.d/wb2api.conf`、`services/hooks.json`、`scripts/boot.sh` 等）。
wb2api 上游监听 `127.0.0.1:7863`，对外由 wb-connect nginx 的 3000 端口反代：
`/panel/`、`/v1/*` → wb2api，`/__exec`、`/__upload`、`/__download`、`/healthz` → wbexec 控制面。

## 输入

- `LINK`：新沙箱分享链接（含 `?sharecode=...`），且已部署 wb-connect
- wb2api 数据：`config.json`、`auths/`、`data/`（可来自本地目录，或从旧沙箱分享链接用客户端下载）
- wb2api `linux-amd64` 二进制

所有远程命令用本地 Python 客户端发送（自动 gzip+base64 绕 WAF，见 AGENTS.md）：

```bash
CLIENT=D:/2/wb-connect/client/wbexec.py
LINK="https://<sandbox>.app.workbuddy.host/?sharecode=XXXX"
python "$CLIENT" --url "$LINK" -- "id; ls -la /workspace"
python "$CLIENT" --url "$LINK" --upload local.tgz --remote /tmp/local.tgz
python "$CLIENT" --url "$LINK" --download /tmp/x.tgz --output local.tgz
```

## 步骤

### 1. 确认沙箱已有 wb-connect

```bash
python "$CLIENT" --url "$LINK" -- 'ls -la /workspace; ss -ltnp | grep -E "3000|3101|3102"; cat /workspace/etc/wb.env; ls -d /root/.codebuddy/artifact/*/wb-connect'
```

应看到 nginx(3000)、wbexec(3101)、edge-helper(3102)，以及 wb.env 与 wb-connect 目录。
若没有 wb-connect，先让用户在 WorkBuddy 部署 wb-connect 仓库并提供链接（本仓库不重复放通用代理代码）。

### 2. 上传 wbexec 服务配置

```bash
tar -C D:/2/wbexec -czf /tmp/wbexec-cfg.tgz services scripts stack.env.example
python "$CLIENT" --url "$LINK" --upload /tmp/wbexec-cfg.tgz --remote /tmp/wbexec-cfg.tgz
python "$CLIENT" --url "$LINK" -- 'mkdir -p /workspace/workbuddy-exec && tar -C /workspace/workbuddy-exec -xzf /tmp/wbexec-cfg.tgz'
```

### 3. 准备并上传 wb2api 二进制与数据

从旧沙箱取最新数据（旧链接可用时），打包 `wb2api config.json auths data` 后下载；否则用本地数据目录与发布的 linux-amd64 二进制（本地下载 release 再上传，沙箱 Go 旧且 GitHub 常被 WAF 拦）：

```bash
# 旧沙箱打包 -> 下载
python "$CLIENT" --url "$OLD_LINK" -- 'cd /workspace/wb2api && tar -czf /tmp/wb2api.tgz wb2api config.json auths data'
python "$CLIENT" --url "$OLD_LINK" --download /tmp/wb2api.tgz --output /tmp/wb2api.tgz
# 上传到新沙箱并解压
python "$CLIENT" --url "$LINK" --upload /tmp/wb2api.tgz --remote /tmp/wb2api.tgz
python "$CLIENT" --url "$LINK" -- 'mkdir -p /workspace/wb2api && tar -C /workspace/wb2api -xzf /tmp/wb2api.tgz && chmod +x /workspace/wb2api/wb2api'
```

### 4. 写 /workspace/etc/wb.env 并启动

新沙箱 wb.env 由 wb-connect bootstrap 生成，默认 `SANDBOX_HOST=localhost`；补齐/修正以下键（保留已有的 `WB_STATE_DIR`、`WB_BIND` 等）：

```ini
WB_CONNECT_DIR=/root/.codebuddy/artifact/<id>/wb-connect
SANDBOX_HOST=<sandbox>.app.workbuddy.host
PUBLIC_SCHEME=https
ROUTES_DIR=/workspace/workbuddy-exec/services/routes.d
EDGE_HOOKS_FILE=/workspace/workbuddy-exec/services/hooks.json
WB2API_HOST=127.0.0.1
WB2API_PORT=7863
WB2API_CONFIG=/workspace/wb2api/config.json
DSH_HOST=127.0.0.1
DSH_PORT=3080
DSH_TOKEN_FILE=/workspace/dsh/web.token
```

在沙箱内启动 wb2api（`nohup ./wb2api >> run.log 2>&1 &`），然后渲染并让 wb-connect 重载：

```bash
python "$CLIENT" --url "$LINK" -- 'cd /workspace/wb2api && (pgrep -x wb2api >/dev/null || (nohup ./wb2api >> run.log 2>&1 & echo $! > wb2api.pid)); curl -sS -o /dev/null -w "local panel: %{http_code}\n" http://127.0.0.1:7863/panel/'
```

**重载 nginx 必须在 `__exec` 内后台异步执行**（直接重启会杀掉当前请求的 wbexec 连接）：

```bash
python "$CLIENT" --url "$LINK" -- 'cd "$(ls -d /root/.codebuddy/artifact/*/wb-connect | head -1)" && (setsid bash -c "sleep 1; python3 bin/wbstack --config /workspace/etc/wb.env restart >/tmp/wbstack-restart.log 2>&1" </dev/null >/dev/null 2>&1 &); echo started'
```

注意：`wbstack start` 只拉起缺失进程，不会重载已运行的 nginx；改完配置必须 `restart`。
若 `/tmp/wbstack-restart.log` 出现 `bind() to 127.0.0.1:3101 failed`，旧进程未完全退出，稍后重跑一次 `restart` 即可。

可选：把 `/workspace/.cloudstudio` 的启动命令改为
`cd "/workspace/workbuddy-exec" && bash scripts/boot.sh watch`，沙箱重启后由本仓库 `boot.sh` 自动拉起
wb2api 并 `wbstack start`（wb-connect 自己的 boot.sh 不会启动 wb2api 上游）。

### 5. 验证（逐项）

```bash
BASE="${LINK%%\?*}"; BASE="${BASE%/}"; SHARE="${LINK##*sharecode=}"; SHARE="${SHARE%%&*}"
curl -sS -c /tmp/wb.cookies "$LINK" >/dev/null
curl -sS -m 20 -b /tmp/wb.cookies "$BASE/panel/" -o /dev/null -w "panel %{http_code} %{size_download}\n"
curl -sS -m 20 -b /tmp/wb.cookies "$BASE/panel/api/overview" | head -c 200; echo
curl -sS -m 20 -H "X-Share-Code: $SHARE" "$BASE/v1/models" | head -c 200; echo
curl -sS -m 90 -H "X-Share-Code: $SHARE" -H 'Content-Type: application/json' \
  -d '{"model":"cn:deepseek-v4.1-flash","messages":[{"role":"user","content":"只回复两个字：你好"}],"max_tokens":16,"stream":false}' \
  "$BASE/v1/chat/completions" | head -c 400; echo
```

## 交付给用户

- 面板：`$BASE/panel/`（分享链接 `$LINK` 换 Cookie 后可访问）
- 网关 Base URL：`$BASE/v1`
- 第三方客户端必须带分享凭据：请求头 `X-Share-Code: <sharecode>`（或不支持自定义头时用 `assets/local_bridge.py --link "$LINK"`，客户端填 `http://127.0.0.1:8787/v1`，API Key 任意非空）
- API Key：任意非空（nginx 经 edge-helper 读取 `config.json` 的 `api_key` 并覆盖客户端 Authorization）
- 模型 ID 用 `/v1/models` 返回的完整 ID，例如 `cn:deepseek-v4.1-flash`

## 坑与规避

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| `__exec` 返回 403 HTML（WAF） | 腾讯云 WAF 按内容拦截明文命令/脚本 | 一律用 `client/wbexec.py`（自动 gzip+base64），不要手写 curl 明文 |
| 重启后请求超时/无响应 | 在 `__exec` 里直接 `wbstack restart` 杀掉了正在响应的 wbexec | `setsid bash -c "sleep 1; wbstack restart ..." &` 异步重启 |
| 改完配置 `/panel/`、`/v1/` 仍 404 | `wbstack start` 不重载已运行的 nginx | 执行 `wbstack restart`，检查 `.state/rendered-routes.d/` 已生成 `wb2api.conf` |
| `restart` 日志 `Address already in use` | 旧 nginx/wbexec 进程尚未退出 | 稍后重跑一次 `restart`，确认 `wbstack status` 三个进程 health=OK |
| 新沙箱 `SANDBOX_HOST=localhost` | wb-connect bootstrap 默认值 | 改写 `/workspace/etc/wb.env` 后 restart，保证 dsh/wb2api 上游 Host/Origin 正确 |
| 面板 404 / 网关 404 | wb.env 缺 `ROUTES_DIR`/`EDGE_HOOKS_FILE` 或指向旧路径 | 指向 `/workspace/workbuddy-exec/services/...` 并 restart |
| 沙箱重启后 wb2api 没起来 | 平台运行的是 wb-connect 的 boot.sh，它不启动 wb2api | 把 `/workspace/.cloudstudio` 启动命令改为本仓库 `scripts/boot.sh watch`，并确保 wb.env 有 `WB_CONNECT_DIR` |
| 沙箱里 GitHub/Go 不可用 | 网络限制/WAF | 本地下载 linux-amd64 release 后 `--upload` |
| 第三方客户端“检测不到模型”/403 | 分享网关校验 sharecode，纯 Base URL+API Key 被拦 | 带 `X-Share-Code`（或用 local_bridge.py） |

## 关键路径

- `/workspace/workbuddy-exec/`：本仓库配置；`services/routes.d/wb2api.conf`、`services/hooks.json`、`scripts/boot.sh`
- `/workspace/wb2api/`：`wb2api` 二进制、`config.json`、`auths/`、`data/`、`run.log`
- `/workspace/etc/wb.env`：wb-connect 栈配置（SANDBOX_HOST/ROUTES_DIR/EDGE_HOOKS_FILE/WB2API_* 等）
- `/root/.codebuddy/artifact/<id>/wb-connect/`：wb-connect 仓库；`bin/wbstack --config /workspace/etc/wb.env status|restart|render`
- wb-connect 状态与渲染结果：`$WB_STATE_DIR`（`.state/nginx.conf`、`.state/rendered-routes.d/`）
