---
name: openlist-deploy
description: 在 WorkBuddy 云端沙箱部署、更新、迁移数据和排查 OpenList（OpenListTeam/OpenList，现网 v4.2.6）：linux-amd64 二进制常驻 127.0.0.1:5244、`site_url=/openlist` 子路径 + nginx 保留前缀反代、分享网关覆盖 Authorization 所以 nginx 无条件注入 admin token 免登录、从本机 scoop 实例用 sqlite backup API 迁移 `config.json` + `data.db`、Windows 反斜杠路径由 start.sh 规整、Homepage 卡片。当用户要求部署/更新/迁移/修复 OpenList（/openlist/ 404/401/白屏/资源 404/登录页/存储失效）时使用。
---

# 在 WorkBuddy 云端沙箱部署 OpenList

入口：`https://<SANDBOX_HOST>/openlist/`（直连，经分享网关，需先访问分享链接换 `__wb_rsc` cookie）或 EasyTier `http://10.26.26.4:3000/openlist/`。所有入口自动以 admin 身份登录，不出现登录页。
上游：`127.0.0.1:5244`，OpenList v4.2.6（与本机 scoop 实例同版本，保证 `data.db` schema 一致）。

关联文件：
- 本仓库 `services/openlist/start.sh`：看护二进制；启动前幂等规整 `data/config.json`（回环监听、端口、`site_url`、`force=true`、反斜杠路径转 POSIX）
- 本仓库 `services/routes.d/openlist.conf`：`/openlist` → 302 `/openlist/`；`/openlist/*` 保留前缀反代到 `OPENLIST_HOST:OPENLIST_PORT`，无条件注入 `OPENLIST_ADMIN_TOKEN`
- 本仓库 `scripts/boot.sh`、`scripts/bootstrap.sh`、`stack.env.example`、`services/services.json`：看护、配置键（`OPENLIST_*`）、manual 服务目录
- 本仓库 `services/homepage/config/services.yaml`：Homepage「文件与网盘」下的 OpenList 卡片
- 环境文件 `/workspace/etc/openlist.env`（600）：`OPENLIST_APP_DIR=/workspace/openlist`、`OPENLIST_PORT=5244`、`OPENLIST_BIND=127.0.0.1`、`OPENLIST_DATA_DIR=/workspace/openlist/data`、`OPENLIST_BASE_PATH=/openlist`
- `OPENLIST_ADMIN_TOKEN`：只在云端 `/workspace/etc/wb.env`（600），不入库
- 本地私有记录：`.state/openlist/openlist-cloud.md`（含验证截图）

## 现网部署（2026-12-20）

| 项 | 值 |
| --- | --- |
| 版本 | `v4.2.6`（`openlist-linux-amd64.tar.gz`，解压后单个 `openlist` 二进制 142 MB；md5 `e4778750c55db324fbfd0298bc11536d`） |
| 应用目录 | `/workspace/openlist`（`openlist`、`run.log`、`run.pid`） |
| 数据目录 | `/workspace/openlist/data`（`config.json`、`data.db`，700/600）——由本机 `C:\Users\Kano\scoop\persist\openlist\data` 迁移 |
| 监听 | `127.0.0.1:5244` |
| 公网路径 | `/openlist/`（nginx 保留前缀）+ `/openlist` → 302 `/openlist/` |
| 迁移内容 | 存储 `/移动云`（139Yun）、`/坚果云`（WebDAV），均 `status: work`；用户 admin（guest 已禁用）；站点设置 |
| 占用 | 空闲 RSS 约 79 MB |

## 关键原理与坑

### 1. 子路径：`site_url` 是 OpenList 原生能力

- `config.json` 设 `"site_url": "/openlist"`（不带尾斜杠；路径形式即可，直连和 EasyTier 两种入口都适用），后端据此改写 `index.html`（内联 `base_path: '/openlist'`，模块用 `data-src` 运行时拼前缀）。
- nginx 必须**保留**前缀：`location /openlist/ { proxy_pass http://@@OPENLIST_HOST@@:@@OPENLIST_PORT@@; }`（`proxy_pass` 不带 URI）。不要剥离前缀，也不要用 `sub_filter`。
- 改 `site_url` 后要重启 OpenList 才生效。

### 2. 分享网关会“覆盖”而不是“清空” Authorization

实测（2026-12-20，临时加 `return 200 "$http_authorization"` 路由抓到的）：经分享网关到达 nginx 的请求，`Authorization` 恒为网关自己的 `Bearer …`（54 字符），**不论客户端有没有发、发的是什么**；同时 `Host` 被改写成 `127.0.0.1`。
OpenList 后端只认 `Authorization` 头（`server/middlewares/auth.go` 只 `c.GetHeader("Authorization")`），收到网关那个值就返回 `{"code":401,"message":"token is invalidated"}`；回环测试里“为空才注入”能过，公网却 401，就是这个原因。
前端只靠 `GET /api/me` 的结果判断登录态（`src/app/MustUser.tsx`），所以路由直接：

```nginx
proxy_set_header Authorization "@@OPENLIST_ADMIN_TOKEN@@";
```

