---
name: beszel-deploy
description: 在 WorkBuddy 云端沙箱部署、更新、迁移和排查 Beszel（Hub + Agent）：v0.21.2 二进制上传，nginx `/beszel/` 子路径反代与 `/beszel` 跳转，`APP_URL` 子路径推理、`AUTO_LOGIN` 绕过网关剥离 Authorization、`USER_EMAIL`/`USER_PASSWORD` 首启建管理员、WebSocket 透传、本机 `beszel-agent` 用永久 universal token 自动登记 `cloud-sandbox` 系统，以及配置热更新、二进制升级、数据备份和常见坑。当用户要求部署/更新/升级/改配置/恢复 Beszel，或 Beszel 页面空白/无数据、登录失效、静态资源 404、agent 连不上时使用。
---

# 在 WorkBuddy 云端沙箱部署 Beszel

目标：在 WorkBuddy 云端沙箱跑 **Beszel Hub**，经 wb-connect 的 nginx 3000 端口以子路径 `/beszel/` 暴露，并在沙箱里配一个本机 **beszel-agent** 自动登记系统，页面立即有监控数据。

入口优先级：**直连 `https://<SANDBOX_HOST>/beszel/`（带 sharecode） > EasyTier `http://10.26.26.4:3000/beszel/` > 隧道/自定义域名（默认禁用）**。

关联文件：
- 本仓库 `services/beszel/start.sh`：拉起 Hub（缺失时）和本机 agent；读 `/workspace/etc/beszel.env`
- 本仓库 `services/routes.d/beszel.conf`：`/beszel` -> `/beszel/`，`/beszel/*` 剥离前缀转发到 `BESZEL_HOST:BESZEL_PORT`
- 本仓库 `services/services.json`：以 `route.mode=manual` 登记 Beszel（仅工作台目录展示）
- 本仓库 `scripts/boot.sh`、`scripts/bootstrap.sh`、`stack.env.example`：看护与配置模板
- 云端真实值（邮箱/密码/agent token/公钥）在本地 `.state/beszel/beszel-cloud.md`、`.state/beszel/beszel.env`（`.state/` 已 gitignore）

## 现网部署（2026-12-19）

| 项 | 值 |
| --- | --- |
| Beszel 版本 | `v0.21.2` |
| 应用目录 | `/workspace/beszel`（二进制 `beszel`、`beszel-agent`） |
| 数据目录 | `/workspace/beszel/beszel_data`（PocketBase SQLite，内含 `data.db`、`id_ed25519`） |
| Agent 数据 | `/workspace/beszel/agent_data` |
| 环境文件 | `/workspace/etc/beszel.env`（权限 600，`BESZEL_*` 与 agent 凭据） |
| Hub 监听 | `127.0.0.1:8090`（`beszel serve --http 127.0.0.1:8090`） |
| 公网路径 | `/beszel/`（nginx 剥离前缀）+ `/beszel` -> 302 `/beszel/` |
| 管理员 | `BESZEL_EMAIL` / `BESZEL_PASSWORD`（首启创建）；`AUTO_LOGIN` 免登 |
| 本机系统 | `cloud-sandbox`，经 `HUB_URL=http://127.0.0.1:8090` WebSocket 上报 |
| Agent 凭据 | `BESZEL_AGENT_KEY`（Hub 公钥）、`BESZEL_AGENT_TOKEN`（永久 universal token） |

## 关键原理与坑

### 1. 子路径必须设置 `APP_URL`

Beszel 前端用 `globalThis.BESZEL.BASE_PATH`；后端由 `APP_URL` 推导 `BASE_PATH`（`getPublicAppInfo`），`index.html` 中的 `./` 会被替换成该前缀，PocketBase JS 客户端以 `BASE_PATH` 作为 base 访问 `/beszel/api/...`。

- `APP_URL=https://<SANDBOX_HOST>/beszel/`（start.sh 自动由 `SANDBOX_HOST` 拼出）
- nginx `location /beszel/ { proxy_pass http://127.0.0.1:8090/; ... }` 必须带结尾 `/` 剥离子路径
- 忘记带结尾 `/` 或 `APP_URL` 没有 `/beszel` 时：页面能开但资源/API 404
- 保留 `Upgrade` / `Connection $connection_upgrade` 和 `proxy_read_timeout 360s`（PocketBase realtime + 未来 WS）

