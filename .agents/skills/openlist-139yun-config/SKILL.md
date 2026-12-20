---
name: openlist-139yun-config
description: 在 OpenList 中配置、修复和验证中国移动云盘（139Yun）存储：按官方推荐使用「新的个人盘 personal_new + 账号密码回退」，通过 ego 浏览器登录 mail.10086.cn 并读取 HttpOnly Cookie（Os_SSo_Sid、RMKEY），填入 MailCookies，调用 OpenList 管理 API 写入存储，让驱动自动生成并持久化 Authorization。当用户要求配置 OpenList 139 云盘/移动云盘、修复 storage 状态 `authorization has expired` / `username, password or mail_cookies is empty` / `RMKEY not found in MailCookies`、处理 `139 Mail SMS verification code sent`、或读取 mail.10086.cn Cookie 时使用。
---

# OpenList 中国移动云盘（139Yun）配置

依据文档：<https://doc.oplist.org.cn/guide/drivers/139>
2026-12-20 实测环境：OpenList 4.2.6（Windows/scoop），驱动 `139Yun`，`ego-browser` 读 Cookie。

## 最终配置（官方推荐：长期使用）

存储 `addition`（JSON）关键字段：

| 字段 | 值 | 说明 |
| --- | --- | --- |
| `type` | `personal_new` | 新的个人盘 |
| `username` | 手机号 | 与 `password` 必须成对填写 |
| `password` | 139 邮箱密码 | 密码回退登录 |
| `mail_cookies` | `k=v; k=v` 单行 Cookie Header | 来自 `mail.10086.cn`，必须含 `Os_SSo_Sid` 与 `RMKEY` |
| `root_folder_id` | `/` 或留空 | 根目录 |
| `authorization` | `""`（先清空） | 保存后驱动会自动生成并持久化；不要带 `Basic ` 前缀 |
| `sms_code` | `""` | 仅触发短信风控时临时填写 |
| `cloud_id` / `user_domain_id` / `link_id` | 留空 | 文档要求 |

保存后驱动会执行初始化：用 Cookie 快速登录 → 失败则账号密码登录 → 生成新的 `Authorization`，通过 `op.MustSaveDriverStorage(d)` 持久化。成功后 `status` 变为 `work`，`addition.authorization` 会自动变为非空。这就是“持久化生成的授权，并在可行时自动续期”的机制。

## 驱动源码关键逻辑（排障依据）

OpenList `drivers/139/util.go`：

- `validateAndInitCredentials()`：
  - `Authorization` 为空时，若 `MailCookies` 同时含 `Os_SSo_Sid`、`RMKEY`，先 `tryFastLoginWithCookies()`，失败再 `loginWithPassword()`。
  - `Authorization` 不能带 `Basic ` 前缀；`MailCookies` 必须是 `k=v; k=v` 形式；`username`/`password` 必须成对。
- `loginWithPassword()` → `step1_password_login`：POST `https://mail.10086.cn/Login/Login.ashx`，携带 `Cookie: <MailCookies>`，密码为 `sha1("fetion.com.cn:"+password)`。遇到风控 `MW0016` 时驱动自动发短信、保存存储，并返回错误：
  `139 Mail SMS verification code sent; fill sms_code and save the storage again`。之后需填写 `sms_code` 再保存，驱动执行 `verifySMSCode`。
- `step2_get_single_token`：要求 `MailCookies` 中存在 `RMKEY=`，否则报错 `RMKEY not found in MailCookies`。
- `step3`：生成新的 `Authorization` 并调用 `op.MustSaveDriverStorage(d)` 写回数据库，后续自动续期依赖此持久化授权。

## 操作步骤

### 1. 用 ego 浏览器登录 mail.10086.cn

优先用用户已登录的 ego 浏览器；没有则新建任务空间：

```js
const task = await createTaskSpace("openlist 139 mount");
const p = task.page("p1");
await p.goto("https://mail.10086.cn/");
```

- 登录页用账号密码登录；若弹出短信风控（“安全登录验证”），点击“获取验证码”，然后由用户输入短信验证码。按 ego-browser 规范：先 `await task.handOff()`，等用户确认“已经登录”后再 `takeOverTaskSpace`。
- 登录成功标志：最终跳转到 `https://appmail.mail.10086.cn/...`，页面文本包含“邮件/收件箱”等。
- `document.cookie` 看不到 `Os_SSo_Sid`/`RMKEY`（它们 `HttpOnly`），必须用 CDP `Network.getAllCookies` 读取。

### 2. 允许 ego-browser 读取 Cookie（临时）

`await p.cdp("Network.getAllCookies")` 默认被拦截，报错：

```text
Error: Reading cookies is not allowed. To allow it, enable ego://flags/#allow-ego-node-cdp-cookie-reads and relaunch the browser.
```

