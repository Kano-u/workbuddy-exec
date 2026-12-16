# workbuddy-exec

给 Agent 一个 WorkBuddy 分享链接，就能在云端沙箱执行 shell 命令。

- 零外部依赖：Python 3 标准库
- 不需要 SSH、私钥、ttyd、Nginx、wstunnel
- 返回结构化 JSON：`stdout`、`stderr`、`exit_code`、`timed_out`
- 利用 WorkBuddy 分享链接网关做访问控制；Agent 只需要 `curl`（或自带的 `wbexec.py`）

## 原理

WorkBuddy 的分享链接网关会校验 `?sharecode=...` 并颁发 `__wb_rsc` Cookie，然后把请求转发到沙箱的 3000 端口。`workbuddy-exec` 在这 3000 端口运行一个极简 HTTP 服务：

```text
Agent / wbexec.py
        │  GET $LINK → __wb_rsc Cookie
        │  POST /__exec {"cmd": "..."}
        ▼
WorkBuddy 分享链接网关（鉴权）
        ▼
sandbox :3000  workbuddy-exec → bash -lc "<cmd>"
```

## 部署

在 WorkBuddy 云端沙箱（或任意有 Python 3 的 Linux 机器）里：

```bash
git clone https://github.com/Kano-u/workbuddy-exec.git /workspace/workbuddy-exec
cd /workspace/workbuddy-exec
bash deploy.sh
```

`deploy.sh` 会：

1. 停掉旧的 `workbuddy-exec`；
2. 释放 3000 端口（自动停掉 WorkBuddy 预览自带的 `ttyd` / `nginx` / `wstunnel`）；
3. 后台启动 `server.py`，PID 和日志放在 `.state/`；
4. 对 `127.0.0.1:3000/healthz` 做健康检查。

然后让 WorkBuddy 发布/分享 3000 端口，把得到的分享链接发给 Agent。把本仓库的 `AGENT.md` 内容一起给它，或直接告诉它：

```bash
LINK="https://<sandbox>.app.workbuddy.host/?sharecode=XXXX"
BASE="${LINK%%\?*}"; BASE="${BASE%/}"
curl -sS -c /tmp/wb.cookies "$LINK" >/dev/null
curl -sS -b /tmp/wb.cookies -H 'Content-Type: application/json' \
  -d '{"cmd":"uname -a && ls -la /workspace"}' "$BASE/__exec"
```

## 本地客户端（可选）

需要本地有 Python 3；只需要分享链接，不需要额外密钥：

```bash
python client/wbexec.py --url "$LINK" -- "uname -a && ls -la /workspace"
python client/wbexec.py --url "$LINK" --cwd /workspace --timeout 60 --json -- "ls -la"
python client/wbexec.py --url "$LINK" --env FOO=bar -- 'echo "$FOO"'
python client/wbexec.py --url "$LINK" --upload ./local.bin --remote /workspace/local.bin
python client/wbexec.py --url "$LINK" --download /workspace/local.bin --output ./local.bin
```

退出码等于远程命令的退出码；`--json` 输出完整响应 JSON。也可以用环境变量 `WB_SHARE_URL` 代替 `--url`。

## HTTP API

### `GET /`、`GET /healthz`

返回服务状态 JSON。

### `POST /__exec`（别名 `POST /exec`）

请求体：

```json
{
  "cmd": "ls -la /workspace",
  "cwd": "/workspace",
  "timeout": 120,
  "env": {"FOO": "bar"}
}
```

- `cmd`：必填，非空字符串；通过 `bash -lc` 执行。
- `cwd`：可选，默认 `/workspace`；相对路径基于默认目录解析。
- `timeout`：可选，默认 120 秒，最大 600 秒。
- `env`：可选，追加的环境变量。

响应（命令执行完成即 HTTP 200，即使退出码非零）：

```json
{
  "ok": true,
  "exit_code": 0,
  "stdout": "...",
  "stderr": "",
  "timed_out": false,
  "truncated": {"stdout": false, "stderr": false},
  "cwd": "/workspace",
  "duration_ms": 12
}
```

错误请求返回 4xx 和 `{"ok": false, "error": "..."}`；超时返回 `timed_out: true`、`exit_code: 124`；每路输出默认最多返回 256 KiB。

### `POST /__upload`（别名 `POST /upload`）

上传单个文件。请求体是文件的原始字节（`Content-Type: application/octet-stream`），远程路径通过查询参数 `path` 指定：

```bash
curl -sS -b /tmp/wb.cookies -H 'Content-Type: application/octet-stream' \
  --data-binary @local.bin \
  "$BASE/__upload?path=/workspace/local.bin"
```

