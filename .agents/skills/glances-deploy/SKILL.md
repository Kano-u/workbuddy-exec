---
name: glances-deploy
description: 在 WorkBuddy 云端沙箱部署、更新、排查 Glances 5（nicolargo/glances）：Python ≥3.11 venv 安装 glances[web]==5.0.0、127.0.0.1:61208、nginx 剥离 `/glances` 前缀反代（WebUI/API 相对 URL，无需 url_prefix）、webui_allowed_hosts 放行 SANDBOX_HOST、无密码靠分享网关、Homepage services.yaml 卡片。当用户要求部署/更新/修复 Glances（/glances/ 404/400/白屏/API 失败）时使用。
---

# 在 WorkBuddy 云端沙箱部署 Glances

入口：`https://<SANDBOX_HOST>/glances/`（直连，经分享网关，需先访问分享链接换 `__wb_rsc` cookie）或 EasyTier `http://10.26.26.4:3000/glances/`。
上游：`127.0.0.1:61208`，Glances 5.0（`glances[web]==5.0.0`，FastAPI/uvicorn，Python ≥3.11），不设密码。

关联文件：
- 本仓库 `services/glances/start.sh`：看护 `venv/bin/glances -w -B 127.0.0.1 -p 61208 -C glances.conf`；首次启动从模板复制 `glances.conf`；用 `GLANCES_OUTPUTS__WEBUI_ALLOWED_HOSTS` 放行 `SANDBOX_HOST`
- 本仓库 `services/glances/glances.conf`：Web 配置模板（`bind_address=127.0.0.1`、`port=61208`、`webui_allowed_hosts=*`；不设 `url_prefix`）
- 本仓库 `services/routes.d/glances.conf`：`/glances` → 302 `/glances/`；`/glances/*` 剥离前缀反代到 `GLANCES_HOST:GLANCES_PORT`（`proxy_pass` 带结尾 `/`）
- 本仓库 `scripts/boot.sh`、`scripts/bootstrap.sh`、`stack.env.example`、`services/services.json`：看护、配置键（`GLANCES_*`）、manual 服务目录
- 本仓库 `services/homepage/config/services.yaml`：Homepage「沙箱服务」下的 Glances 卡片
- 环境文件 `/workspace/etc/glances.env`（600）：`GLANCES_APP_DIR=/workspace/glances`、`GLANCES_PORT=61208`、`GLANCES_BIND=127.0.0.1`、`GLANCES_CONFIG=/workspace/glances/glances.conf`
- 本地私有记录：`.state/glances/glances-cloud.md`

## 关键原理与坑

1. **子路径**：Glances 5 官方支持两种反代方式：让代理剥离前缀（WebUI/API 用相对 URL，无需配置）或保留前缀并设 `[outputs] url_prefix=/glances/`。本仓库采用**剥离前缀**（同 Beszel，且兼容 4.x）；若出现资源/API 绝对路径问题，再切 `url_prefix=/glances/` + 路由保留前缀。
2. **Host 校验**：上游只绑定 `127.0.0.1` 时 Glances 默认只接受 `localhost`/`127.0.0.1` 的 `Host`；nginx 转发 `Host: <SANDBOX_HOST>` 会被拒（400）。`start.sh` 导出 `GLANCES_OUTPUTS__WEBUI_ALLOWED_HOSTS=<SANDBOX_HOST>,127.0.0.1,localhost`（`GLANCES_<SECTION>__<OPTION>` 是 Glances 的环境变量覆盖语法），模板同时写 `webui_allowed_hosts=*`。
3. **安装**：沙箱用 `python3 -m venv /workspace/glances/venv`，`pip install 'glances[web]==5.0.0'`。需 Python ≥3.11 与 ensurepip；缺 `python3-venv` 时 `apt-get install -y python3-venv`（或对应版本包）。PyPI 不通时用 `-i https://mirrors.cloud.tencent.com/pypi/simple` 等镜像，或本机经代理下载 wheel 后 `--upload` 离线安装。
4. **无鉴权**：分享网关已控制访问且会剥离 `Authorization`，Glances 不配 username/password，也不接 edge-helper。Homepage 卡片只做链接。
5. **占位符键**：新增 `GLANCES_*` 到 `/workspace/etc/wb.env` 后 `wbstack reload`；`workbench-api` 启动时缓存 `wb.env`，还需 kill `$WB_STATE_DIR/workbench.pid` 后 `wbstack start`，否则误报 `unknown placeholder`。

## 部署 / 更新步骤（沙箱内）