开启方式（仅为本任务临时开启，完成后必须还原）：

1. 在任务空间打开 Chrome flag 页面（不是 `ego://flags/...`，该 scheme 会报 `net::ERR_UNKNOWN_URL_SCHEME`）：

   ```js
   await p.goto("chrome://flags/#allow-ego-node-cdp-cookie-reads");
   ```

   该页面是 shadow DOM，`page.evaluate` 读 `body.innerText` 可能为空，但 `page.snapshot()` 可用。

2. 将下拉框设为 Enabled（必须传对象，传字符串 `"1"` 会报 TypeError）：

   ```js
   await p.selectOption(
     'loc=role:combobox[name="Allow cookie reads over the Node CDP bridge"]',
     { index: 1 }
   );
   ```

3. 必须真正重启浏览器进程。页面底部的“重新启动”按钮（shadow DOM 中 `<cr-button id="experiment-restart-button">`）点击后可能不生效；判断标准是进程启动时间：

   ```powershell
   Get-CimInstance Win32_Process -Filter "name='ego.exe'" |
     Where-Object { $_.CommandLine -notmatch '--type=' } |
     Select-Object ProcessId,CreationDate,CommandLine
   ```

   可靠做法：结束主进程树，再启动 `ego.exe`：

   ```bash
   taskkill //PID <主进程PID> //T //F
   cmd //c start "" "C:\\Program Files\\Citro Labs\\ego lite\\Application\\ego.exe"
   ```

   注意：
   - ego 任务空间不随浏览器重启恢复，旧的 `createTaskSpace` 空间会丢失，需要重新 `createTaskSpace`。
   - 登录 Cookie 会保留（实测 `session=true` 的 `Os_SSo_Sid`/`RMKEY` 重启后仍在），重新打开 `https://mail.10086.cn/` 会自动登录。
   - 开启状态保存在 `C:/Users/Kano/AppData/Local/Citro Labs/ego lite/User Data/Local State` 的 `browser.enabled_labs_experiments: ["allow-ego-node-cdp-cookie-reads@1"]`。

4. 重启后重新创建任务空间、打开 `https://mail.10086.cn/`，确认仍处于登录状态。

### 3. 提取 MailCookies

```js
const { cookies } = await p.cdp("Network.getAllCookies");
const now = Date.now() / 1000;
const host = "mail.10086.cn";
const domainMatch = (cd) => {
  const d = cd.replace(/^\./, "");
  return host === d || host.endsWith("." + d);
};
const matched = cookies.filter(c =>
  c.domain.includes("10086.cn") &&
  (c.expires === -1 || c.expires > now) &&
  domainMatch(c.domain) &&
  "/".startsWith(c.path || "/")
);
const uniq = new Map();
for (const c of matched.sort((a, b) => (b.path || "/").length - (a.path || "/").length)) {
  if (!uniq.has(c.name)) uniq.set(c.name, c.value);
}
const header = [...uniq].map(([k, v]) => `${k}=${v}`).join("; ");
// 必须同时包含：
// header.includes("Os_SSo_Sid=") && header.includes("RMKEY=")
fs.writeFileSync("<临时目录>/mailcookies.txt", header, "utf8");
```

关键坑：

- **不要过滤 `c.secure`**：实测 `mail.10086.cn` 的 Cookie（含 `Os_SSo_Sid`、`RMKEY`）都是 `secure=false`；加了 `c.secure` 会得到空 header。
- 域名既有 host-only `mail.10086.cn`，也有 `.mail.10086.cn`；上面 `domainMatch` 两者都匹配。
- 按 path 从长到短去重同名 Cookie，模拟浏览器发送顺序。
- 不要打印 Cookie 值，不要提交到仓库或写进最终回复；临时文件用完删除。

### 4. 调用 OpenList 管理 API 写入配置

1. 取 admin token。`openlist admin token` 会先输出 INFO 日志，最后一行是 `Admin token: <token>`，必须只取冒号后的值（包含前缀会导致 `401 token is invalidated`）：

   ```bash
   TOKEN=$(openlist admin token 2>/dev/null | grep -o 'Admin token: .*' | sed 's/^Admin token: //' | tr -d '\r')
   ```

   请求头使用 `Authorization: <token>`（不是 `Bearer`）。

2. 列出存储，按 `mount_path`（如 `/移动云`）或 `driver: 139Yun` 找到目标：

   ```bash
   curl -s -H "Authorization: $TOKEN" http://127.0.0.1:5244/api/admin/storage/list
   ```

   返回结构：`{ "code": 200, "message": "success", "data": { "content": [ ... ] } }`。每个存储的 `addition` 是 JSON 字符串。

