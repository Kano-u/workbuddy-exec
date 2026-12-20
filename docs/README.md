# 文档索引

| 文档 | 内容 |
| --- | --- |
| [architecture.md](architecture.md) | **当前架构**：wbexec 作为服务配置仓库（routes.d + hooks.json + boot/bootstrap），依赖 wb-connect 的 nginx 数据面、Go wbexec 控制面与 edge-helper |
| [workbuddy-share-link.md](workbuddy-share-link.md) | WorkBuddy 分享链接机制：网关鉴权、单域名单端口限制、单端口 + 反代多服务方案、发布命令 |
| [dsh.md](dsh.md) | DeepSeek harness（dsh）部署：Node 24、`@deepseek-ai/dsh`、wb2api 模型接入；`/dsh/` 由 nginx 路由 + edge-helper 自动登录 |
| [workbuddy2api.md](workbuddy2api.md) | **旧架构参考**（Python `combined_server.py` 时代）：wb2api 面板/网关、鉴权链路与历史入口；新部署以 architecture.md 为准 |
| [nexttodo.md](nexttodo.md) | **旧架构参考**：NextTodo 接入记录（当前配置未部署 NextTodo） |

通用基础设施（nginx 模板、Go wbexec/edge-helper、wbstack、钩子引擎）文档在 wb-connect 仓库：
`connect/README.md`（Go 模块、钩子字段、控制接口 API）与 `docs/architecture.md`（数据面、渲染、启动/看护）。

可执行的完整步骤与排障表在 `.agents/skills/` 中：

| Skill | 用途 |
| --- | --- |
| `.agents/skills/dsh-deploy/SKILL.md` | 安装/更新 dsh 并暴露 `/dsh/`（nginx + edge-helper 自动登录） |
| `.agents/skills/workbuddy2api-deploy/SKILL.md` | **旧架构参考**：wb2api-panel + `combined_server.py` 合并代理 |
| `.agents/skills/nexttodo-deploy/SKILL.md` | **旧架构参考**：NextTodo（当前配置未部署） |
| `.agents/skills/cloudflare-worker-gateway/SKILL.md` | Cloudflare Worker 网关与命名隧道（仅直连/EasyTier 不可用时） |
| `.agents/skills/easytier-deploy/SKILL.md` | EasyTier 虚拟网（备用入口） |
| `.agents/skills/glances-deploy/SKILL.md` | 部署/更新 Glances 5（`/glances/` 剥离前缀反代，Homepage 卡片） |
| `.agents/skills/openlist-139yun-config/SKILL.md` | 配置 OpenList 中国移动云盘 139Yun（新的个人盘 + 账号密码回退，ego 浏览器取 Cookie，管理 API 写入） |

现网真实域名、密钥与分享码不提交仓库，保存在 `.state/`（已 gitignore）：
`cloudflare/cloudflare-local.md`、`cloudflare/tunnel-local.md`、`cloudflare/wrangler.local.toml`、`nexttodo/nexttodo-local.md`。
文档中的 `<YOUR_DOMAIN>`、`<WB_DOMAIN>`、`<NEXTTODO_DOMAIN>`、`<DSH_DOMAIN>`、`<DSH_DIRECT_DOMAIN>`、`<SANDBOX_HOST>`、`<YOUR_SHARE_CODE>`、`<YOUR_API_KEY>` 等均为占位符。
