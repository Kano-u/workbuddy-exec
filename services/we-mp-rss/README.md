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