3. 构造更新对象并 POST `/api/admin/storage/update`（完整存储对象，`addition` 仍是 JSON 字符串）：

   ```python
   import json
   a = json.loads(storage["addition"])
   a["mail_cookies"] = open("mailcookies.txt", encoding="utf-8").read().strip()
   a["authorization"] = ""      # 清掉旧/过期授权，让驱动重新快速登录并生成
   a["sms_code"] = ""
   a["type"] = "personal_new"
   a["root_folder_id"] = "/"
   # 保留已有 username / password；不要把密码/日志打印出来
   storage["addition"] = json.dumps(a, ensure_ascii=False, separators=(",", ":"))
   ```

   ```bash
   curl -s -X POST -H "Authorization: $TOKEN" -H "Content-Type: application/json" \
     --data-binary @update.json http://127.0.0.1:5244/api/admin/storage/update
   # 期望 {"code":200,"message":"success","data":null}
   ```

   保存时 OpenList 会自动触发驱动初始化。再次 `storage/list` 检查：
   - `status` 应为 `work`
   - `addition.authorization` 变为新的非空值（驱动已持久化）
   - `addition.mail_cookies` 非空

### 5. 验证可用

```bash
curl -s -X POST -H "Authorization: $TOKEN" -H "Content-Type: application/json" \
  -d '{"path":"/移动云","password":"","page":1,"per_page":20,"refresh":true}' \
  http://127.0.0.1:5244/api/fs/list
```

期望 `code: 200` 且 `data.content` 返回目录/文件；实测返回 6 个目录（`我的应用收藏`、`备份`、`139邮箱`、`AI空间` 等）。刷新 OpenList 前端也能看到挂载正常。

### 6. 收尾与安全清理

- 删除临时文件：`mailcookies.txt`、`update.json`、`storage list` 导出文件等。
- 还原 ego 浏览器实验开关：先结束 ego 浏览器主进程树，再把 `User Data/Local State` 中 `browser.enabled_labs_experiments` 里的 `allow-ego-node-cdp-cookie-reads@1` 移除（保持 JSON 其他字段不变），重新启动 `ego.exe`。开启期间任何 agent 脚本都能读浏览器 Cookie，不应长期留在开启状态。
- 不把 Cookie、密码、admin token 写入 skill、仓库 `.state/` 或回复中。

## 故障排查

| 现象 | 原因 / 处理 |
| --- | --- |
| `status: authorization has expired; password login failed: username, password or mail_cookies is empty` | `mail_cookies` 为空或账号未填；按步骤 3 重新取 Cookie，并在 `addition` 填 `mail_cookies`、`username`、`password`。 |
| `139 Mail SMS verification code sent; fill sms_code and save the storage again` | 账密登录触发短信风控。驱动已发短信并保存状态；向用户要短信验证码，填入 `addition.sms_code` 后再次保存存储（尽快），驱动会验证并继续生成授权。 |
| `RMKEY not found in MailCookies` | Cookie Header 缺 `RMKEY`：确认浏览器已真正登录 `mail.10086.cn`、Cookie 未过期、过滤时没误加 `c.secure`、域名匹配没漏 `.mail.10086.cn`。 |
| `401 token is invalidated` | 取 token 时把 INFO 日志或 `Admin token: ` 前缀一起带进去了；只保留冒号后的 token，且不要加 `Bearer `。 |
| `Network.getAllCookies` 报 `Reading cookies is not allowed...` | 需要开启 flag 并真正重启；见步骤 2。确认进程 `CreationDate` 已更新，不要只点页面上的“重新启动”。 |
| `page.goto("ego://flags/...")` 报 `ERR_UNKNOWN_URL_SCHEME` | 改用 `chrome://flags/#allow-ego-node-cdp-cookie-reads`。 |
| flags 页 `page.evaluate` 取不到文本 | chrome:// 页面使用 shadow DOM，改用 `page.snapshot()`；`selectOption` 用 `{ index: 1 }`。 |
| 重启后旧的 task space 找不到 | ego 任务空间不随重启恢复，重新 `createTaskSpace` 并打开邮箱；登录 Cookie 会保留。 |
| 保存后 `status` 仍不是 `work` | 读取新的 `status` 文本定位：旧 `authorization` 未清空、`mail_cookies` 不是 `k=v; k=v` 单行、`username`/`password` 不成对，或触发了短信风控需填 `sms_code`。 |

## 长期维护说明

- 正常状态下驱动会持有持久化 `Authorization` 并自动续期；`MailCookies` + 账号密码作为快速登录与回退。
- 当 Cookie 过期或授权失效，驱动会再次尝试快速登录/密码登录；若再次遇到短信风控，在 OpenList 存储编辑页填写 `sms_code` 并保存即可。
- 只在确实需要重新取 Cookie 时才重复步骤 2–3；不要把浏览器 Cookie 权限开关长期开启。
