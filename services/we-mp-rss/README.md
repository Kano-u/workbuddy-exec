# WeRSS（we-mp-rss）

- 上游：`https://github.com/Kano-u/we-mp-rss` 分支 `deploy/rss-subpath`（web_ui 以 `/rss/` 为 base 构建）。
- 应用目录：`/workspace/we-mp-rss`（源码 + `venv/` Python 3.13 + `config.yaml` + `data/`）。
- 运行：`services/we-mp-rss/start.sh` 拉起 `venv/bin/python main.py -job True -init True`，监听 `127.0.0.1:8001`。
- 路由：`services/routes.d/weress.conf`，`/rss/` 剥离前缀转发；nginx 无条件注入长期管理员 JWT
  （`WEMP_ADMIN_JWT` 仅在云端 `/workspace/etc/wb.env`），前端路由守卫已改为直接验证注入令牌，免登录。
- 授权定时刷新：`WEMP_AUTH_REFRESH=True`（`start.sh` 通过 `env "WE_RSS.AUTH=True"` 传给进程，因 shell 不能直接导出带点变量名）；
  `driver/auth.py` 每天 09:23 执行 `switch_account()`，先用已保存 token/cookie 重开公众平台刷新会话（`driver/success.py` 启动时从 `wx.lic` 过期时间恢复登录态，重启后仍显示已授权）。
- 环境：`/workspace/etc/wemp.env`（`SECRET_KEY`、`USERNAME`/`PASSWORD`、`RSS_BASE_URL`、`HOST`、`BROWSER_TYPE=chromium`、
  `CHROME_EXECUTABLE_PATH=/usr/bin/google-chrome`、`REDIS_SERVER_ENABLED=False`、`REDIS_URL=`）。
- 浏览器抓取：沙箱自带 `/usr/bin/google-chrome`，Playwright 复用本地 Chrome，无需下载 Playwright 浏览器。
- 重建前端：在分支 `deploy/rss-subpath` 的 `web_ui/` 执行 `npm run build`，将 `dist/*` 覆盖到 `static/`。
- 微信扫码登录走 `driver/wx.py` 的 Playwright 流程（`apis/auth.py` 显式导入 `driver.wx.WX_API`），登录页必须 `PlaywrightController(apply_anti_crawler=False)`，否则反爬请求头让微信登录页白屏、二维码超时；同时包含 fork main 的 `15e8c069`（登录后可能跳 `/wxamp/...`，按任意带 token 页面判成功，锁按 PID/时间戳）。
- 额外本地补丁（在 `deploy/rss-subpath` + fork main 修复之上，见 `weress-cloud.patch`）：`main.py` 支持 `HOST`；`apis/task_queue.py` WebSocket 回退读
  `Authorization`；`driver/playwright_driver.py` 在 `BROWSER_TYPE` 显式指定时也初始化本地 Chrome 路径；
  `web_ui/src/router/index.ts` 无本地 token 时直接 `verifyToken()`（依赖网关注入 JWT 实现免登录）。
- 采集通道（2026-12-21 实测定稿）：`gather.model=web` 经公众号平台 `appmsgpublish` 接口持续返回 `200013 freq control`
  （重试 3 次仍失败），不可用；实际走 **微信读书通道 `weread_mp`**。
  - 授权：Web UI「微信读书管理」扫码（`GET /api/v1/wx/weread/qr/code` + 轮询 `/qr/status`），Cookie 写入
    `/workspace/we-mp-rss/data/wx.lic` 的 `weread_data.accounts[]`（仅云端数据，不入库）；当前账号 vid `423162409`。
  - 公众号 feeds 的 id 形如 `MP_WXS_<biz>`（faker_id 为 `Mz...` base64）；`jobs/mps.py` 的 `do_job()` 会把这些 feed
    自动路由到 `MpsWereadMP`（无需改 `gather.model`）。
  - 列表接口 `/web/mp/articles` 对新登录账号返回 `errCode -2041`（需浏览器 `x-wrpa` 签名），代码自动回退
    `/api/mp/cover`：每次每号只取**最新 1 篇**（按 `articles` 已入库判断增量，不重复入库）。若同一轮询周期内某号发布
    2 篇以上，只能捕获最新一篇；需要更及时可调高轮询频率或后续接入签名列表接口。
  - 正文：文章入库时 `has_content=0`，由 `gather.content_auto_check=True` / `content_auto_interval=59` 的自动补抓任务
    （cron `*/59 * * * *`，每小时 :00 与 :59）补齐；补正文直接抓 `mp.weixin.qq.com/s/...` 页面，可用。
  - 定时采集任务：`message_tasks` 表记录「三公众号定时采集」（`message_type=1`、`web_hook_url=""`、`cron_exp="0 * * * *"`、
    `mps_id` 为三个 `\{"id","mp_name"\}` 的 JSON 数组），覆盖青春东华DHU / 东华纺织 / 东华纺织人；建任务或改 cron 后调用
    `PUT /api/v1/wx/message_tasks/job/fresh` 重载调度器。
  - 微信读书 Cookie 过期后需重新扫码授权（当前无自动刷新代理）；每日 09:23 的公众号平台授权刷新任务只维护 `wx.lic`
    的平台 token，与 weread 通道无关。
  - Token 刷新脚本：`services/we-mp-rss/refresh_weread_token.py`（云端路径 `/workspace/we-mp-rss/scripts/refresh_weread_token.py`），
    读取 `data/wx.lic` 的 `weread_data.accounts[].cookie`，调用 `/web/login/renewal` 续期并用真实接口校验后原子写回
    （备份 `data/wx.lic.bak`），输出 `REFRESH_OK` 或 `REFRESH_FAILED`；可在沙箱内用
    `venv/bin/python scripts/refresh_weread_token.py` 执行。