所有入口自动以 admin 身份登录（同 FileBrowser `noauth`、Beszel `AUTO_LOGIN` 的模型）。**不要写成 `if ($http_authorization = "")` 才注入**。

### 3. admin token 从哪来、放哪

- token 存在 `data.db` 的 `x_setting_items` 表（`key='token'`，109 字符，`ope…` 开头），随数据迁移后不变。
- 取法（已验证）：直接读快照库，不必先启动服务，也不受配置规整影响：
  ```bash
  python3 -c 'import sqlite3; db=sqlite3.connect("file:/workspace/openlist/data/data.db?mode=ro", uri=True); print(db.execute("select value from x_setting_items where key=\"token\"").fetchone()[0])'
  ```
- `openlist admin token` 也可打印（输出 `Admin token: <token>`，只取冒号后的值），但它会按 `config.json` 初始化数据目录，应在 `start.sh` 完成配置规整之后再用（未验证在规整前使用的后果，稳妥起见避开）。
- token 只写进云端 `wb.env`：`OPENLIST_ADMIN_TOKEN=<token>`，全程不要回显到回复或提交到仓库。

### 4. 占位符渲染顺序（会拖垮整个 nginx 渲染）

`wbstack` 把 `wb.env` 的任意键渲染成路由片段里的 `@@KEY@@`。本地干跑验证：`wb.env` 缺 `OPENLIST_ADMIN_TOKEN` 时 `render` 直接报
`unknown placeholder @@OPENLIST_ADMIN_TOKEN@@ ... openlist.conf:28` 并以 exit 2 结束。所以部署顺序必须是：**数据落位 → token 写入 `wb.env` → 再上传含 `openlist.conf` 的仓库包**。
新增 `OPENLIST_*` 键后，`workbench-api` 还要 kill `$WB_STATE_DIR/workbench.pid` 再 `wbstack start`（它启动时缓存 `wb.env`）。

### 5. 从本机（Windows/scoop）迁数据

- 本机实例在运行也没关系：用 Python `sqlite3` 的 `backup()` 从只读连接做一致性快照，不需要停本机服务（本机库 journal 模式为 `delete`，无 WAL）。打包 `config.json` + `data.db` 为 `data/config.json`、`data/data.db`，`--upload` 后解到 `/workspace/openlist`，`chmod 700 data`、`chmod 600 data/*`。
- 本机 `config.json` 是 Windows 路径（`data\data.db`、`data\temp`、`data\bleve`、`data\log\log.log`），在 Linux 上必须改写。`start.sh` 每次启动前幂等规整：这四个字段的 `\` → `/`、`scheme.address`、`scheme.http_port`、`site_url`、`force=true`，内容有变化才写回。
- 版本要与本机一致（或确认 schema 兼容）后再换二进制；升级前先停进程并备份 `data.db`。
- 指向 Windows 本地路径的 Local 存储迁过去不可用，迁移后看 `/openlist/api/admin/storage/list` 的 `status`。

### 6. 重载 nginx 时别在同一条 `/__exec` 里杀旧 worker

`wbstack reload` 后旧 worker 处于 `shutting down`，需要 `kill -9` 才不会继续按旧配置服务。但如果把 `kill -9` 写在**发起 reload 的同一条远程命令**里，被杀的可能正是承载这条 `/__exec` 响应的 worker，客户端收到 `wbexec: HTTP 502`（2026-12-20 实测；脚本其实已执行完）。把“杀旧 worker”放到**单独一条**远程命令里，它自己的 502 无所谓。

## 部署 / 更新步骤（沙箱内）

```bash
# 1) 二进制（沙箱可直连 GitHub；47.5 MB，本机走代理下载再 --upload 也可，低于 64 MiB 上传上限）
mkdir -p /workspace/openlist && cd /tmp
curl -fsSL -o openlist-linux-amd64.tar.gz \
  https://github.com/OpenListTeam/OpenList/releases/download/v4.2.6/openlist-linux-amd64.tar.gz
tar -xzf openlist-linux-amd64.tar.gz -C /workspace/openlist && chmod 755 /workspace/openlist/openlist
/workspace/openlist/openlist version          # 报 GLIBC_2.28 not found 时换 openlist-linux-musl-amd64.tar.gz

# 2) 数据落位（本机快照包，内含 data/config.json 与 data/data.db）
mkdir -p /workspace/openlist/data
tar -xzf /tmp/openlist-data.tgz -C /workspace/openlist
chmod 700 /workspace/openlist/data && chmod 600 /workspace/openlist/data/config.json /workspace/openlist/data/data.db

# 3) token 与 env（token 只进 wb.env，不回显）
TOKEN="$(python3 -c 'import sqlite3; db=sqlite3.connect("file:/workspace/openlist/data/data.db?mode=ro", uri=True); print(db.execute("select value from x_setting_items where key=\"token\"").fetchone()[0])')"
umask 077
cat > /workspace/etc/openlist.env <<'EOF'
OPENLIST_APP_DIR=/workspace/openlist
OPENLIST_PORT=5244
OPENLIST_BIND=127.0.0.1
OPENLIST_DATA_DIR=/workspace/openlist/data
OPENLIST_BASE_PATH=/openlist
EOF
for kv in "OPENLIST_HOST=127.0.0.1" "OPENLIST_PORT=5244" \
  "OPENLIST_APP_DIR=/workspace/openlist" "OPENLIST_ENV_FILE=/workspace/etc/openlist.env"; do
  k="${kv%%=*}"; grep -q "^$k=" /workspace/etc/wb.env || echo "$kv" >> /workspace/etc/wb.env