- `path`：必填；相对路径基于默认工作目录解析；父目录不存在会自动创建。
- 请求必须带 `Content-Length`；超过 `WB_MAX_UPLOAD`（默认 64 MiB）返回 413。
- 先写入同目录临时文件，完成后原子替换，失败不会破坏目标文件。
- 响应：`{"ok": true, "path": "...", "size": 123, "duration_ms": 5}`。

### `GET /__download`（别名 `GET /download`）

下载单个文件，响应体是文件原始字节：

```bash
curl -sS -b /tmp/wb.cookies -o local.bin \
  "$BASE/__download?path=/workspace/local.bin"
```

- `path`：必填；相对路径基于默认工作目录解析。
- 支持 `HEAD`（返回 `Content-Length`）；响应带 `Content-Disposition` 和 `Content-Length`。
- 响应体也支持 `WB_EXEC_TOKEN` 鉴权（请求头 `X-Exec-Token`）。

## 配置

通过环境变量调整，`deploy.sh` 会把这些变量传给 `server.py`：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WB_PORT` | `3000` | 监听端口 |
| `WB_BIND` | `0.0.0.0` | 监听地址（WorkBuddy 网关需要能访问） |
| `WB_WORKDIR` | `/workspace` | 默认工作目录；不存在则退回仓库目录 |
| `WB_TIMEOUT` | `120` | 默认命令超时（秒） |
| `WB_MAX_TIMEOUT` | `600` | 允许的最大超时（秒） |
| `WB_MAX_OUTPUT` | `262144` | 每路 stdout/stderr 最大返回字节数 |
| `WB_MAX_BODY` | `1048576` | 请求体最大字节数 |
| `WB_MAX_UPLOAD` | `67108864` | `/__upload` 单文件最大字节数（默认 64 MiB） |
| `WB_EXEC_TOKEN` | 空 | 可选；非空时要求请求头 `X-Exec-Token` |
| `WB_STATE_DIR` | `./.state` | PID/日志目录 |
| `WB_KILL_PORT` | `0` | 设为 `1` 时强制杀掉占用端口的未知进程 |
| `PYTHON_BIN` | `python3` | Python 解释器 |

## deploy.sh 命令

```bash
bash deploy.sh            # 停止旧实例、释放 3000、启动
bash deploy.sh restart    # 同上
bash deploy.sh stop       # 停止
bash deploy.sh status     # 状态 + /healthz
bash deploy.sh logs       # 跟踪日志
```

如果 3000 被未知进程占用，脚本会报错而不是误杀；确认后可 `WB_KILL_PORT=1 bash deploy.sh`。

## 安全说明

- **分享链接 = 该沙箱的 root 远程执行权限。** 任何拿到链接的人都能执行任意命令。只用于临时/一次性沙箱，不要把链接发到公开场所；用完销毁沙箱。
- 默认依赖 WorkBuddy 网关做访问控制，服务本身不再额外鉴权。请确认你的部署方式不会绕过网关直接暴露 3000 端口；如需额外一层，可设置 `WB_EXEC_TOKEN`（调用方需同时持有链接和 token）。
- 命令以非交互、无 TTY 方式执行。需要交互终端的程序（如直接运行 `sudo` 密码提示、交互式 REPL）不适用；请使用非交互参数。
- 每次请求是独立 shell，不保存 `cd`、变量或作业状态。长任务请自行 `nohup ... &` 后台运行，并轮询日志/输出文件。
- 默认最大超时 600 秒，但 WorkBuddy 网关可能有更短的 HTTP 超时；长任务建议后台执行。

## 为什么不用 SSH / ttyd

| 方案 | 适合场景 | 对 Agent 的代价 |
| --- | --- | --- |
| `workbuddy-exec` | 给链接就执行命令 | 只需要 HTTP/curl，JSON 结构化结果 |
| `workbuddy-ssh` | 需要标准 SSH、scp、端口转发 | 需要私钥/客户端包，链路组件多 |
| `workbuddy-ttyd` | 人在浏览器里操作终端 | 原始终端流、需要 WebSocket 协议处理，不适合自动化 |

## 故障排查

- **`403 链接不完整`**：分享链接不完整或已失效，确保带 `?sharecode=...`。
- **`502` / 无法连接**：服务未运行或端口不是 3000。在沙箱里执行 `bash deploy.sh status`；查看 `.state/server.log`。
- **端口被占用**：`ss -ltnp | grep :3000` 查看占用进程；必要时 `WB_KILL_PORT=1 bash deploy.sh`。
- **命令卡住**：降低 `timeout`；把长任务放后台；确保命令不会等待 TTY 输入（服务端已把 stdin 接到 `/dev/null`）。
