# rustdesk-server（沙箱自建 RustDesk 中转）

在沙箱 `/workspace/rustdesk-server` 运行 RustDesk 服务端 `hbbs`（21115/21116/21118）和 `hbbr`（21117/21119），供 Windows PC 与 Android 手机上的 RustDesk 客户端经 WorkBuddy 分享网关的 **WebSocket** 通道中转，不依赖 EasyTier，也不暴露裸端口到公网。

## 入口

| 网关路径 | 上游 | 用途 |
| --- | --- | --- |
| `/rustdesk-id?sharecode=...` | `hbbs` WebSocket 21118 | ID/会合（RegisterPk、PunchHole、OnlineRequest 等） |
| `/rustdesk-relay?sharecode=...` | `hbbr` WebSocket 21119 | 中继数据流（uuid 配对） |

路由见 `services/routes.d/rustdesk-server.conf`，服务由 `services/rustdesk-server/start.sh` 拉起，环境 `/workspace/etc/rustdesk-server.env`（`RUSTDESK_SERVER_RELAY_HOST`、`RUSTDESK_SERVER_HBBS_PORT`、`RUSTDESK_SERVER_HBBR_PORT`、`RUSTDESK_SERVER_DATA_DIR`），数据/密钥在 `/workspace/rustdesk-server/data/`（公钥 `id_ed25519.pub`）。

## 客户端配置（PC 与手机相同）

- 打开 “使用 WebSocket / Use WebSocket”（`allow-websocket = 'Y'`）
- ID/会合服务器：`wss://<SANDBOX_HOST>/rustdesk-id?sharecode=<sharecode>`
- 中继服务器：`wss://<SANDBOX_HOST>/rustdesk-relay?sharecode=<sharecode>`
- API 服务器：留空
- Key：`/workspace/rustdesk-server/data/id_ed25519.pub` 的内容

## 为什么需要补丁

OSS 版 rustdesk-server 1.1.16 的 `hbbs` 在 TCP/WebSocket 连接上收到 `RegisterPk` 只会返回 `NOT_SUPPORT`（完整 WebSocket 注册是 RustDesk Server Pro 的功能，见上游 PR #657）。`ws-registration.patch` 对 `src/rendezvous_server.rs` 做以下修改：

- 允许 WebSocket 客户端完成 `RegisterPk` 注册，并保活（10 秒空帧心跳、空闲刷新 last_reg_time、断线清理）
- 保留 nginx/网关后的真实临时端口作为连接 key，避免多个客户端在 `127.0.0.1:0` 冲突
- 让 `RequestRelay`/`PunchHoleRequest`/`RelayResponse` 等经已保存的 WebSocket sink 投递（WS 客户端强制走中继）

## 重新构建（沙箱内）

```bash
# 1. 准备源码：rustdesk-server 1.1.16 + hbb_common commit 83419b6549636ee39dacef7776c473f5802e08d6
#    放到 /workspace/rustdesk-server/src，hbb_common 放到 src/libs/hbb_common
# 2. 应用补丁
cd /workspace/rustdesk-server/src
patch -p1 < /workspace/workbuddy-exec/services/rustdesk-server/ws-registration.patch
# 3. 编译并替换（原版备份为 hbbs.orig）
CARGO_PROFILE_RELEASE_LTO=off CARGO_PROFILE_RELEASE_CODEGEN_UNITS=4 \
  cargo build --release --bin hbbs --locked
pkill -f '^/workspace/rustdesk-server/hbbs( |$)'
cp target/release/hbbs /workspace/rustdesk-server/hbbs
bash /workspace/workbuddy-exec/services/rustdesk-server/start.sh
```
