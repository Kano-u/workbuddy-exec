---
name: homepage-deploy
description: 在 WorkBuddy 云端沙箱部署、更新、排查 gethomepage/homepage：v2.10.0 源码打补丁构建 Next.js standalone（basePath=/homepage）、nginx 保留前缀反代 /homepage/、Node 22 standalone 常驻、配置目录 seed、HOMEPAGE_ALLOWED_HOSTS 与网关鉴权、构建/重启/验证步骤。当用户要求部署/更新/修复 Homepage 面板（/homepage/ 404/白屏/API 404/静态资源 404）时使用。
---

# 在 WorkBuddy 云端沙箱部署 Homepage

入口：`https://<SANDBOX_HOST>/homepage/`（直连，经分享网关，需先访问分享链接换 cookie）或 EasyTier `http://10.26.26.4:3000/homepage/`。
上游：`127.0.0.1:3005`，本机原生 Node 22 standalone（不走 Docker）。

关联文件：
- 本仓库 `services/homepage/start.sh`：看护 standalone `server.js`，首次启动从 `services/homepage/config/` 复制缺失配置到 `/workspace/homepage/config`
- 本仓库 `services/homepage/build.sh`：源码打 `homepage-basepath.patch` 补丁并 `pnpm install/build`，产物平铺到 `/workspace/homepage/app`
- 本仓库 `services/homepage/homepage-basepath.patch`：Next.js `basePath=/homepage` 与前端 URL 适配补丁
- 本仓库 `services/homepage/config/*.yaml`：Dashboard 配置模板（services/settings/widgets/bookmarks 等）
- 本仓库 `services/routes.d/homepage.conf`：`/homepage` → 302 `/homepage/`；`/homepage/*` 保留前缀反代到 `HOMEPAGE_HOST:HOMEPAGE_PORT`
- 本仓库 `scripts/boot.sh`、`scripts/bootstrap.sh`、`stack.env.example`、`services/services.json`：看护、配置键、manual 服务目录
- 环境文件 `/workspace/etc/homepage.env`（600）：`HOMEPAGE_APP_DIR`、`HOMEPAGE_PORT=3005`、`HOMEPAGE_BASE_PATH=/homepage`、`HOMEPAGE_ALLOWED_HOSTS=<SANDBOX_HOST>,127.0.0.1:3005,localhost:3005`

## 为什么必须打补丁构建

Homepage（Next.js）原生不支持子路径，前端大量硬编码 `fetch("/api/...")`、`/_next/...`、`/api/config/custom.css`。
沙箱只有 nginx 3000 单端口按路径路由，不能占用根路径。`homepage-basepath.patch` 做了：

1. `next.config.js`：`basePath: process.env.HOMEPAGE_BASE_PATH`，并通过 `env.NEXT_PUBLIC_BASE_PATH` 注入前端。
2. `src/pages/_app.jsx`：包装 `window.fetch`，把以 `/` 开头的同源请求补上 `/homepage` 前缀（覆盖 SWR/直接 fetch）。
3. `_document.jsx`、`index.jsx`、`resolvedicon.jsx`、`site.webmanifest.jsx`：给 `<link>/<Script>`、图标和 manifest 路径补前缀。
4. nginx **不能剥离子路径**：`proxy_pass http://127.0.0.1:3005;`（无结尾 `/`），Next.js 自己按 basePath 匹配。

## 首次构建/部署（沙箱内）

```bash
# 1) 本地上传源码（GitHub v2.10.0 tag tarball，约 8.2MB）与仓库配置
tar --exclude=.git --exclude=.state -C D:/2/wbexec -czf D:/2/wbexec/.state/wbexec/wbexec.tar.gz .
# homepage v2.10.0 源码：https://codeload.github.com/gethomepage/homepage/tar.gz/refs/tags/v2.10.0
export MSYS_NO_PATHCONV=1
LINK="https://<SANDBOX_HOST>/?sharecode=<CODE>"
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload D:/2/wbexec/.state/wbexec/wbexec.tar.gz --remote /tmp/wbexec.tar.gz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload /tmp/homepage-src.tar.gz --remote /tmp/homepage-src.tar.gz
python D:/2/wb-connect/client/wbexec.py --url "$LINK" -- 'set -e; tar -xzf /tmp/wbexec.tar.gz -C /workspace/workbuddy-exec; chmod 755 /workspace/workbuddy-exec/services/homepage/*.sh; mkdir -p /workspace/homepage; nohup bash -c "HOMEPAGE_SRC_TAR=/tmp/homepage-src.tar.gz bash /workspace/workbuddy-exec/services/homepage/build.sh" >/workspace/homepage/build.log 2>&1 & echo $!'
```

构建脚本会解压到 `/workspace/homepage/src`、应用补丁、`pnpm install --frozen-lockfile`、`pnpm build`，
再把 `.next/standalone` 平铺到 `/workspace/homepage/app` 并复制 `.next/static`、`public`。
沙箱自带 Node 22.22.3 + pnpm 12，registry 为腾讯镜像；整次构建约 1 分钟内。构建产物约在：

- `/workspace/homepage/app/server.js`（入口）
- `/workspace/homepage/app/.next/{server,static}`
- `/workspace/homepage/app/public`
- `/workspace/homepage/src`（源码保留，便于后续重建）

## 启动与配置

