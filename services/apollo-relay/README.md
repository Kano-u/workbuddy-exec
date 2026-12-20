# Apollo/Moonlight relay (wstunnel over the share gateway)

PC 上的 Apollo（Sunshine fork）和手机上的 Moonlight 通过沙箱中转，不依赖 EasyTier。

## 架构

- 沙箱：`services/apollo-relay/start.sh` 启动 `wstunnel server`（`ws://127.0.0.1:21130`），
  nginx 路由 `/apollo-relay` 把分享网关的 WebSocket 升级转给它（`services/routes.d/apollo-relay.conf`）。
- PC：运行 `scripts/apollo-relay-pc.ps1`（或 `.cmd`），`wstunnel client` 主动连网关，用
  `-R` 反向隧道把 Apollo 的端口挂到沙箱回环：
  - TCP 47984（HTTPS）、47989（HTTP）、48010（RTSP）
  - UDP 47998（视频）、47999（控制）、48000（音频）、48002（麦克风）
- 手机：root 下运行 `scripts/apollo-relay-phone.sh`，在回环接口上使用专用地址
  `10.66.66.2/32`（不要占用 EasyTier 的 `10.26.26.2`，否则 EasyTier 访问 PC 会命中手机本机回环），
  并用 `-L` 把该地址的 7 个 Apollo 端口转发到沙箱回环的对应端口。Moonlight 里把 PC 地址设为
  `10.66.66.2`（端口 47989）并重新配对一次。
- 鉴权：分享网关要求 `?sharecode=...` 或 `__wb_rsc` Cookie。两个 `wstunnel client` 用
  `--http-headers-file` 发送登录分享链接换来的 `Cookie: __wb_rsc=...`（Cookie 有效期 30 天）。

## wstunnel 二进制

服务端与客户端均使用 [erebe/wstunnel](https://github.com/erebe/wstunnel) v11.1.0：
- 沙箱：`/workspace/apollo-relay/wstunnel`（`linux_amd64`）
- PC：`scripts/apollo-relay-pc.ps1` 默认读取 `.state/apollo-relay/pc.env` 的 `WSTUNNEL_EXE`
- 手机：`/data/data/com.termux/files/home/wstunnel`（`android_arm64`）

`wstunnel` 只做字节/数据报转发，WebSocket/TLS 走沙箱分享网关；UDP 会封装在 WS/TCP 上，
因此延迟受两段“终端↔网关↔沙箱”路径叠加影响（实测两段合计约 130–150 ms RTT，吞吐约 11 MB/s）。

分享网关对“尚未完成 101 升级的挂起 HTTP 请求”约 30 秒超时，因此 wstunnel 的反向控制连接会
每 30 秒重连一次；沙箱侧端口监听保持绑定，实测跨重连周期的连续探测 0 失败（约 76 ms 往返）。

## 使用

1. 沙箱：`services/apollo-relay/start.sh` 已由 `scripts/boot.sh` 拉起。
2. PC：配置 `.state/apollo-relay/pc.env`（`APOLLO_RELAY_SHARE_URL`、`WSTUNNEL_EXE`），运行
   `scripts\apollo-relay-pc.cmd -Background`（或 `powershell ... scripts\apollo-relay-pc.ps1` 前台）。
3. 手机（root / Termux 后台脚本管理器）：二进制 `/data/data/com.termux/files/home/wstunnel`，
   启动脚本 `/data/data/com.termux/files/home/apollo-relay-phone.sh`（仓库中为 `scripts/apollo-relay-phone.sh`），
   配置 `/data/data/com.termux/files/home/apollo-relay.env`（`APOLLO_RELAY_SHARE_URL`、
   `APOLLO_RELAY_LOCAL_IP=10.66.66.2`）。管理器直接运行：
   `sh /data/data/com.termux/files/home/apollo-relay-phone.sh`
   （前台运行，非 root 时脚本自动 `su -c` 提权；每次启动重新换取 Cookie 并确保 `10.66.66.2/32` 在 `lo` 上）。
   停止时由管理器结束进程即可；彻底清理回环地址用 `su -c 'ip addr del 10.66.66.2/32 dev lo'`。
