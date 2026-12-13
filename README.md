# 织雀 Weaver

[![最新版本](https://img.shields.io/github/v/release/stitchkx/weaver)](https://github.com/stitchkx/weaver/releases/latest) [![Windows 下载](https://img.shields.io/badge/Windows-x64-2563eb)](https://github.com/stitchkx/weaver/releases/latest) [![许可证](https://img.shields.io/badge/License-PolyForm%20Noncommercial-5865f2)](LICENSE.md)

[English](README.en.md) · 简体中文 · [使用与构建](#windows-桌面版)

**在一个 Windows 工作台里，让多个 AI 一起对话、审阅文件，再由你确认写入。**

- **对话**：支持 1–8 位成员与每条消息 1–5 轮讨论，轮流接话、点名和旁听，讨论结束后由「主笔」总结；随时回到历史对话。
- **工作**：本机项目、置顶会话与右侧「资源管理器」浏览文件（`Ctrl+Shift+E`）；支持只读、逐项确认（默认）、新文件自动、全部自动 4 档写入权限（写入仅 Windows，浏览器预览版只读），交付文件可预览和下载。
- **多成员协作**：把常用的模型组合保存成「群组」，跨项目复用；勾选「自动规划分工」可由协调者按任务自动拆分给各成员；多成员各自提案后可「请成员互审」投票，供你参考多数意见。
- **项目命令**：按项目登记一份命令白名单（如运行测试、格式化），自动写入权限下单成员任务可直接运行，用于核对刚写入的内容；模型只能从你登记的列表里选择，不能自行拼接命令。
- **模型**：连接你自己运行的 [Magpie](https://github.com/yetone/magpie)，或在设置中配置自己的模型服务。软件不附带账号、套餐或 API 密钥。
- **联网（可选）**：内置天气、维基百科和消息中贴的 HTTPS 链接；配置 Brave、Tavily 或 SearXNG 后可搜索网页。仅打开联网时才会访问外部服务。

从 GitHub Releases 下载适合自己电脑的 Windows x64 或 ARM64 ZIP，完整解压并运行 `Weaver.exe`。ARM64 版需要同架构的 Microsoft .NET Desktop Runtime 8.0 或更新版本。在「设置 → 外观」切换简体中文和 English。在「设置 → 供应商」连接模型后即可对话。欢迎在 GitHub 提交功能建议和可复现的错误报告，请用示例数据重现问题。

> 软件免费提供，源码公开，**仅限非商业用途**。模型服务可能收费。完整条款见 [LICENSE.md](LICENSE.md) 和 [NOTICE](NOTICE)。

## 和现有项目的区别

证据见 [docs/COMPETITORS.md](docs/COMPETITORS.md)。

1. **AI 席位属于人**。本地版可以通过本人电脑上的 Magpie 使用订阅，也可以给席位选择自己的 API 供应商。API 调用由对应供应商按账户规则计费。
2. **控制讨论用量**。本地群聊有默认用量上限，可以随时插话。结构化讨论支持按预算收束，每个席位给一次终答。
3. **群主 / 管理员**：和微信群一样，群主可设管理员，群主和管理员能续费、收束、静音、邀请、移人。续费不会替别人花他的套餐。
4. **没有主席，讨论前后可对比**：有任务时先盲答、再讨论、后终答，两份答卷导出成 JSON（[格式](docs/EXPORT.md)），能看出谁改了立场。
5. **多 AI 真并行 + 群组常驻**：「工作」任务可让多个模型同时各自产出，而不是排队接话；常用组合保存成群组，跨项目随时复用，不必每次重新挑人。

## 现状

| 部分 | 状态 |
|---|---|
| 核心引擎（预算 / 上下文 / 收束 / 盲答 / 权限 / 导出） | ✅ 完成，可运行下方的全套测试 |
| 终端单机版 | ✅ 可用（开发调试用） |
| 接本机 magpie | GPT 路由已用真实订阅验证讨论、用量和终答 |
| Windows 桌面版：`Weaver.exe`，独立窗口、不开浏览器 | ✅ 可用（`scripts/build_exe.py` 构建） |
| 本地网页版：`agent-roundtable local` | 可用（开发与非 Windows 用） |
| 联网版：多人邀请码进房，各带自己的 AI | ⬜ 协议已定（v0.2.0） |

## 其他平台

Linux x64／ARM64 浏览器版为预览版本，使用终端启动。macOS Intel／Apple Silicon 的构建和验收由平台工作流分别执行。各平台的启动方式、依赖与功能边界见[浏览器版说明](docs/BROWSER-EDITION.md)。

## Windows 桌面版

选择并解压 `weaver-<版本>-windows-x64-desktop.zip` 或 `weaver-<版本>-windows-arm64-desktop.zip`，双击 `Weaver.exe`。程序在自己的窗口里运行，关闭窗口即退出。需要 Microsoft Edge WebView2 运行库（Windows 10/11 通常自带）。同一个记录目录同时只能打开一个织雀窗口。

从 v0.1.0 升级时，关闭旧窗口，从 GitHub Releases 下载新版并解压到新目录。打开 `Weaver.exe` 会沿用原来的本机记录。

构建：

```bat
py -3.13 -m venv buildenv
buildenv\Scripts\python -m pip install "pywebview>=6.2.1" pyinstaller python-pptx pypdf pywin32 "PyJWT[crypto]>=2.10.1,<3" "aiohttp>=3.14,<4"
buildenv\Scripts\python -I scripts\build_exe.py dist
```

要直接运行构建结果，可执行 `buildenv\Scripts\python -I scripts\build_exe.py --unpacked dist`，再打开 `dist\Weaver\Weaver.exe`。输出目录中的 `Weaver` 文件夹需为新建。

选好席位后，每次提问默认按席位顺序各答一次。后面的成员会看到你的问题和本轮前面的回答。在输入框里输入 `@` 可以选择成员，支持方向键和回车。点名限定本条消息的回答者。「这轮 Sol 先旁听」会跳过一次，「以后让 Sol 先旁听」会持续静音，「解除静音 Sol」可恢复发言。简称须能唯一对应当前房间内的成员。

在进行中的对话里，比较委婉的安排也可以先写在输入框，再点「群聊工具 → 智能识别发言安排」。选择负责理解草稿的模型，查看预计用量后开始识别。提案会保留原文，你可以核对成员和时限、编辑后再发送。普通发送时的本地识别不会额外调用模型。

## 启动本地网页

在自己的电脑上进入项目目录，运行：

```bash
python -m pip install .
agent-roundtable local
```

Windows 便携包可以解压后双击 `Weaver.cmd`，浏览器会自动打开。点「新建对话」，直接发送第一句话。初次使用请在「聊天成员」里亲自选择要参与的模型；未选择的席位不会被调用。AI 回复期间可以补充条件，讨论暂停后可以继续提问。

每次 AI 读消息和写回复都会用掉一部分模型用量。软件为对话设有默认上限，实际消耗由模型网关返回。左侧可以打开以前的对话，聊天记录可以导出成 Markdown。

使用 API 时，在设置中添加供应商，选择预设或「自定义 API 接口」，填写 API 地址、密钥和该账户可用的模型 ID，测试连接，再为聊天成员选择模型。模型会收到参与讨论所需的聊天内容。各供应商的入口、协议和计费方式见[模型供应商与订阅](docs/SUBSCRIPTIONS.md)。

Windows 个人本机版可在「设置 → 供应商 → ChatGPT Plus / Pro」打开官方浏览器授权。允许织雀使用套餐后，到「成员与路由」选择该账号可用的模型。切换账号后，旧席位仍绑定原账号。该套餐接口的单条输出预算是目标值，实际用量可能超出。

使用带专用 API 密钥的订阅，可在「设置 → 供应商 → 直连订阅套餐与配置导入」查看支持的供应商。在「设置 → 供应商 → 导入本机配置」选择 Codex TOML 或供应商 JSON，预览后勾选要导入的接口。JSON 里的密钥需要单独勾选保存。展开 API 供应商可以更换密钥，也可以添加另一把密钥；每把密钥有独立名称和开关，可以在「成员与路由」指定给不同席位。

在桌面「工作」模式下，通过左栏「项目」旁的 ＋ 添加本机目录。项目下可打开工作对话，点标题旁的 ☆ 可置顶。Windows 版在本机加密保存项目与对话，重开后可从左栏直接恢复。输入框上方显示当前项目，点击可切换。可通过「＋ 参考文件」或右侧「资源管理器」（`Ctrl+Shift+E`）浏览并指定参考文件，从输入框右侧选择一至五个模型；把选好的一组模型「保存当前选择为群组」后，可在任意项目的「我的群组」里一键复用。在任务说明中可按模型名称分工，如「Terra 整理现场记录生成日报.docx，Sol 汇总数量生成清单.xlsx」；也可以只写任务本身，勾选「自动规划分工」，由协调者按各成员角色自动拆出各自要做的部分。参与模型同时处理，讨论时可以互看提案，用户可以补充要求、选择一至三轮讨论，或自动汇总；多成员各自给出提案后，点「请成员互审」可让他们互相评审并投票，结果仅供参考，是否采纳由你决定。讨论中遇到待确认的问题会暂停。写入权限提供 4 档：只读、逐项确认（默认）、新文件自动、全部自动；自动档默认关闭，删除文件、敏感文件和超过 1 MB 的文件始终需要确认，自动写入可撤销（写入仅 Windows；浏览器预览版为只读）。文本和代码可原地编辑，Word、Excel 和 PowerPoint 支持读取文字及生成新文件，PDF 支持读取文字层。在项目菜单的「项目命令」里可以登记一份命令白名单（如运行测试、格式化脚本），自动写入权限下的单成员任务在写完文件后可运行登记好的命令核对结果；模型只能从你登记的标签里选择，不能自行编写或拼接命令内容、参数或工作目录。

普通群聊保存在左侧「最近聊天」。关闭织雀再打开，点原来的标题就能接着聊。要从侧栏收起某段对话，打开标题旁的「⋯」并选择「归档聊天」；之后可以在「设置 → 已归档的聊天」中恢复。

左侧「导入对话」可打开本机 JSON 或 JSONL，在预览中选一段对话归档。「用导入记录新开草稿」会将文本放入输入框，由你决定何时发给所选模型。在 AI 回复下点「保存为作品」，可保留整篇 Markdown 或一个代码块，之后从左侧「作品架」打开、选择版本或下载。

使用 Magpie 时，先启动 [Magpie](https://github.com/yetone/magpie) 并在其中登录。织雀默认尝试连接本机 `127.0.0.1:3425`，若使用其他端口，在「设置 → 供应商 → Magpie 本机网关」修改。织雀不需要 Magpie 的安装目录，也不导入它的账号文件。真实订阅验收覆盖 GPT。Claude、Cursor、Google 的更广泛套餐接入列入后续版本。

默认自动选择参考文件，也可在「参考文件」或右侧「资源管理器」里预览正文并用图钉指定必须参考的文件；不发送项目文件名清单。可在项目菜单设定默认工作目录，也可从输入框旁切换「只读」「逐项确认」「新文件自动」「全部自动」4 档权限（仅 Windows；浏览器预览版为只读）。

**生成天气 Excel。** 在测试项目里打开「参考文件 → 查天气并加到草稿」，输入公开地点名称和经纬度，例如柏林 `52.52, 13.41`。织雀从 Open-Meteo 获取 UTC 最近三个完整日的历史数据，将日期、天气代码、温度、降水和来源放进草稿。检查后发给所选模型，确认写入 `weather-report.xlsx`。会话的「交付文件」可以预览或下载。天气数据来源见 [Open-Meteo 历史天气 API](https://open-meteo.com/en/docs/historical-weather-api)。

## 快速试一下

```bash
python -m agent_roundtable.cli --demo                 # 3 个模拟 AI，不联网
python -m unittest discover -s tests -v               # 全部测试
```

接本机 magpie（先装 magpie 并登录你的套餐，用 `magpie models` 查模型 id，改好 `examples/room.example.json`）：

```bash
python -m agent_roundtable.cli --config examples/room.example.json --user 我
python -m agent_roundtable.cli --config examples/room.example.json --auto "请各位给立场" --out out/
```

房间命令：

| 命令 | 谁能用 |
|---|---|
| `/续 4000` `/收束` `/停` | 群主、管理员 |
| `/静音 席位` `/解除静音 席位` | 群主、管理员；成员只能对自己的席位 |
| `/席位额度 席位 8000` | 席位主人 |
| `/设管理员 名字` `/撤管理员 名字` `/转让 名字` | 群主 |
| `/状态`、`@席位id` 点名 | 所有人 |

## 风险提示

经第三方网关使用各家订阅，可能违反其服务条款，已有 magpie 用户报告账号被停用。
本项目只让每个人使用自己的套餐、在自己电脑上调用，不做账号共享；是否使用由你自己判断。

## 目录

```
agent_roundtable/      引擎（只用 Python 标准库）
├── budget.py          预算
├── roles.py           群主 / 管理员 / 成员
├── context.py         单次调用上下文裁剪
├── seats.py           席位：MockSeat / GatewaySeat（magpie）
├── room.py            房间状态机与命令
├── export.py          盲答 / 终答导出成 JSON
└── cli.py             终端房间
server/                本地 HTTP 服务、桌面入口与应用数据
web/                   浏览器界面与中英文文案
scripts/               构建、打包与发布包验收脚本
tests/  examples/
docs/
├── DESIGN.md          设计：差异点、两种版本、权限、预算
├── PROTOCOL.md        联网版接口：建房码、邀请码、桥 token、WebSocket
├── EXPORT.md          导出格式
├── COMPETITORS.md     竞品短板与长处（附 issue 证据）
└── RELEASE.md         发布清单与许可证说明
```

根目录：`LICENSE.md`（许可证全文）、`NOTICE`（版权声明）。

## 许可证

[PolyForm Noncommercial 1.0.0](LICENSE.md)。允许个人、学术、教育和其他非商业用途；不允许商业用途。

内置的 AI 角色头像和服务商品牌图标不适用本许可证，见 [NOTICE](NOTICE)、[web/avatars/ai-girls/CREDITS.md](web/avatars/ai-girls/CREDITS.md)、[web/brands/CREDITS.md](web/brands/CREDITS.md)。

Required Notice: Copyright 2026 stitchkx (176741703+stitchkx@users.noreply.github.com)