### 2. 网关剥离 Authorization，必须用 `AUTO_LOGIN`

WorkBuddy 分享网关会剥离/改写浏览器 `Authorization`，PocketBase 默认 Bearer JWT 登录不稳定。Beszel 支持 `AUTO_LOGIN=<email>`：后端中间件对匿名请求自动匹配该用户（并且 `auth-refresh` 会把 token 塞回请求头，前端能正常保存登录态）。本项目单人使用，`AUTO_LOGIN` 指向唯一管理员即可。

- `AUTO_LOGIN` 需要数据库里已存在同 email 的 user；首启在空数据目录时由 `USER_EMAIL` + `USER_PASSWORD` 创建 admin（见 `internal/migrations/initial-settings.go`，只跑一次）
- 已有数据的库改 `BESZEL_EMAIL`/`BESZEL_PASSWORD` 不会自动同步；需在 UI / PocketBase API 改用户或换新数据目录
- 首启不配 `USER_EMAIL` 时会创建临时 superuser `_@b.b`，首次打开页面要求创建管理员；建议始终在 env 里直接给好

### 3. env 文件必须可被 bash source

`start.sh` 用 `. /workspace/etc/beszel.env` 读取，值含空格（SSH 公钥 `ssh-ed25519 AAAA...`）时必须加单引号：

```ini
BESZEL_EMAIL=admin@beszel.local
BESZEL_PASSWORD=<random>
BESZEL_AGENT_KEY='ssh-ed25519 AAAAC3Nza...'
BESZEL_AGENT_TOKEN=<uuid>
BESZEL_AGENT_NAME=cloud-sandbox
```

- Windows 本地生成再 `--upload` 的文件可能是 CRLF，上传后执行 `sed -i 's/\r$//' /workspace/etc/beszel.env`，否则变量值会带 `\r`（如 `/workspace/beszel\r` 导致 `-x` 判断失败、脚本静默退出）
- 文件权限 `chmod 600`

### 4. 本机 agent 与 universal token

agent 连接流程：`HUB_URL` + `/api/beszel/agent-connect`（agent 自动拼路径），WebSocket 带上 `X-Token`（universal token）和 `X-Beszel`（版本）。Hub 对 universal token 且无匹配指纹的连接自动建 system（`users=[admin]`，名称取 `SYSTEM_NAME` 或主机名），并写入 fingerprint。

本机 agent（`services/beszel/start.sh` 已看护）：

- `HUB_URL=http://127.0.0.1:8090`（沙箱本机直连，绕过分享网关）
- `KEY` = Hub 公钥（`GET /beszel/api/beszel/info` 的 `key`，也是 `beszel_data/id_ed25519` 对应公钥）
- `TOKEN` = 永久 universal token：登录态下 `POST /beszel/api/beszel/universal-token`，body `{"enable":1,"permanent":1}`，返回 `{"token":"...","active":true,"permanent":true}`（token 持久化在 Hub DB，重启不失效；重置数据目录后需重建并更新 env）
- `SYSTEM_NAME=cloud-sandbox`、`DISABLE_SSH=true`（纯 WebSocket，不监听 45876）、`DATA_DIR=/workspace/beszel/agent_data`
- 页面“无结果/空表”不是故障：Hub 初始没有任何 system；没有 Docker 容器时 Containers 空、没加监控项时 Monitors 空，属正常

### 5. 经公网分享网关接入外部机器的 agent（未验证）

`HUB_URL=https://<SANDBOX_HOST>/beszel` 时 agent 会请求 `/beszel/api/beszel/agent-connect`（nginx 已剥离子路径并支持 WebSocket），但 WorkBuddy 分享网关需要 `?sharecode=` 换来的 `__wb_rsc` Cookie，且可能要求网络白名单；agent 0.21.1+ 支持 `HUB_HEADERS="Cookie: __wb_rsc=<值>"`（逗号分隔多组 `Name: value`），Cookie 需先从分享链接获取。此链路尚未在现网验证；更稳的是 SSH 模式或把 Hub 放到可直连入口。不要擅自改成公网/隧道方案。

