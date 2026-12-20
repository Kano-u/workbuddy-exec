---
name: filebrowser-deploy
description: 在 WorkBuddy 云端沙箱部署、更新、排查 FileBrowser Quantum（gtsteffaniak/filebrowser v2.1.0-stable）：linux-amd64 二进制常驻 127.0.0.1:8080、config.yaml 与 /workspace/etc/filebrowser.env、nginx `/filebrowser/` 保留前缀反代、http.baseURL=/filebrowser、trustProxyHeaders、auth.methods.noauth 免登录（自动以 admin 身份，password 块回退）、源目录 /workspace。当用户要求部署/更新/修复 FileBrowser（/filebrowser/ 404/白屏/登录失败/上传失败/免登录）时使用。
---

# 在 WorkBuddy 云端沙箱部署 FileBrowser

入口：`https://<SANDBOX_HOST>/filebrowser/`（直连，经分享网关，需先访问分享链接换 `__wb_rsc` cookie）或 EasyTier `http://10.26.26.4:3000/filebrowser/`。
上游：`127.0.0.1:8080`，FileBrowser Quantum v2（非上游 filebrowser/filebrowser v2，配置全部走 `config.yaml`）。

关联文件：
- 本仓库 `services/filebrowser/start.sh`：看护二进制；首次启动从 `config.yaml` 复制模板到 `/workspace/filebrowser/config.yaml`，由环境变量展开配置
- 本仓库 `services/filebrowser/config.yaml`：配置模板（`http.baseURL=/filebrowser`、`trustProxyHeaders`、`trustedProxies`、SQLite/cache、source `/workspace`、`auth.methods.noauth: true` 免登录 + password admin 回退）
- 本仓库 `services/routes.d/filebrowser.conf`：`/filebrowser` → 302 `/filebrowser/`；`/filebrowser/*` 保留前缀反代到 `FILEBROWSER_HOST:FILEBROWSER_PORT`，不剥离前缀
- 本仓库 `scripts/boot.sh`、`scripts/bootstrap.sh`、`stack.env.example`、`services/services.json`：看护、配置键（`FILEBROWSER_*`）、manual 服务目录
- 环境文件 `/workspace/etc/filebrowser.env`（600）：`FILEBROWSER_APP_DIR`、`FILEBROWSER_PORT=8080`、`FILEBROWSER_BASE_URL=/filebrowser`、`FILEBROWSER_ROOT=/`、`FILEBROWSER_DATA_DIR=/workspace/filebrowser/data`、`FILEBROWSER_ADMIN_USER`、`FILEBROWSER_ADMIN_PASSWORD`
- 本地私有记录：`.state/filebrowser/filebrowser.env`（管理员密码）、`.state/filebrowser/filebrowser-cloud.md`

## 现网部署（2026-12-19）

| 项 | 值 |
| --- | --- |
| 版本 | `v2.1.0-stable`（`linux-amd64-filebrowser`，约 28 MB） |
| 应用目录 | `/workspace/filebrowser`（`filebrowser` 二进制、`config.yaml`、`run.log`、`run.pid`） |
| 数据目录 | `/workspace/filebrowser/data`（`filebrowser.sqlite` + WAL、`tmp/` 缩略图与搜索索引缓存） |
| 源目录 | `/`（source 名 `Root`；2026-12-20 从 `/workspace` 改为系统根） |
| 监听 | `127.0.0.1:8080`（`/filebrowser/health` 200） |
| 公网路径 | `/filebrowser/`（nginx 保留前缀）+ `/filebrowser` → 302 `/filebrowser/` |
| 管理员 | `FILEBROWSER_ADMIN_USER` / `FILEBROWSER_ADMIN_PASSWORD`（`/workspace/etc/filebrowser.env`） |

## 关键原理与坑

### 1. 子路径与 nginx 前缀

- `http.baseURL: /filebrowser`，FileBrowser 给静态资源、API、跳转都加前缀；nginx 必须**保留** `/filebrowser/` 前缀：
  `location /filebrowser/ { proxy_pass http://@@FILEBROWSER_HOST@@:@@FILEBROWSER_PORT@@; ... }`（`proxy_pass` 不带 URI，不能加结尾 `/` 剥离）。
- `http.externalUrl` 只填 `https://<SANDBOX_HOST>`（v2.1.0 拼接 `externalUrl + baseURL`，带尾斜杠会产生双斜杠 bug）。
- 不要用名为 `files` 的子路径或 source 名（历史 `files/files` 重定向问题）；`/filebrowser` + `Root` 安全。

