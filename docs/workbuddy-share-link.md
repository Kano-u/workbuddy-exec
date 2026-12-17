# WorkBuddy 分享链接机制

> 围绕 `workbuddy-exec` 的部署与分享，记录 WorkBuddy 分享链接的通用机制（不含真实密钥；
> 现网链接与分享码保存在 `.state/`，不提交仓库）。

## 一、整体链路

```
持有链接的一方
   │  GET 分享链接（带 ?sharecode=...）→ 网关校验，下发 __wb_rsc Cookie
   ▼
WorkBuddy 分享链接网关（鉴权 + 反向代理）
   ▼
沙箱 127.0.0.1:3000 上的 workbuddy-exec 服务
   ▼
bash -lc "<cmd>" → 返回 JSON（stdout / stderr / exit_code）
```

## 二、关键机制

1. **发布动作**：把沙箱里某个端口的 HTTP 服务注册成一个在线应用，网关分配一个固定域名。
   重复发布会复用同一个链接，背后的内容被覆盖。
2. **`?sharecode=...` 是访问凭据**：它是链接的一部分，不是可删的装饰参数。首次打开链接时网关校验它，
   通过后写入 `__wb_rsc` Cookie；后续请求带上该 Cookie 才能被转发到沙箱。
3. **网关做访问控制**：服务本身监听 `0.0.0.0:3000`，但设计上不直接对公网暴露，
   而是靠网关拦截鉴权后再转发。所以拿到完整链接（含 sharecode）才等于拿到访问权。
4. **拿到链接 = 拿到沙箱的 root 命令执行权**：服务提供 `/__exec`（执行任意命令），
   v0.2.0 还增加了 `/__upload`、`/__download`，均以 root 运行。链接只能发给可信对象。
5. **进程保活**：服务是沙箱里的普通进程，沙箱休眠时可能被回收，必要时需重启。
   （合并服务由 `/workspace/boot-services.sh` watchdog 拉起 EasyTier/wb2api/dsh；
   `workbuddy-exec` 本身由发布机制的启动命令保持。）

## 三、一个域名能绑定多个端口吗？

**不能。** 一个分享链接（域名）只能绑定一个端口。这是发布机制的设计约束，不是底层网络限制。
发布脚本里有三处“单端口”硬约束：

- 发布请求体的 `releaseConfig` 只有一个 `port` 字段：
  `{ port, skipFork, appName, useAppNameAsDomain, expire }`。
- 自启动配置是单条记录：`app: [{ name: 'app', port, cmd }]`，一个进程对应一个端口。
- 域名由 `appName` 决定，而 `appName` 从沙箱 `runtimeId` 派生（`useAppNameAsDomain: true`）。
  因此每个沙箱只有一个稳定域名；重复发布会覆盖同一链接，不会生成第二个域名。

### 变通方案：单端口 + 反向代理

在被发布的那个端口上跑一个按路径分发的反向代理，把不同路径转发到不同本地端口：

```
同一域名 → 网关 → :3000 反向代理 ┬→ /app1 → :3001（服务 A）
                                └→ /app2 → :3002（服务 B）
```

对外仍是一个域名一个端口，多个服务藏在代理后面按路径路由。
本仓库新架构用 nginx 做这个前端（旧的 `combined_server.py` 已删除）：
`/dsh/*` → 127.0.0.1:3080，`/v1`、`/panel/*` → 127.0.0.1:7863，
控制接口 → 127.0.0.1:3101（wbexec）、鉴权 helper → 127.0.0.1:3102（edge-helper），
公网仍只暴露 3000 端口。

### 想要多个独立域名

做不到——域名由沙箱的 `runtimeId` 唯一派生，一个沙箱只有一个。
多个独立域名需要多个沙箱分别发布。

## 四、常用命令备查

```bash
# 部署 / 启动 nginx + Go 服务（首次会安装 nginx、写配置、构建二进制）
SANDBOX_HOST=<SANDBOX_HOST> PUBLIC_SCHEME=https \
  bash /workspace/workbuddy-exec/scripts/bootstrap.sh

# 已有配置时重启
python3 /workspace/wb-connect/bin/wbstack --config /workspace/etc/wb.env restart

# 发布（入口用启动看护脚本，会拉起 nginx、Go 服务与可选上游）
node /root/.codebuddy/skills/sites/scripts/publish.js \
  --dir /workspace/workbuddy-exec --port 3000 --language python \
  --install-cmd "" --start-cmd "bash scripts/boot.sh watch"
# 验证线上版本（用真实分享链接替换占位符）
curl -sS -c /tmp/wb.cookies "https://<SANDBOX_HOST>/?sharecode=<SHARE_CODE>" -o /dev/null
curl -sS -b /tmp/wb.cookies "https://<SANDBOX_HOST>/healthz"
```

## 五、安全与使用规则

- `?sharecode=...` 必须完整保留，不能删减。
- 该链接等同于沙箱 root 远程执行权限，用完可下线；不要写进公开文档或提交到仓库。
- 现网分享链接、分享码见 `.state/`（已 gitignore）；文档和代码中一律用
  `<SANDBOX_HOST>`、`<SHARE_CODE>` 占位。
- 入口优先级见 `AGENTS.md`：直连分享链接 > EasyTier 虚拟网 > 隧道/自定义域名（后者默认不用）。