### 6. 网关限制与上传

- 远端操作统一用 `python D:/2/wb-connect/client/wbexec.py --url "$LINK" ...`，命令自动 gzip+base64 包装绕过 WAF
- Git Bash 传远端路径加 `MSYS_NO_PATHCONV=1`（否则 `--remote /tmp/x` 被改写成 Windows 路径）
- 单文件上传默认上限 64 MiB；`beszel` 二进制解压后 33 MB、`beszel-agent` 约 17 MB，tar.gz 分别 13 MB / 4.4 MB，直接 `--upload` 即可
- 下载 release 时本机走代理 `http://127.0.0.1:10808`（如 `export https_proxy=http://127.0.0.1:10808`），并用 release checksums 校验

## 更新配置（改仓库里的服务配置）

云端 `/workspace/workbuddy-exec` **不是 git checkout**，更新方式是把本地工作树打成 tar 上传再覆盖解压：

```bash
cd D:/2/wbexec
tar --exclude=.git --exclude=.state -czf .state/wbexec/wbexec.tar.gz .
export MSYS_NO_PATHCONV=1
LINK="https://<SANDBOX_HOST>/?sharecode=<CODE>"
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload .state/wbexec/wbexec.tar.gz --remote /tmp/wbexec.tar.gz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" -- '
set -e
tar -xzf /tmp/wbexec.tar.gz -C /workspace/workbuddy-exec
chmod 755 /workspace/workbuddy-exec/services/beszel/start.sh
set -a; . /workspace/etc/wb.env; set +a
bash /workspace/workbuddy-exec/scripts/boot.sh
'
```

- 仅改 `routes.d/*.conf` 或 `services.json`：`wbstack reload` 即可（`boot.sh watch` 30s 内也会自动热加载）；改 `BESZEL_PORT`、`SANDBOX_HOST` 等渲染进 nginx 的值后需 `reload` 并重启对应服务
- 改 `/workspace/etc/wb.env` 新增 `BESZEL_*` 键：`bash /workspace/workbuddy-exec/scripts/bootstrap.sh`（已有配置时会补齐缺失键）或手动 `cat >> /workspace/etc/wb.env`，再 `wbstack reload`
- 改 `/workspace/etc/beszel.env`：需重启 Hub / agent 才生效（`kill $(cat /workspace/beszel/run.pid)` 或 agent pid，再 `bash services/beszel/start.sh`；start.sh 不会重启已监听 8090 的旧 Hub）
- `start.sh` 在端口已开时不会重启 Hub，但会补拉缺失的 agent；它用 `pgrep -f '(^|/)beszel-agent( |$)'` 判断 agent

## 升级 Beszel 版本（Hub / Agent）

1. 在本机下载并校验（以 v0.21.2 为例）：

```bash
export https_proxy=http://127.0.0.1:10808
mkdir -p D:/2/wbexec/.state/beszel/beszel-dl && cd D:/2/wbexec/.state/beszel/beszel-dl
curl -fsSL -o beszel_linux_amd64.tar.gz https://github.com/henrygd/beszel/releases/download/v0.21.2/beszel_linux_amd64.tar.gz
curl -fsSL -o beszel-agent_linux_amd64.tar.gz https://github.com/henrygd/beszel/releases/download/v0.21.2/beszel-agent_linux_amd64.tar.gz
curl -fsSL -o checksums.txt https://github.com/henrygd/beszel/releases/download/v0.21.2/beszel_0.21.2_checksums.txt
grep -E 'beszel(_agent)?_linux_amd64' checksums.txt
sha256sum beszel_linux_amd64.tar.gz beszel-agent_linux_amd64.tar.gz
```

2. 备份数据后上传替换（先停进程再换二进制最稳；Linux 上替换运行中的文件也可先 rename）：

