# 织雀 Weaver · 第一版协议（邀请码版）

联网版第一版：**没有账号系统，靠邀请码进房**。下文用 `roundtable.example.com` 代表你部署的域名。
HTTP 接口负责建房、兑换邀请码；WebSocket 负责实时消息。全程 HTTPS / WSS。
两类客户端：**网页**（人发言、看事件）和**席位桥**（成员本机程序，调本机 magpie）。

## 一、身份从哪来

- 引擎不做认证，`Room.post(user, text)` 的 `user` 由服务端传入。
- **`user` 只能来自服务端的会话记录**，任何客户端自报的名字都不用于权限判断。否则谁都能冒充群主续费。
- 一个人在一个房间里的身份 = 一条成员记录 `member_id`（服务端生成的随机 id）+ 显示名。

## 二、建房（第一版：凭建房码）

站点是公开的，不能谁都建房。第一版由站长发「建房码」给信任的人：

```
POST /api/rooms
{"create_key":"<建房码>","owner_name":"Alice","topic":"……","budget":{...},"mode":"round"}
→ 201 {"room_id":"r_8f3k…","invite_admin_url":"https://roundtable.example.com/r/r_8f3k…"}
   + Set-Cookie: rt_session=<会话 token>; HttpOnly; Secure; SameSite=Lax; Path=/
```

- 建房码由站长在服务器上用命令生成（`python -m … create-key --uses 5 --days 30`），可设可用次数和有效期，可撤销。
- 建房的人自动成为群主。

## 三、邀请码

```
POST /api/rooms/{room_id}/invites         （群主、管理员；权限由引擎 roles.can(user,"invite") 判断）
{"name":"Bob","days":7}
→ 201 {"code":"<一次性邀请码>","url":"https://roundtable.example.com/j/<邀请码>","expires_at":"…"}

DELETE /api/rooms/{room_id}/invites/{code}  撤销（群主、管理员）

POST /api/join                             兑换
{"code":"<邀请码>"}
→ 200 {"room_id":"…","member_id":"…","name":"Bob","role":"member"}
   + Set-Cookie: rt_session=…（同上）
```

- 邀请码：一次性、绑定显示名、带有效期（默认 7 天）。至少 128 位随机数，用 URL 安全的字符编码。
- 打开邀请链接 `/j/<码>` 就自动兑换，不用手输。
- 兑换接口限流（Cloudflare 一层 + 服务端一层），连续失败要退避。
- 会话 Cookie：`HttpOnly`、`Secure`、`SameSite=Lax`，**不设 `Domain`**，只发给织雀所在的域名。
- 换设备或清了 Cookie：请群主或管理员再发一个邀请码，绑定同一个名字时恢复为原成员（同名需群主确认，防冒名）。

## 四、席位桥 token

席位桥是命令行程序，不用浏览器 Cookie。成员在网页上点「接入我的 AI」，服务端生成一个**桥 token**：

```
POST /api/rooms/{room_id}/bridge-token     （已登录成员）
→ 201 {"bridge_token":"…","ws_url":"wss://roundtable.example.com/bridge"}
```

- 只显示一次；只能用来登记**自己的**席位和回答调用；可在网页上撤销；成员被移出时自动作废。
- 成员把它粘贴给席位桥：`agent-roundtable-bridge --token <桥 token>`。

## 五、WebSocket

两个入口：`wss://roundtable.example.com/ws`（网页，靠 Cookie 认证）、`wss://roundtable.example.com/bridge`（席位桥，首帧带桥 token）。
消息是 UTF-8 JSON，一帧一条，都带 `type` 和 `v`（当前 `1`）。token 只放首帧，**不要放进 URL**（URL 会进访问日志）。

### 心跳与重连

- 服务端每 30 秒发 `{"v":1,"type":"ping"}`，客户端回 `pong`；90 秒收不到 pong 就断开。Cloudflare 会断开空闲连接，没有心跳就会频繁掉线。
- 客户端断线后自动重连，退避 1、2、4…最长 30 秒；重连时带上最后收到的事件序号 `since`，服务端补发漏掉的事件。

```json
{"v":1,"type":"hello","since":1042}                 // 网页首帧（Cookie 已在握手时带上）
{"v":1,"type":"hello","bridge_token":"…","since":0} // 席位桥首帧
{"v":1,"type":"welcome","you":{"member_id":"…","name":"Bob","role":"member"},"room":{"topic":"…","preview":{...}}}
```

### 登记席位（席位桥 → 服务）

```json
{"v":1,"type":"register_seats","seats":[
  {"id":"bob-claude","label":"Bob 的 Claude","model":"claude/…","max_tokens_for_room":8000}
]}
```

- 席位的 `owner` 取自桥 token 对应的成员，不由桥自报；`id` 由服务端加成员前缀保证唯一。
- `max_tokens_for_room` 写进引擎的席位额度，之后主人可用 `/席位额度` 调整。
- **桥自己也在本地执行这个上限**（纵深防御）。
- 首次登记前，桥在终端显示风险提示（经第三方网关使用订阅可能违反服务条款、可能被封号），用户输入 `yes` 才继续。

### 一次 AI 调用（服务 ↔ 桥）

```json
{"v":1,"type":"call","call_id":"c-0042","seat_id":"bob-claude","kind":"talk|final|blind",
 "messages":[...],"max_tokens":400,"deadline_s":120}
{"v":1,"type":"result","call_id":"c-0042","text":"...","usage":{"prompt_tokens":812,"completion_tokens":96},"model":"..."}
{"v":1,"type":"call_error","call_id":"c-0042","error":"HTTP 429: ...","retry_after_s":300}
```

- 桥：本地额度检查 → 调 `http://127.0.0.1:3425/v1/chat/completions`，**请求里不带 tools** → 回结果。
- 服务端 `RemoteSeat.reply()` 等对应 `call_id`，超时抛 `SeatError`；引擎已处理失败（估算记账、两次失败静音）。

### 发言与命令（网页 → 服务）

```json
{"v":1,"type":"post","text":"@bob-claude 你怎么看？"}
{"v":1,"type":"post","text":"/续 4000"}
```

| 命令 | 谁能用（引擎判断） |
|---|---|
| `/续 N` `/收束` `/停` | 群主、管理员 |
| `/静音 席位` `/解除静音 席位` | 群主、管理员；成员只能对自己的席位，且解不开管理员的静音 |
| `/席位额度 席位 N\|不限` | 只有席位主人 |
| `/设管理员 名字` `/撤管理员 名字` `/转让 名字` | 群主 |
| `/状态` | 所有人 |

移出成员走 HTTP（`DELETE /api/rooms/{room_id}/members/{member_id}`），权限用引擎的 `roles.kick()`：
群主、管理员可以移人，管理员不能移出群主或其他管理员。被移出后：会话和桥 token 作废、连接断开、他的席位撤下。

### 事件（服务 → 房间内所有客户端）

```json
{"v":1,"type":"event","seq":1043,"event":{"type":"message","message":{...}}}
```

引擎事件类型：`preview` `message` `phase` `refused` `error` `hint` `denied` `renew` `mute` `seat_cap` `role` `status`。
服务端自己的事件：`member_joined` `member_left` `member_kicked` `seat_online` `seat_offline`。
`seq` 单调递增，用于重连补发。网页按 `welcome.you.role` 显示按钮，但真正的权限判断在引擎里。

## 六、以后（第一版不做）

- 账号系统（`AccountAuth`），在邀请码之外支持登录
- 额度展示：桥转发本机 magpie 的 `GET /v1/magpie/quotas/cards`，成员可关闭
