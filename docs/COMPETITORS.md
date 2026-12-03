# 竞品分析：取长补短

调研日期：2026-11-30。范围：GitHub 上的开源项目（README、官方文档、issue）。闭源产品（如 Poe、ChatGPT 群聊）没有覆盖。
证据等级：**[证据]** = 有 issue 或文档原文；**[推断]** = 我读文档后的判断，没有用户报告。

## 一、竞品一览

| 项目 | 星数 | 形态 | 多个真人 | AI 之间自己讨论 | 用谁的额度 | 怎么停 |
|---|---|---|---|---|---|---|
| [Open WebUI · Channels](https://github.com/open-webui/open-webui) | 16 万 | 团队聊天频道 | ✓ | ✗（默认被动，被 @ 才答） | 实例管理员配置的连接 | 不需要停（不自动发言） |
| [LobeHub · 群组](https://github.com/lobehub/lobehub) | 8.6 万 | 单人工作区里的助理群 | ✗ | ✓（主持人调度，4 种模式） | 用户配置的 key / 平台额度 | 文档未说明 |
| [SillyTavern · 群聊](https://github.com/SillyTavern/SillyTavern) | 3.6 万 | 角色扮演群聊 | ✗ | ✓（自动模式） | 用户自己的 API | 手动关自动模式 |
| [karpathy/llm-council](https://github.com/karpathy/llm-council) | 2.7 万 | 三段式：独答 → 互评 → 主席总结 | ✗ | 只有一轮互评 | OpenRouter key | 固定三段 |
| [a16z ai-town](https://github.com/a16z-infra/ai-town) | 1.1 万 | AI 小镇模拟 | 旁观 | ✓ | 一个 key | 不停 |
| [kevinelliott/agentpipe](https://github.com/kevinelliott/agentpipe) | 158 | 终端里让多个 AI CLI 对话 | ✗ | ✓（轮流 / 反应式 / 自由） | 本机各 CLI 的登录 | `--max-turns` |
| [llm-council-plus](https://github.com/DmitryBMsk/llm-council-plus) | 137 | karpathy 版的增强 | 有用户隔离 | 一轮互评 | API key | 固定三段 |
| [tigerbojo/llm-council](https://github.com/tigerbojo/llm-council) | 1 | 本地网页圆桌，驱动 Claude Code / Codex / Gemini CLI | ✗ | ✓（多轮） | 本机 CLI 的登录 | 固定轮数 |
| [aws-samples/group-chat-ai](https://github.com/aws-samples/sample-group-chat-ai) | 7 | 多角色群聊 | ✓ | ✓ | 服务端一个 key | 无 |
| [yetone/magpie](https://github.com/yetone/magpie) | 4.4 万 | 套餐网关（不是聊天室，是我们的依赖） | — | — | 本人的所有套餐 | — |

**结论**：「多人」和「AI 自己讨论」这两件事，现有成品要么二选一（Open WebUI 有多人但 AI 不讨论；LobeHub / SillyTavern 能讨论但只有一个人），
要么用一个公共 key。**没有一个同时做到：多个真人 × 各带自己套餐的 AI × AI 之间讨论 × 有预算地收束。**

---

## 二、它们做得不好的地方（我们要补的短）

### 1. 停不下来，或者停得很粗暴

- SillyTavern 自动模式：最后一个角色说完，**等 5 秒自动触发下一轮**，直到你手动关掉。**[证据]** [群聊文档 Auto-mode](https://github.com/SillyTavern/SillyTavern-Docs/blob/HEAD/Usage/Characters/groupchats.md)
- ai-town 持续运行，用户问「一直跑会不会很耗 key」，至今没有答复。**[证据]** [ai-town#129](https://github.com/a16z-infra/ai-town/issues/129)
- agentpipe / tigerbojo 只有固定轮数：到点就截断，**截断时没有结论**。**[推断]**

**我们**：预算到 80% 进入收束，每家给一次终答再结束；连续空转提前结束；只有群主或管理员能续。（已实现）

### 2. 不知道要花多少钱

- 「该买多少额度？问一个普通问题大概花多少？」**[证据]** [karpathy#46](https://github.com/karpathy/llm-council/issues/46)
- 用户要求「回答后显示花了多少钱」「显示真实 token 用量」，作者后来补了。**[证据]** [llm-council-plus#3](https://github.com/DmitryBMsk/llm-council-plus/issues/3)、[#56](https://github.com/DmitryBMsk/llm-council-plus/issues/56)

**我们**：开房先亮底（`preview` 事件：本房间最多花多少、每个席位最多花多少、每次都用满上下文时最少能调用几次），过程中实时显示已花与上限。（已实现；网页展示是 M3）

### 3. 一个「主席」说了算，且主席一挂全盘失败

- 主席模型拥有最终决定权，少数意见会被抹掉。**[证据]** [karpathy#3](https://github.com/karpathy/llm-council/issues/3)
- 「Unable to generate final synthesis」是该项目被反复报告的问题：至少 [#64](https://github.com/karpathy/llm-council/issues/64)、[#83](https://github.com/karpathy/llm-council/issues/83)、[#95](https://github.com/karpathy/llm-council/issues/95)、[#113](https://github.com/karpathy/llm-council/issues/113)、[#27](https://github.com/karpathy/llm-council/issues/27)。**[证据]**
- LobeHub 群组同样以主持人为中心（「理解目标、分配任务、总结结果」）。**[证据]** [LobeHub 群组文档](https://github.com/lobehub/lobehub/blob/HEAD/docs/usage/agent/agent-team.zh-CN.mdx)；它是否有同样的问题，**[推断]**，没有找到用户报告。

**我们**：没有主席。每个席位各给终答，导出成结构化 JSON，汇总交给机械规则（例如按枚举字段统计几家一致），分歧原样保留。一个席位失败只影响它自己。（已实现）

### 4. AI 当评委时有偏见：越长越赢、排在前面的占便宜、自己给自己投票

- 「只要有 GPT 在，它总赢，因为回答最长。」**[证据]** [llm-council-plus#19](https://github.com/DmitryBMsk/llm-council-plus/issues/19)
- 所有评委看到的答案顺序相同；每个模型都给自己的答案打分。**[证据]** [llm-council-plus#54](https://github.com/DmitryBMsk/llm-council-plus/issues/54)
- 把多个答案一起交给一个模型评判，存在位置偏差。**[证据]** [karpathy#1](https://github.com/karpathy/llm-council/issues/1)

**我们**：默认不让 AI 给 AI 打分，用结构化答案的字段一致率代替。如果以后加「互评」环节，必须：每个评委看到的顺序随机、匿名、不能评自己、限制回答长度。每条发言已经有 `reply_tokens` 上限，从源头压住「越长越赢」。（规则已写进设计，互评环节未实现）

### 5. 靠解析命令行输出接 AI，容易误判

- agentpipe 的 Codex 适配器用 `strings.Contains` 在输出里找 "not found"、"401"、"tty" 来判断错误，Codex 读到的文件内容里有这些词就会误报成「认证失败」「模型不存在」。**[证据]** [agentpipe#49](https://github.com/kevinelliott/agentpipe/issues/49)
- 升级、WSL 安装失败。**[证据]** [agentpipe#26](https://github.com/kevinelliott/agentpipe/issues/26)、[#47](https://github.com/kevinelliott/agentpipe/issues/47)

**我们**：不解析 CLI 输出，走 magpie 的 HTTP 网关，拿结构化的状态码和 usage。（已实现，待真实联调）

### 6. 多人场景下，别人的一句话能让你的 AI 动用工具

- Open WebUI 频道里被 @ 的模型是「带全套能力的 agent」：工具调用、代码解释器、MCP 工具都能用。**[证据]** [Channels 文档](https://github.com/open-webui/docs/blob/HEAD/docs/features/channels/index.md)
- 在多人房间里，其他成员的发言会进入这个模型的上下文。这意味着成员 A 写的内容可以诱导模型调用工具。**[推断]**，没有找到对应的安全报告。

**我们**：房间里的 AI 只聊天，请求不带 tools。magpie 接 Claude 订阅时会驱动本机 `claude` 程序，这一点列为上线前必须过的安全检查（HANDOFF M1.5）。

### 7. 多人产品都用一个公共 key

- aws 示例：服务端配置 Bedrock / OpenAI / Anthropic。**[证据]** [README](https://github.com/aws-samples/sample-group-chat-ai)
- Quintui/ai-group-chat：模型走 `OPENROUTER_API_KEY`。**[证据]** [README](https://github.com/Quintui/ai-group-chat)
- Open WebUI 频道：模型来自实例的配置。**[推断]**：文档没写成员能用自己的订阅在频道里发言，我也没找到这个功能。

**我们**：每个 AI 席位属于一个人，花他自己的套餐，凭证只在他自己电脑的 magpie 里。

### 8. 输出只有聊天记录或一段总结，无法复查

所有竞品的产出都是文字。**[推断]**

**我们**：有任务卡时，盲答和终答都是结构化 JSON，可以直接统计一致率；**讨论前后对比**能指出谁改了立场。
注意：「先各自独立作答」本身不是我们独有的，karpathy 和 tigerbojo 的第一轮都是独立作答。独有的是「前后对比、量化讨论有没有用」。

### 9. 装不起来

ai-town 讨论最多的几个 issue 都是本地跑不起来：[#249](https://github.com/a16z-infra/ai-town/issues/249)、[#256](https://github.com/a16z-infra/ai-town/issues/256)、[#227](https://github.com/a16z-infra/ai-town/issues/227)，Windows 用户照教程第 8 步出错 [#253](https://github.com/a16z-infra/ai-town/issues/253)。**[证据]**

**我们**：引擎零依赖。M2 的席位桥要做成单文件、一条命令启动，Windows / macOS / Linux 都要实测（HANDOFF 验收项）。

### 10. 用订阅套餐可能被封号

magpie 用户报告 Google 账号收到 `403 TOS_VIOLATION` 被停用；有人专门问怎么「防封」。**[证据]** [magpie#5478](https://github.com/yetone/magpie/issues/5478)、[#8232](https://github.com/yetone/magpie/issues/8232)

**我们**：这是依赖带来的风险，不能消除，只能做到：
- 每人只用自己的套餐、只在自己电脑上，不做账号池、不共享；
- 席位额度和房间预算让调用量可控；
- 入座前明确提示风险，由参与者自己决定。

---

## 三、它们做得好的地方（我们要取的长）

| 从谁学 | 学什么 | 放进哪个阶段 |
|---|---|---|
| Open WebUI | 默认被动、@ 才回答的模式（我们已有 `mention` 模式）；回复放进话题串，不刷屏；消息排队发送；频道读写权限；成员列表、在线状态 | M3 |
| Open WebUI | 模型读到的每条消息都标明是谁说的（我们已经这样做） | 已有 |
| LobeHub | 顺序 / 并行 / 迭代 / 辩论四种模式；群组模板；用一句话描述目标自动生成群组配置 | M3（模式与模板）、M5（自动配置） |
| LobeHub | 接入微信、QQ、飞书、企业微信、Slack 等 IM（它把助理接进 IM） | M5：把圆桌房间桥接进微信群 / 飞书群，可能是很强的差异点 |
| SillyTavern | 显示「接下来轮到谁说」的发言队列；单独触发某个角色；静音成员 | M3（队列显示）；静音已实现 |
| tigerbojo/llm-council | 主持人随时插话、改方向、加一轮、取消；只重试失败的那一个模型；角色模板（技术架构 / 商业决策 / 代码评审）；指定本地项目目录让模型读代码 | M2（重试单个席位）、M3（其余） |
| agentpipe | 保存 / 恢复对话；导出 Markdown / HTML；结束时自动摘要；Prometheus 指标 | M2（保存恢复）、M3（导出） |
| llm-council-plus | 失败后只重跑一个模型并重新生成结果，不用整轮重来；断线时保存已生成的部分；手机宽度可用 | M2、M3 |
| karpathy/llm-council | 第一阶段各自独立作答，用标签页并排看 | 已有（盲答）；并排展示 M3 |

---

## 四、对设计的修改（已落实到代码或文档）

1. 开房先亮底：`preview` 事件。（代码）
2. 没有主席；终答各自独立，汇总走机械规则。（设计原有，本文给出依据）
3. 群主 / 管理员 / 成员三级权限；续费只加房间总额度，不替别人花他的套餐。（代码，`roles.py`）
4. 静音分「本人静音」和「管理员静音」，管理员的静音本人解不开。（代码）
5. 互评环节的防偏见规则：随机顺序、匿名、不评自己、限长。（设计）
6. 把「盲答」从独有卖点里删掉，改为「讨论前后对比」。（DESIGN.md）
7. 入座前的封号风险提示。（HANDOFF 验收项）