```bash
python D:/2/wb-connect/client/wbexec.py --url "$LINK" -- '
set -e
tar -czf /workspace/backup/beszel_data_$(date +%Y%m%d-%H%M%S).tgz -C /workspace/beszel beszel_data
'
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload .state/beszel/beszel-dl/beszel_linux_amd64.tar.gz --remote /tmp/beszel_linux_amd64.tar.gz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload .state/beszel/beszel-dl/beszel-agent_linux_amd64.tar.gz --remote /tmp/beszel-agent_linux_amd64.tar.gz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" -- '
set -e
kill $(cat /workspace/beszel/run.pid) 2>/dev/null || true
pkill -f "(^|/)beszel-agent( |$)" 2>/dev/null || true
sleep 1
tar -xzf /tmp/beszel_linux_amd64.tar.gz -C /workspace/beszel beszel
tar -xzf /tmp/beszel-agent_linux_amd64.tar.gz -C /workspace/beszel beszel-agent
chmod 755 /workspace/beszel/beszel /workspace/beszel/beszel-agent
set -a; . /workspace/etc/wb.env; set +a
bash /workspace/workbuddy-exec/services/beszel/start.sh
sleep 3
tail -n 20 /workspace/beszel/run.log
tail -n 20 /workspace/beszel/agent.log
'
```

- Hub 启动时 PocketBase 会自动跑 DB migration；升级前备份 `beszel_data` 即可回滚（解压旧备份覆盖）
- 不要依赖 `beszel update`：沙箱网络可能受限，且手工上传可控、可校验
- 升级后验证 `/beszel/api/beszel/info` 的 `v`、系统列表状态 `up`；agent 版本由协议握手带 `X-Beszel`

## 验证（必须带分享 Cookie）

分享网关需要先打开分享链接拿 `__wb_rsc` Cookie。用本地 Python 做端到端验证：

```python
import urllib.request, http.cookiejar, json
share = "https://<SANDBOX_HOST>/?sharecode=<CODE>"
origin = "https://<SANDBOX_HOST>"
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
ua = {"User-Agent": "wbexec/0.3"}
op.open(urllib.request.Request(share, headers=ua)).read()
def get(p):
    with op.open(urllib.request.Request(origin + p, headers=ua), timeout=20) as r:
        return r.status, r.read()
print(get("/beszel/"))                                  # 200 HTML，含 BASE_PATH /beszel/
print(get("/beszel/api/beszel/info"))                   # 200，含 key/version（AUTO_LOGIN）
print(get("/beszel/api/collections/systems/records"))   # status=up 的系统（cloud-sandbox）
print(get("/workbench/api/services"))                   # 含 beszel manual 条目
```

其余检查：
- `curl -sS http://127.0.0.1:8090/api/health` -> `{"message":"API is healthy.","code":200,...}`
- `POST /beszel/api/collections/users/auth-refresh` 返回 record + token
- `GET /beszel/assets/index-*.js` 200（确认子路径静态资源）
- 页面空白/无数据先看 `/workspace/beszel/run.log`、`agent.log`、`nginx-access.log`：Hub 初始空是正常的，需 agent 连接后才出现系统

## 排障速查

| 现象 | 排查 |
| --- | --- |
| 打开 `/beszel/` 白屏 / 资源 404 | `APP_URL` 是否以 `/beszel/` 结尾、nginx 是否剥离子路径、重启 Hub 生效 |
| 页面反复跳登录 / API 401 | `AUTO_LOGIN` 的 email 是否与 users 表一致；`BESZEL_EMAIL` 改动后现有 DB 不会自动改用户 |
| 脚本静默不启动 | `beszel.env` 是否 CRLF 或含空格值未加引号；`bash -x services/beszel/start.sh` |
| agent 没连上 | `agent.log` 是否 `WebSocket connected`；`HUB_URL` 是否 `http://127.0.0.1:8090`；universal token 是否 `permanent` 且未因重置 DB 失效；公钥是否来自当前 Hub |
| 公网 403 | 先访问根分享链接 `/?sharecode=...` 获取 Cookie；子路径 URL 也带 `?sharecode=...` |
| 系统显示红/断连 | agent 进程是否存活；`pgrep -af beszel`；agent 是否被 `boot.sh watch` 拉起 |