done
sed -i '/^OPENLIST_ADMIN_TOKEN=/d' /workspace/etc/wb.env
echo "OPENLIST_ADMIN_TOKEN=$TOKEN" >> /workspace/etc/wb.env

# 4) 上传仓库并解压（必须在第 3 步之后），启动
tar -xzf /tmp/wbexec.tar.gz -C /workspace/workbuddy-exec
chmod 755 /workspace/workbuddy-exec/services/openlist/start.sh
bash /workspace/workbuddy-exec/services/openlist/start.sh

# 5) 渲染 nginx（另起一条命令再杀旧 worker），重启 workbench-api
set -a; . /workspace/etc/wb.env; set +a
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env reload
kill "$(cat "$WB_STATE_DIR/workbench.pid")" 2>/dev/null || true
sleep 1; python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env start
```

- 正在运行的 `boot.sh watch` 进程用的是启动时读入的旧函数体，不会调用新加的 `start.sh`；首次部署要手动 `start.sh` 起一次，沙箱重启后由新 `boot.sh` 看护。
- 重启 OpenList：`kill $(cat /workspace/openlist/run.pid)` 后再跑 `start.sh`（端口已监听时它不会重启）。
- 改 `/workspace/openlist/data/config.json` 的其它字段后同样需要重启进程。
- Homepage 卡片：模板 `services/homepage/config/services.yaml` 只在首次 seed，现网要同步覆盖 `/workspace/homepage/config/services.yaml`（热读，无需重启）。

## 验证

```bash
set -a; . /workspace/etc/wb.env; set +a; H="$SANDBOX_HOST"
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5244/openlist/                       # 200
curl -sS -H "Host: $H" http://127.0.0.1:3000/openlist/ | grep -o "base_path: '[^']*'"           # base_path: '/openlist'
curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' -H "Host: $H" http://127.0.0.1:3000/openlist   # 302 /openlist/
curl -sS -H "Host: $H" http://127.0.0.1:3000/openlist/api/me                                     # code 200, username admin, role 2
curl -sS -H "Host: $H" http://127.0.0.1:3000/openlist/api/admin/storage/list | python3 -c \
  'import json,sys; [print(s["mount_path"], s["driver"], s["status"]) for s in json.load(sys.stdin)["data"]["content"]]'
```

公网（本机先访问分享链接换 `__wb_rsc` cookie）：

- `GET /openlist/` → 200，正文含 `base_path: '/openlist'`；`/openlist/assets/index-*.js`、`/openlist/manifest.json` → 200。
- 无任何客户端凭据 `GET /openlist/api/me` → `code:200`、`username:admin`（**必须走公网验一次**：回环通过不代表公网通过，见原理 2）。
- `POST /openlist/api/fs/list`（`{"path":"/移动云",...}`）→ 列出目录。
- 浏览器打开 `/openlist/`：无登录页，底部有「管理」，能进入 `/移动云`。
- `/homepage/api/services`、`/workbench/api/services` 含 openlist；`wbstack status` 的 `effective` 与 `sources` 哈希一致。

## 故障排查

| 现象 | 原因 / 处理 |
| --- | --- |
| 公网 `/openlist/api/*` 返回 `{"code":401,"message":"token is invalidated"}`，回环却正常 | 路由写成了“`Authorization` 为空才注入”；网关总会带入自己的 Bearer，改成无条件注入 |
| `wbstack` 报 `unknown placeholder @@OPENLIST_ADMIN_TOKEN@@` | `wb.env` 缺该键（路由先于 token 上传）。先补键再 `reload`；渲染失败期间 nginx 保留旧配置 |
| `/openlist/` 200 但页面空白、资源 404 | `site_url` 不是 `/openlist`、改后没重启，或 nginx 剥离了前缀（`proxy_pass` 末尾不能带 `/`） |
| 页面一直转圈、API 405/404 | 请求路径没带 `/openlist` 前缀：确认访问的是 `/openlist/` 而不是根路径 |
| 启动即退出、日志报找不到数据库 | `config.json` 仍是 Windows 反斜杠路径；让 `start.sh` 规整（它在端口未监听时才执行），或手工改成 `data/data.db` |
| 存储 `status` 不是 `work` | 驱动凭据过期（139Yun 见 `openlist-139yun-config` skill），或 Local 存储指向 Windows 路径 |
| 工作台报 `unknown placeholder` | 重启 `workbench-api`（kill `workbench.pid` 后 `wbstack start`） |
| 改了路由不生效 | 清理 `nginx: worker process is shutting down` 的旧 worker（单独一条远程命令里做） |
| 上传大文件 413 | 路由已设 `client_max_body_size 10g`；检查是否被网关/WAF 限制 |
