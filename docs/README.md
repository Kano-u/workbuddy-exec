# 文档索引

| 文档 | 内容 |
| --- | --- |
| [workbuddy2api.md](workbuddy2api.md) | 总览：沙箱 3000 端口的合并架构、全部公网入口、鉴权链路、当前部署情况与重新部署 |
| [nexttodo.md](nexttodo.md) | NextTodo 部署与接入：网页端、MCP（命名隧道 / 直连）、WebSocket、安卓数据迁移 |
| [dsh.md](dsh.md) | DeepSeek harness（dsh）部署：Node 24、`@deepseek-ai/dsh`、wb2api 模型接入、`/dsh/` 反代与免 token 自动登录、独立域名入口 |

可执行的完整步骤与排障表在 `.agents/skills/` 中：

| Skill | 用途 |
| --- | --- |
| `.agents/skills/workbuddy2api-deploy/SKILL.md` | 部署 wb2api-panel + 3000 合并代理（`combined_server.py`） |
| `.agents/skills/nexttodo-deploy/SKILL.md` | 部署 NextTodo、Worker 转换、MCP 接入 |
| `.agents/skills/cloudflare-worker-gateway/SKILL.md` | Cloudflare Worker 网关与命名隧道（绕过 WAF） |
| `.agents/skills/dsh-deploy/SKILL.md` | 安装/更新 dsh 并暴露 `/dsh/` |

现网真实域名、密钥与分享码不提交仓库，保存在 `.state/`（已 gitignore）：
`cloudflare-local.md`、`nexttodo-local.md`、`tunnel-local.md`、`wrangler.local.toml`。
文档中的 `<YOUR_DOMAIN>`、`<WB_DOMAIN>`、`<NEXTTODO_DOMAIN>`、`<DSH_DOMAIN>`、`<DSH_DIRECT_DOMAIN>`、`<SANDBOX_HOST>`、`<YOUR_SHARE_CODE>`、`<YOUR_API_KEY>` 等均为占位符。