```bash
# /workspace/etc/homepage.env（600）
HOMEPAGE_APP_DIR=/workspace/homepage
HOMEPAGE_PORT=3005
HOMEPAGE_BASE_PATH=/homepage
HOMEPAGE_ALLOWED_HOSTS=<SANDBOX_HOST>,127.0.0.1:3005,localhost:3005

# 拉起 + 补齐 wb.env 键 + 重载 nginx
python D:/2/wb-connect/client/wbexec.py --url "$LINK" -- '
set -e
bash /workspace/workbuddy-exec/services/homepage/start.sh
for kv in "HOMEPAGE_HOST=127.0.0.1" "HOMEPAGE_PORT=3005" "HOMEPAGE_APP_DIR=/workspace/homepage" "HOMEPAGE_ENV_FILE=/workspace/etc/homepage.env"; do
  k="${kv%%=*}"; grep -q "^$k=" /workspace/etc/wb.env || echo "$kv" >> /workspace/etc/wb.env
done
set -a; . /workspace/etc/wb.env; set +a
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env reload
'
```

- 配置文件目录 `/workspace/homepage/config`（`services.yaml`、`settings.yaml`、`widgets.yaml`、`bookmarks.yaml`、`docker.yaml`、`kubernetes.yaml`、`proxmox.yaml`、`custom.css`、`custom.js`）。
  `start.sh` 只复制**缺失**的模板文件，不覆盖线上修改；改模板后需删除对应文件或手动同步。
- `HOMEPAGE_ALLOWED_HOSTS` 必须包含 nginx 转发的 `Host`（`SANDBOX_HOST`）与本地回环端口，否则 proxy 中间件返回 400。
- 分享网关注入的分享 cookie 类似其他服务；浏览器先访问分享链接再访问 `/homepage/`。
- 认证默认关闭（由分享网关保护）；如需 `HOMEPAGE_AUTH_ENABLED=true`，记得配 `HOMEPAGE_EXTERNAL_URL=https://<SANDBOX_HOST>/homepage`、`HOMEPAGE_AUTH_SECRET`、`HOMEPAGE_AUTH_PASSWORD`。

## 更新与重建

```bash
# 仅改 Dashboard 配置：直接改 /workspace/homepage/config/*.yaml（或改仓库 services/homepage/config 再上传），无需重启（Homepage 热读配置）
# 仅改仓库路由/env：上传 wbexec tarball -> wbstack render/reload；改 /workspace/etc/homepage.env 后需重启 Node
# 改源码/升级 Homepage：替换 /workspace/homepage/src 后重跑 build.sh，再 kill $(cat /workspace/homepage/run.pid) 并 bash services/homepage/start.sh
```

注意：
- 运行中的 `boot.sh watch` 在更新前已加载旧函数，当前周期不会拉起新服务；沙箱重启后使用磁盘上新的 `boot.sh` 会自动看护 Homepage。
- 端口已被监听时 `start.sh` 不会重启旧进程；改 env/二进制后先 `kill $(cat /workspace/homepage/run.pid)`。
- 构建阶段 page data 会把 skeleton 复制到 `/workspace/homepage/src/config`（构建期临时目录，运行时不会用到，因为设置了 `HOMEPAGE_CONFIG_DIR`）。
- `NEXT_PUBLIC_BUILDTIME` 必须是 ISO 时间（`date -u +%Y-%m-%dT%H:%M:%SZ`）；如果传 Unix 秒，`version.jsx` 的 `new Date(buildTime)` 会抛出 `RangeError: Invalid time value` 导致整页报错。

## 验证（带分享 Cookie）

```python
import urllib.request, http.cookiejar, json, re
share = "https://<SANDBOX_HOST>/?sharecode=<CODE>"
origin = "https://<SANDBOX_HOST>"
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
ua = {"User-Agent": "wbexec/0.3"}
op.open(urllib.request.Request(share, headers=ua)).read()
def get(p):
    with op.open(urllib.request.Request(origin + p, headers=ua), timeout=20) as r:
        return r.status, r.read()
st, html = get("/homepage/")            # 200，HTML 含 /homepage/_next/static、/homepage/api/config/custom.css
print(st, "/homepage/_next/static" in html.decode(), "/homepage/api/config/custom.css" in html.decode())
st, js = get(re.search(r'src="(/homepage/_next/static/[^"]+\.js)"', html.decode()).group(1))  # 200
st, s = get("/homepage/api/services")   # 200 JSON 服务列表
st, h = get("/homepage/api/healthcheck") # 200 "up"
st, w = get("/homepage/site.webmanifest") # 200，icons 带 /homepage 前缀
```

本地直测：`curl -H 'Host: <SANDBOX_HOST>' http://127.0.0.1:3005/homepage/`；异常看 `/workspace/homepage/run.log`。

## 排障

| 现象 | 原因/解决 |
| --- | --- |
| `/homepage/` 404 | `wb.env` 缺 `HOMEPAGE_*` 或未 `wbstack render/reload`；检查 `$WB_STATE_DIR/rendered-routes.d/homepage.conf` |
| 页面 400 `Host validation failed` | `HOMEPAGE_ALLOWED_HOSTS` 未含 `SANDBOX_HOST`（或本地端口）；改 env 后重启 Node |
| 白屏 / `_next` 资源 404 | 构建时没有 `HOMEPAGE_BASE_PATH=/homepage` 或 nginx 剥了前缀；重新 `build.sh`，确认 `proxy_pass` 无结尾 `/` |
| 页面能开但接口 404 | 前端 fetch 未加前缀，检查 `_app.jsx` 补丁是否应用并重新 build |
| `pnpm build` 失败 | 查看 `/workspace/homepage/build.log`；确认 Node 22、registry 可用、源码 tag 为 v2.10.0 |
| 502 | Node 未监听 3005：`tail -n 50 /workspace/homepage/run.log`，`bash services/homepage/start.sh` |