### 2. 配置 schema（v2.1.0 实测）

- `server.sources[]` 条目字段是 `path`、`name`、`config`；`defaultEnabled` 必须写在 `config:` 下：
  ```yaml
  server:
    sources:
      - path: "${FILEBROWSER_ROOT}"
        name: "Root"
        config:
          defaultEnabled: true
          rules:
            - folderPath: "/proc"   # /proc /sys /dev /run /tmp 同理
              viewable: true        # UI/API 可浏览但不进索引
  ```
  写在 source 顶层会报 `unknown field "defaultEnabled"`，进程启动 5 秒后退出。
- `auth.methods.password`：`enabled`、`adminUsername`、`adminPassword`。`adminPassword` **每次启动都会重新应用**（日志：`Using admin password from FILEBROWSER_ADMIN_PASSWORD environment variable`），在 UI 改密码不会持久；改密码要改 `/workspace/etc/filebrowser.env` 并重启进程。
- `auth.methods.noauth: true`：免登录。v2 源码 `backend/internal/auth/none.go` 每个请求直接认证为 `password.adminUsername` 对应的管理员（无需密码/Cookie，前端不进登录页）；保留 `password` 块用于账号初始化与回退。sharecode 网关已等价于 `/__exec` 任意命令，noauth 不扩大实际暴露面；启动日志会出现 `Configured with no authentication` 警告属正常。
- `config.yaml` 支持 `${VAR}` 展开，`start.sh` 会导出 `FILEBROWSER_PORT`/`FILEBROWSER_BASE_URL`/`FILEBROWSER_ROOT`/`FILEBROWSER_DATA_DIR`/`FILEBROWSER_ADMIN_USER`/`FILEBROWSER_EXTERNAL_URL`，密码由 `set -a` source env 文件导出。

### 3. 登录方式与分享网关

- 现网用 `noauth: true` 免登录：不带 Cookie 直接 `GET /filebrowser/api/resources?path=/&source=Root` 即 200（自动以 admin 身份），分享网关只需 `__wb_rsc` sharecode Cookie。不依赖 edge-helper 钩子。
- 回退（关闭 noauth 后）：登录不是 JSON POST，而是 `POST /filebrowser/api/auth/login?username=admin`，密码放请求头 `X-Password: <URL 编码后的密码>`；成功返回 200 + `Set-Cookie: filebrowser_quantum_jwt=...`（HttpOnly、SameSite=Strict，https 时 Secure）。分享网关会剥离 `Authorization`，但 Cookie 能穿过。
- nginx 需把 `Host`/`X-Forwarded-Host` 设为 `@@SANDBOX_HOST@@`、`X-Forwarded-Proto` 设为 `@@PUBLIC_SCHEME@@`；配置里 `trustProxyHeaders: true` + `trustedProxies: ["127.0.0.1/32"]` 才信任这些头。
- 列表/下载 API 必须带 `source=Root`：`/filebrowser/api/resources?path=/&source=Root`；下载 `/filebrowser/api/resources/download?source=Root&file=/path`（`/api/raw` 在 v2 已移除）。

### 4. 更新配置与占位符

- 新增 `FILEBROWSER_*` 键到 `/workspace/etc/wb.env` 后需 `wbstack reload` 渲染 nginx；`workbench-api` 进程启动时缓存 `wb.env`，还需 kill `$WB_STATE_DIR/workbench.pid` 后 `wbstack start`，否则工作台误报 `unknown placeholder`。
- 云端 `/workspace/workbuddy-exec` 不是 git checkout：本地打包 `tar --exclude=.git --exclude=.state --exclude=.zcode -czf .state/wbexec/wbexec.tar.gz .`，用 `client/wbexec.py --upload` 上传后解压覆盖，并 `chmod 755 services/filebrowser/start.sh`。
- 修改 `/workspace/filebrowser/config.yaml`（或 env）后需重启进程：`kill $(cat /workspace/filebrowser/run.pid)` 再 `bash /workspace/workbuddy-exec/services/filebrowser/start.sh`（start.sh 在端口 8080 已监听时不会重启）。

## 部署 / 更新步骤（沙箱内）

