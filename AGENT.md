# AGENT.md — 给 Agent 的命令执行说明

你拿到了一个 WorkBuddy 沙箱的分享链接。只要能用 `curl`，你就能在这个云端沙箱里执行 shell 命令，不需要 SSH、私钥、ttyd 或额外客户端。

## 最快用法

工作目录：`/workspace`（可通过 `cwd` 修改）。

```bash
LINK="https://<sandbox>.app.workbuddy.host/?sharecode=XXXX"
BASE="${LINK%%\?*}"
BASE="${BASE%/}"

# 1. 打开分享链接，取得 WorkBuddy 网关 Cookie
curl -sS -c /tmp/wbexec.cookies "$LINK" >/dev/null

# 2. 执行一条非交互命令
curl -sS -b /tmp/wbexec.cookies \
  -H 'Content-Type: application/json' \
  -d '{"cmd":"pwd && id && ls -la /workspace"}' \
  "$BASE/__exec"
```

返回 JSON：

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

- 命令以当前用户（WorkBuddy 沙箱里通常是 `root`）通过 `bash -lc "<cmd>"` 执行。
- 非零退出码仍返回 HTTP 200，但 `"ok": false`、`"exit_code"` 非零；请检查 `exit_code`。
- 每次请求都是新的 shell，`cd` / 变量 / 后台进程状态不会自动延续。需要多步时写成一条命令，或用 `cwd` 指定目录。
- 需要 `stdout` 完整不截断时，把结果写到沙箱文件里，再分段读取。
- 超时返回 `"timed_out": true`、`"exit_code": 124`。
- 长任务放后台，后续再查：

```bash
curl -sS -b /tmp/wbexec.cookies -H 'Content-Type: application/json' \
  -d '{"cmd":"nohup bash -c \"sleep 30; echo done > /tmp/job.log\" >/tmp/job.out 2>&1 & echo $!"}' \
  "$BASE/__exec"
```

## 请求字段

`POST $BASE/__exec`（也接受 `/exec`）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `cmd` | string，必填 | 要执行的 shell 命令 |
| `cwd` | string，可选 | 工作目录，默认 `/workspace`；可相对该目录 |
| `timeout` | number，可选 | 超时秒数，默认 120，最大 600 |
| `env` | object，可选 | 追加的环境变量（string → string） |

## 可选：本地客户端

如果仓库可用，直接运行：

```bash
python client/wbexec.py --url "$LINK" -- "uname -a && ls -la /workspace"

# 结构化输出
python client/wbexec.py --url "$LINK" --cwd /workspace --timeout 60 --json -- "ls -la"

# 环境变量
python client/wbexec.py --url "$LINK" --env FOO=bar -- 'echo "$FOO"'
# 上传 / 下载文件
python client/wbexec.py --url "$LINK" --upload ./local.bin --remote /workspace/local.bin
python client/wbexec.py --url "$LINK" --download /workspace/local.bin --output ./local.bin
```

客户端会自动先打开分享链接获取 Cookie，再调用 `/__exec`，并返回远程退出码。
## 文件上传与下载

服务端也提供原生文件接口（与 `/__exec` 共用分享链接 Cookie 鉴权）：

```bash
# 上传：请求体为文件原始字节
curl -sS -b /tmp/wbexec.cookies -H 'Content-Type: application/octet-stream' \
  --data-binary @local.bin \
  "$BASE/__upload?path=/workspace/local.bin"

# 下载：响应体为文件原始字节
curl -sS -b /tmp/wbexec.cookies -o local.bin \
  "$BASE/__download?path=/workspace/local.bin"
```

- `path` 为 URL 查询参数，含空格等字符时需 URL 编码；相对路径基于默认工作目录 `/workspace`。
- `/__upload` 会自动创建父目录，单文件上限默认 64 MiB（服务端 `WB_MAX_UPLOAD` 可调）。
- 若服务端设置了 `WB_EXEC_TOKEN`，两个接口同样需要请求头 `X-Exec-Token: <token>`。
- 旧版服务端没有这两个接口时，`client/wbexec.py` 的 `--upload/--download` 和 `test_console.py` 的 `:put/:get` 会回退到基于 `/__exec` 的 base64 分块传输（较慢）。


## 注意

- 分享链接等同于这个沙箱的 root 命令执行权限，不要在公开场合泄露。
- 需要完整分享链接（包含 `?sharecode=...`）；缺少时会得到 `403 链接不完整`。
- 本服务不提供交互式 TTY；依赖终端菜单/密码提示的程序请改用非交互参数。
- 如果服务端设置了可选的 `WB_EXEC_TOKEN`，额外发送请求头 `X-Exec-Token: <token>` 即可。