```bash
# 1) 预检
python3 --version            # 需 >= 3.11
python3 -m venv --help >/dev/null && echo venv-ok
ss -ltn | grep -q ':61208 ' && echo port-busy || echo port-free

# 2) 安装 Glances 5 venv
mkdir -p /workspace/glances
python3 -m venv /workspace/glances/venv
/workspace/glances/venv/bin/pip install --upgrade pip
/workspace/glances/venv/bin/pip install 'glances[web]==5.0.0'
/workspace/glances/venv/bin/glances --version

# 3) 环境文件（600，LF）
cat >/workspace/etc/glances.env <<'EOF'
GLANCES_APP_DIR=/workspace/glances
GLANCES_PORT=61208
GLANCES_BIND=127.0.0.1
GLANCES_CONFIG=/workspace/glances/glances.conf
EOF
chmod 600 /workspace/etc/glances.env

# 4) 上传仓库（本地）
# tar --exclude=.git --exclude=.state --exclude=.zcode -czf .state/wbexec/wbexec.tar.gz .
# python D:/2/wb-connect/client/wbexec.py --url "$LINK" --upload .state/wbexec/wbexec.tar.gz --remote /tmp/wbexec.tar.gz
tar -xzf /tmp/wbexec.tar.gz -C /workspace/workbuddy-exec
chmod 755 /workspace/workbuddy-exec/services/glances/start.sh

# 5) 补齐 wb.env 键并启动
for kv in "GLANCES_HOST=127.0.0.1" "GLANCES_PORT=61208" \
          "GLANCES_APP_DIR=/workspace/glances" "GLANCES_ENV_FILE=/workspace/etc/glances.env"; do
  k="${kv%%=*}"; grep -q "^$k=" /workspace/etc/wb.env || echo "$kv" >> /workspace/etc/wb.env
done
bash /workspace/workbuddy-exec/services/glances/start.sh

# 6) 渲染并热加载 nginx，重启 workbench-api
set -a; . /workspace/etc/wb.env; set +a
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env render
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env reload
kill "$(cat "$WB_STATE_DIR/workbench.pid")" 2>/dev/null || true
python3 "$WB_CONNECT_DIR/bin/wbstack" --config /workspace/etc/wb.env start

# 7) Homepage 卡片（仓库模板只在缺失时 seed，线上文件需手动合并）
# 编辑 /workspace/homepage/config/services.yaml，在「沙箱服务」下加：
#   - Glances:
#       href: /glances/
#       description: 实时系统监控（CPU/内存/进程/网络）
#       icon: mdi-chart-line
# Homepage 热读配置，无需重启。
```

## 验证

```bash
# 本机上游
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:61208/
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:61208/api/5/quicklook   # 200 JSON
# 经 nginx（注意带 Host）
curl -sS -H "Host: <SANDBOX_HOST>" -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/glances/
curl -sS -H "Host: <SANDBOX_HOST>" -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/glances   # 302 /glances/
curl -sS -H "Host: <SANDBOX_HOST>" http://127.0.0.1:3000/glances/api/5/quicklook   # JSON
curl -sS http://127.0.0.1:3000/workbench/api/services | grep -o '"name": "glances"'
# Homepage
curl -sS -H "Host: <SANDBOX_HOST>" http://127.0.0.1:3000/homepage/api/services | grep -o '/glances/'
```

公网（先访问分享链接换 `__wb_rsc` Cookie）：`/glances/` 200、页面引用的静态资源经 `/glances/...` 200、`/glances/api/5/quicklook` 200；`/homepage/api/services` 含 Glances、`/homepage/` 200；`/workbench/api/services` 含 glances；`wbstack status`/`health`/`check` 正常。

## 排障

| 现象 | 原因/解决 |
| --- | --- |
| `/glances/` 502 | 61208 未监听：`tail -50 /workspace/glances/run.log`；`bash services/glances/start.sh`（端口已占则先 kill `run.pid`） |
| `/glances/` 400 `Host ... not allowed` | `GLANCES_OUTPUTS__WEBUI_ALLOWED_HOSTS` 未含 `SANDBOX_HOST`；确认 `start.sh` 已更新并重启进程 |
| 页面 200 但静态资源/API 404 | nginx 未剥离前缀（`proxy_pass` 需带结尾 `/`），或误设了 `url_prefix`；`wbstack render && nginx -t` 后 `reload` |
| API 404 且路径自带 `/glances/api/...` | 同上前缀处理问题，可改用 `url_prefix=/glances/` + 保留前缀方案 |
| 工作台报 `unknown placeholder` | 重启 `workbench-api`（kill `workbench.pid` 后 `wbstack start`） |
| venv/pip 失败 | 确认 Python ≥3.11、`python3-venv` 已装；网络改用镜像或本机代理下载 wheel 上传 |