```bash
# 1) 下载二进制（沙箱可直连 GitHub；失败则本机走代理下载后 --upload）
mkdir -p /workspace/filebrowser/data
curl -fsSL -o /workspace/filebrowser/filebrowser \
  https://github.com/gtsteffaniak/filebrowser/releases/download/v2.1.0-stable/linux-amd64-filebrowser
chmod 755 /workspace/filebrowser/filebrowser

# 2) /workspace/etc/filebrowser.env（600，LF）
FILEBROWSER_APP_DIR=/workspace/filebrowser
FILEBROWSER_PORT=8080
FILEBROWSER_BASE_URL=/filebrowser
FILEBROWSER_ROOT=/
FILEBROWSER_DATA_DIR=/workspace/filebrowser/data
FILEBROWSER_ADMIN_USER=admin
FILEBROWSER_ADMIN_PASSWORD=<random>

# 3) 上传仓库并解压，追加 wb.env 键，启动
tar -xzf /tmp/wbexec.tar.gz -C /workspace/workbuddy-exec
chmod 755 /workspace/workbuddy-exec/services/filebrowser/start.sh
for kv in \
  "FILEBROWSER_HOST=127.0.0.1" \
  "FILEBROWSER_PORT=8080" \
  "FILEBROWSER_APP_DIR=/workspace/filebrowser" \
  "FILEBROWSER_ENV_FILE=/workspace/etc/filebrowser.env"; do
  k="${kv%%=*}"; grep -q "^$k=" /workspace/etc/wb.env || echo "$kv" >> /workspace/etc/wb.env
done
bash /workspace/workbuddy-exec/services/filebrowser/start.sh

# 4) 渲染并重启 workbench-api（新增占位符键）
set -a; . /workspace/etc/wb.env; set +a
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env reload
kill "$(cat "$WB_STATE_DIR/workbench.pid")" 2>/dev/null || true
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env start
```

## 验证

```bash
# 本机
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/filebrowser/health   # 200
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' http://127.0.0.1:3000/filebrowser/  # 200
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' http://127.0.0.1:3000/filebrowser   # 302 /filebrowser/
curl -sS http://127.0.0.1:3000/workbench/api/services | grep -o '"name": "filebrowser"'
```

公网（先访问分享链接换 `__wb_rsc` Cookie）：
- `GET /filebrowser/` → 200 文件列表（（noauth 下不出现登录页）；`/filebrowser/public/static/*` 资源 200。
- 无登录 Cookie `GET /filebrowser/api/resources?path=/&source=Root` → 200 列出根目录（`workspace/proc/etc/usr/...`；noauth 生效的直接判据；此前应为 401）。
- 上传/删除冒烟：`POST /filebrowser/api/resources?path=/fb-smoke-test.txt&source=Root&override=true`（multipart 字段 `file`）→ 200；`DELETE /filebrowser/api/resources?path=/fb-smoke-test.txt&source=Root` → 200。

## 故障排查

- **进程启动即退出，run.log 报 `unknown field "defaultEnabled"`**：`defaultEnabled` 没放在 source 的 `config:` 下；修正模板并覆盖 `/workspace/filebrowser/config.yaml`。
- **`/filebrowser/` 200 但页面空白/资源 404**：检查 `http.baseURL` 是否为 `/filebrowser`、nginx 是否保留了前缀（`proxy_pass` 末尾无 `/`）。
- **仍跳登录页/API 401**：确认 `/workspace/filebrowser/config.yaml` 有 `auth.methods.noauth: true` 并已重启进程（改 config 后 `start.sh` 不会自动重启）；run.log 应出现 `Configured with no authentication`。
- **关闭 noauth 后登录 401**：确认用 `X-Password` 头而不是 JSON body；确认 env 里的 `FILEBROWSER_ADMIN_PASSWORD` 与 `start.sh` 导出值一致（查看 run.log 是否打印 `Using admin password from ...`）。登录 200 但刷新掉登录则检查 `X-Forwarded-Proto` 为 `https`、`trustProxyHeaders: true`。
- **工作台报 `unknown placeholder`**：重启 `workbench-api`（见上）。
- **首次索引 `/` 较重**：观察 `/workspace/filebrowser/run.log`；`/proc`/`/sys`/`/dev`/`/run`/`/tmp` 已配 `viewable: true` 不进索引；必要时对 `node_modules` 等再配 `neverWatchPath`（首轮索引一次、此后不重扫）或 `viewable: true`。
- **WAF 拦截路径**：经分享网关访问含 `etc` 等敏感路径的 API 可能被腾讯云 WAF 返回 HTML 拦截页，属于网关限制；可改用 `/workbench/` 或控制接口访问。
