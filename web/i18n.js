'use strict';

(() => {
  const defaultLanguage = 'zh-CN';
  const catalogs = {'zh-CN': Object.create(null), en: Object.create(null)};
  let language = defaultLanguage;

  // These legacy strings are exact matches within the initial application shell.
  // New markup can use named keys with data-i18n and the attribute variants below.
  const shell = {
    '织雀 Weaver · 对话工作台': 'Weaver · Conversation Workspace',
    '关闭侧栏': 'Close sidebar',
    '对话导航': 'Chat navigation',
    '新建对话': 'New chat',
    '搜索聊天历史': 'Search chat history',
    '最近聊天': 'Recent chats',
    '对话历史': 'Chat history',
    '作品架 · Artifacts': 'Artifacts',
    '圆桌成员': 'Roundtable members',
    '设置': 'Settings',
    '工作台模式': 'Workspace mode',
    '对话': 'Chat',
    '工作': 'Work',
    '打开侧栏': 'Open sidebar',
    '新对话': 'New chat',
    '正在连接': 'Connecting',
    '搜索对话': 'Search conversation',
    '导出 Markdown': 'Export Markdown',
    '工作区导航': 'Workspace navigation',
    '织雀工作台': 'Weaver Workspace',
    '收起工作区侧栏': 'Collapse workspace sidebar',
    '新建工作对话': 'New work chat',
    '置顶': 'Pinned',
    '已归档': 'Archived',
    '项目': 'Projects',
    '添加本机项目': 'Add a local project',
    '展开工作区侧栏': 'Expand workspace sidebar',
    '新工作对话': 'New work chat',
    '工作对话记录': 'Work conversation history',
    '在「{project}」中开始工作': 'Start working in {project}',
    '选择项目，开始工作': 'Choose a project to get started',
    '使用 --workspace 启动织雀以选择一个只读目录。': 'Start Weaver with --workspace to select a read-only folder.',
    '选择工作目录，和成员一起处理文件。': 'Choose a working folder to collaborate on files.',
    '选择工作目录': 'Choose a working folder',
    '对话记录': 'Conversation history',
    '当前轮次': 'Current turn',
    '用户消息': 'User message',
    '请成员互审': 'Ask members to review',
    '写入所选改动': 'Apply selected changes',
    '重新载入工作区': 'Reload workspace',
    '本机项目': 'Local project',
    '选择目录…': 'Choose folder…',
    '工作消息': 'Work message',
    '描述任务，或继续追问…': 'Describe a task or ask a follow-up…',
    '＋ 参考文件': '＋ Reference files',
    '确认写入': 'Confirm file changes',
    '选择模型': 'Choose models',
    '停止当前任务': 'Stop current task',
    '发送工作消息': 'Send work message',
    'Enter 发送 · Shift + Enter 换行': 'Enter to send · Shift + Enter for a new line',
    '切换项目': 'Switch projects',
    '＋ 添加本机目录': '＋ Add local folder',
    '参与模型': 'Participating models',
    '选择参与模型，最多三位': 'Choose up to three participating models',
    '自动汇总': 'Auto-summarize',
    '汇总模型': 'Summary model',
    '自动讨论轮数': 'Auto discussion rounds',
    '0 轮（直接汇总）': '0 rounds (summarize directly)',
    '1 轮': '1 round',
    '2 轮': '2 rounds',
    '3 轮': '3 rounds',
    '4 轮': '4 rounds',
    '5 轮': '5 rounds',
    '每条消息的讨论轮数': 'Discussion rounds per message',
    '分类高亮': 'Category highlights',
    '分类高亮图例': 'Category highlight legend',
    '总结': 'Summary',
    '赞同 @名称': 'Agree @Name',
    '反驳 @名称': 'Disagree @Name',
    '我的结论': 'My conclusion',
    '问用户': 'Ask user',
    '上下文包括系统提示和聊天记录。两项合计最多 150,000 token。': 'Context includes system prompts and chat history. Combined limit is 150,000 tokens.',
    '已配置的供应商': 'Configured providers',
    '账号打码': 'Mask accounts',
    '查找供应商，或粘贴地址和密钥': 'Find a provider, or paste URL and API key',
    '查找供应商，或粘贴地址和密钥…': 'Find a provider, or paste URL and API key…',
    '＋ 自定义供应商': '＋ Custom provider',
    '导入…': 'Import…',
    '← 返回': '← Back',
    '参考文件': 'Reference files',
    '只有勾选的文件会发送正文。': 'Only the contents of selected files will be sent.',
    '附目录清单（相对路径）': 'Include a file listing (relative paths)',
    '选择参考文件，最多十二个': 'Choose up to twelve reference files',
    '文件预览': 'File preview',
    '项目文件': 'Project files',
    '是否信任此文件夹？': 'Trust this folder?',
    '织雀会列出其中的文件供你浏览和选作参考。成员只会读取你勾选的文件；写入文件前仍需要你逐项确认。': 'Weaver will list files in this folder so you can browse and attach them as references. Models only read files you select, and file writes still require your approval.',
    '信任并打开': 'Trust and open',
    '工作权限': 'Work permissions',
    '只读': 'Read only',
    '待确认写入': 'Review pending writes',
    '设为默认项目': 'Set as default project',
    '默认': 'Default',
    '取消默认项目': 'Clear default project',
    '只读任务只能查看和分析。选择确认写入时，模型可提出改动，须经你确认后才写到本机。': 'Read-only tasks can view and analyse files. In Confirm writes mode, models can propose changes and you approve them before writing.',
    '选择成员': 'Choose models',
    '模型列表暂时无法加载。': 'The model list is temporarily unavailable.',
    '暂无可用模型。': 'No models available.',
    '重试加载模型': 'Retry loading models',
    '配置模型供应商': 'Configure model providers',
    '回答成员的问题…': 'Reply to the question…',
    '发送回答并继续任务': 'Send answer and continue',
    '暂无工作对话': 'No work conversations yet',
    '还没有项目。点击 ＋ 添加目录。': 'No projects yet. Select ＋ to add a folder.',
    '附目录清单': 'Include file listing',
    '文件写入': 'File changes',
    '文件改动须经你确认后才会写入。': 'File changes are applied after you confirm them.',
    '查看待确认改动': 'Review pending changes',
    '查天气并加到草稿': 'Look up weather and add it to the draft',
    '获取公开天气': 'Look up public weather data',
    '经纬度仅用于从 Open-Meteo 查询 UTC 最近三个完整日的历史天气。结果会放入草稿。': 'Coordinates are used only to look up historical weather from Open-Meteo for the last three complete UTC days. The results are added to the draft.',
    '地点名称': 'Location name',
    '纬度': 'Latitude',
    '经度': 'Longitude',
    '查询天气': 'Look up weather',
    '今天想聊什么？': 'What would you like to talk about?',
    '抛出一个话题，和圆桌成员一起讨论。': 'Start a discussion with the roundtable members.',
    '编辑聊天成员': 'Edit chat members',
    '请选择至少一个可用模型。': 'Choose at least one available model.',
    '配置模型': 'Configure models',
    '对话消息': 'Conversation messages',
    '重试失败的回复': 'Retry failed reply',
    '已归档 · 可查看和导出此对话': 'Archived · You can view and export this chat',
    '提及成员': 'Mention members',
    '消息': 'Message',
    '输入主题或消息…': 'Enter a topic or message…',
    '常用表情': 'Common emoji',
    '群聊工具': 'Group chat tools',
    '智能识别发言安排': 'Interpret speaking instructions',
    '发送': 'Send',
    '关闭识别': 'Close speaking instructions',
    '用自己的话写安排，例如「让第二位当这次的听众」。所选模型会收到草稿、成员资料和上一位发言者的编号。发送草稿后，安排才生效。': 'Write instructions in your own words, such as “Have the second member listen this time.” The selected model receives the draft, member profiles, and the number of the previous speaker. The instructions take effect when you send the draft.',
    '识别模型': 'Model for interpreting instructions',
    '调用此模型识别': 'Interpret with this model',
    '编辑并作为新消息发送': 'Edit and send as a new message',
    '新消息内容': 'New message content',
    '取消': 'Cancel',
    '发送新消息': 'Send new message',
    '搜索当前对话': 'Search this conversation',
    '关闭搜索': 'Close search',
    '作者或消息内容': 'Author or message text',
    '‹ 分类': '‹ Categories',
    '关闭设置': 'Close settings',
    '返回聊天': 'Back to chat',
    '设置分类': 'Settings categories',
    '搜索设置': 'Search settings',
    '应用': 'App',
    '聊天': 'Chat',
    '外观': 'Appearance',
    '界面语言': 'Interface language',
    '语言': 'Language',
    '模型与成员': 'Models and members',
    '供应商': 'Providers',
    '成员与路由': 'Members and routing',
    '对话用量': 'Conversation usage',
    '数据与隐私': 'Data and privacy',
    '历史与置顶': 'History and pins',
    '已归档的聊天': 'Archived chats',
    '系统': 'System',
    '高级': 'Advanced',
    '诊断': 'Diagnostics',
    '消息 字号 快捷键': 'message font size shortcut',
    '主题 色彩 不透明度': 'theme color opacity language locale English Chinese',
    '接口 API 密钥 订阅 ChatGPT Magpie': 'endpoint API key subscription ChatGPT Magpie',
    '模型 昵称 头像 圆桌 规则': 'model nickname avatar roundtable rules',
    'token 预算 追加': 'token budget allowance',
    '删除 临时 备份 导出': 'delete temporary backup export',
    '恢复 历史': 'restore history',
    'token 上下文 默认值': 'token context defaults',
    '连接 网关': 'connection gateway',
    '没有匹配的设置': 'No matching settings',
    '模型供应商': 'Model providers',
    '添加供应商': 'Add provider',
    '导入本机配置': 'Import local configuration',
    '选择 Codex TOML 或供应商 JSON，预览后选择要导入的接口。': 'Select a Codex TOML or provider JSON file, preview it, and choose the endpoints to import.',
    '导入所选供应商': 'Import selected providers',
    '取消导入': 'Cancel import',
    '搜索供应商': 'Search providers',
    '搜索名称、地址或模型': 'Search by name, URL, or model',
    '筛选供应商': 'Filter providers',
    '全部来源': 'All sources',
    'API 密钥': 'API key',
    '订阅套餐': 'Subscription',
    'Magpie 网关': 'Magpie gateway',
    '启用状态': 'Availability',
    '已启用': 'Enabled',
    '已停用': 'Disabled',
    'ChatGPT Plus / Pro · 本机账户登录': 'ChatGPT Plus / Pro · Local account sign-in',
    '个人本机使用。套餐模型的每轮输出预算仅为目标，实际用量可能超出。服务返回用量时按实际值记账，缺失时显示估算。': 'For personal use on this computer. Subscription models can exceed the target output budget per turn. Usage shows actual figures when available and estimates otherwise.',
    'ChatGPT 账户': 'ChatGPT account',
    '添加账户或工作区': 'Add account or workspace',
    '刷新套餐模型': 'Refresh subscription models',
    '断开连接': 'Disconnect',
    '管理 ChatGPT 用量': 'Manage ChatGPT usage',
    '直连订阅套餐与配置导入': 'Direct subscriptions and configuration import',
    '从 Codex 配置填写接口': 'Fill endpoint from Codex configuration',
    '选择 config.toml': 'Choose config.toml',
    '选择接口': 'Choose endpoint',
    '本机预览地址、协议和模型。请核对地址，并在下方填写该接口的密钥。': 'Preview URLs, protocols, and models locally. Check the URL and enter the API key below.',
    '搜索预设': 'Search presets',
    '供应商名称、协议或域名': 'Provider name, protocol, or domain',
    '供应商预设': 'Provider preset',
    '第三方中转': 'Third-party relays',
    'OpenAI 兼容中转 · Chat Completions': 'OpenAI-compatible relay · Chat Completions',
    'OpenAI 兼容中转 · Responses': 'OpenAI-compatible relay · Responses',
    'Anthropic 兼容中转 · Messages': 'Anthropic-compatible relay · Messages',
    '官方 API 密钥': 'Official API keys',
    '显示名称': 'Display name',
    '接口协议': 'API protocol',
    '接口地址': 'Endpoint URL',
    '模型 ID（每行一个）': 'Model IDs (one per line)',
    '读取模型': 'Load models',
    '启用此供应商': 'Enable this provider',
    '保存供应商': 'Save provider',
    '删除供应商': 'Delete provider',
    '这些偏好立即应用到所有对话。': 'These preferences apply immediately to all chats.',
    '发送快捷键': 'Send shortcut',
    '消息字号': 'Message font size',
    '小': 'Small',
    '标准': 'Standard',
    '大': 'Large',
    '减少动态效果': 'Reduce motion',
    '跟随系统': 'Follow system',
    '始终减少': 'Always reduce',
    '新对话默认值': 'New chat defaults',
    '从下一次创建对话起生效。已有对话继续使用创建时的额度。': 'Applies to future chats. Existing chats keep their original limits.',
    '上下文窗口（token）': 'Context window (tokens)',
    '单条回复上限（token）': 'Per-reply limit (tokens)',
    '上下文包括系统提示和聊天记录。两项合计最多 50,000 token。': 'Context includes the system prompt and chat history. The combined limit is 50,000 tokens.',
    '保存新对话默认值': 'Save new chat defaults',
    '恢复默认值': 'Restore defaults',
    '主题': 'Theme',
    '浅色': 'Light',
    '深色': 'Dark',
    '界面不透明度': 'Interface opacity',
    '界面大小': 'Interface size',
    '成员头像': 'Member avatars',
    '头像风格': 'Avatar style',
    'AI 娘（社区形象）': 'AI Girls (Community)',
    '简约图形': 'Minimal shapes',
    '形象来源与授权': 'Avatar credits & licenses',
    '继续': 'Continue',
    '换模型': 'Switch',
    '换模型继续': 'Continue with other models',
    '开始接续': 'Start continuation',
    '隐私与脱敏': 'Privacy & Redaction',
    '发送前脱敏': 'Pre-send redaction',
    '启用发送前脱敏': 'Enable pre-send redaction',
    '已脱敏': 'Redacted',
    '扩展': 'Extensions',
    '内置功能': 'Built-in features',
    '聊天记录保存在这台电脑。成员通过所选供应商读取对话；当前聊天不调用搜索或工具。': 'Chat history is stored on this computer. Members read the conversation through the selected providers. This chat uses neither search nor tools.',
    '新对话在退出软件后清除': 'Clear new chats when the app closes',
    '本对话置顶': 'Pinned in this chat',
    '删除当前对话…': 'Delete this chat…',
    '按标题搜索已归档的聊天': 'Search archived chats by title',
    '当前对话预算': 'Current chat budget',
    '成员阅读前文和撰写回复都会计入用量。开始聊天时无需预估，用量接近上限时可以追加。': 'Reading chat history and writing replies both count toward usage. You can add more when the chat nears its limit.',
    '追加一次': 'Add more usage',
    '成员与模型路由': 'Members and model routing',
    '新对话默认席位': 'Default seats for new chats',
    '为新对话的每个席位选择供应商和模型。昵称和头像也会显示在历史消息中。': 'Choose a provider and model for each seat in new chats. Nicknames and avatars also appear in chat history.',
    '重试保存': 'Retry save',
    '作品架': 'Artifacts',
    '关闭': 'Close',
    '织雀有新版本': 'A new Weaver version is available',
    '稍后提醒': 'Remind me later',
    '前往 GitHub 下载': 'Download on GitHub',
  };
  const app = {
    'provider.customOption': ['自定义 API 接口（手动填写）', 'Custom API endpoint (manual entry)'],
    'provider.customHelp': ['选择供应商支持的协议，填写接口地址和 API 密钥。点击「读取模型」选择模型，或手动填写模型 ID。', 'Choose a supported protocol and enter the endpoint URL and API key. Click Load models to select models, or enter model IDs manually.'],
    'provider.geminiCredits': ['符合条件的 Google AI Pro 和 Ultra 用户可在 Google AI Studio 领取每月 Google Cloud 额度，并通过付费 Gemini API 密钥在织雀等外部应用中使用这些额度。', 'In Google AI Studio, eligible Google AI Pro and Ultra subscribers can claim monthly Google Cloud credits and use them with a paid Gemini API key in external apps such as Weaver.'],
    'provider.geminiCreditsGuide': ['查看领取步骤', 'See how to claim credits'],
    'provider.nousBilling': ['使用 Nous Portal 开发者 API 密钥时，按用量扣除 API 额度。通过 Hermes 登录使用套餐内额度。', 'Requests made with a Nous Portal developer API key draw from API credits based on usage. Hermes sign-in uses the plan’s included usage.'],
    'app.language': ['界面语言', 'Interface language'],
    'app.requestFailed': ['请求失败（HTTP {status}）', 'Request failed (HTTP {status})'],
    'app.route.unselected': ['尚未选择', 'Not selected'],
    'app.route.chatgpt': ['ChatGPT 套餐（输出预算可能超出） / {model}', 'ChatGPT subscription (may exceed output budget) / {model}'],
    'app.route.skipSeat': ['不使用此席位', 'Do not use this seat'],
    'app.route.unavailable': ['不可用 · {model}', 'Unavailable · {model}'],
    'app.route.seat': ['席位 {number}', 'Seat {number}'],
    'app.route.avatar': ['头像', 'Avatar'],
    'app.route.nickname': ['昵称', 'Nickname'],
    'app.route.model': ['模型', 'Model'],
    'app.route.seatField': ['{seat}{field}', '{seat} {field}'],
    'app.route.localAvatar': ['本机图片头像', 'Local image avatar'],
    'app.route.restoreAvatar': ['恢复表情头像', 'Restore emoji avatar'],
    'app.route.current': ['当前对话：{models}', 'Current chat: {models}'],
    'app.shortcut.enter': ['Enter 发送 · Shift + Enter 换行', 'Enter to send · Shift + Enter for a new line'],
    'app.shortcut.modifier': ['Ctrl / ⌘ + Enter 发送 · Enter 换行', 'Ctrl / ⌘ + Enter to send · Enter for a new line'],
    'app.limits.context': ['上下文窗口须为 1 至 49,999 的整数。', 'The context window must be an integer from 1 to 49,999.'],
    'app.limits.reply': ['单条回复上限须为 1 至 8,192 的整数。', 'The per-reply limit must be an integer from 1 to 8,192.'],
    'app.limits.total': ['两项合计超过 50,000 token，请调低其中一项。', 'The combined limit is 50,000 tokens. Reduce one of the values.'],
    'app.prefs.pending': ['等待保存…', 'Waiting to save…'],
    'app.prefs.saved': ['设置已保存', 'Settings saved'],
    'app.prefs.saveFailed': ['保存失败。{error}', 'Could not save settings. {error}'],
    'app.prefs.openFailed': ['无法打开设置。{error}', 'Could not open settings. {error}'],
    'app.history.noMatches': ['没有匹配的聊天', 'No matching chats'],
    'app.history.empty': ['暂无对话', 'No chats yet'],
    'app.chat.member': ['聊天成员', 'Chat member'],
    'app.chat.members': ['聊天成员 ›', 'Chat members ›'],
    'app.chat.new': ['新对话', 'New chat'],
    'app.chat.loading': ['正在读取对话…', 'Loading conversation…'],
    'app.chat.deleted': ['此对话已删除。', 'This chat was deleted.'],
    'app.chat.typing': ['{name} 正在输入', '{name} is typing'],
    'app.chat.source': ['查看来源消息 {number}', 'View source message {number}'],
    'app.chat.user': ['用户', 'You'],
    'app.chat.summary': ['讨论总结', 'Discussion summary'],
    'app.chat.openBlind': ['查看盲答', 'View blind reply'],
    'app.chat.copy': ['复制', 'Copy'],
    'app.chat.copied': ['已复制消息。', 'Message copied.'],
    'app.chat.copyFailed': ['无法访问剪贴板，请选中消息文字复制。', 'Could not access the clipboard. Select the message text to copy it.'],
    'app.chat.quote': ['引用', 'Quote'],
    'app.chat.editResend': ['编辑并重发', 'Edit and resend'],
    'app.chat.saveArtifact': ['保存为作品', 'Save as artifact'],
    'app.chat.confirmStop': ['结束当前讨论？', 'End this discussion?'],
    'app.chat.confirmCommand': ['确认执行 {command}？', 'Run {command}?'],
    'app.chat.sent': ['已发送新消息。', 'New message sent.'],
    'app.chat.actionSent': ['已发送{label}。', 'Sent {label}.'],
    'app.chat.retry': ['重试', 'Retry'],
    'app.chat.mention': ['提及', 'Mention'],
    'app.chat.searchRoom': ['房间', 'Room'],
    'app.chat.searchFound': ['找到 {count} 条消息', 'Messages found: {count}'],
    'app.tools.discussion': ['讨论', 'Discussion'],
    'app.tools.pause': ['暂停', 'Pause'],
    'app.tools.resume': ['继续', 'Resume'],
    'app.tools.summary': ['总结', 'Summarize'],
    'app.tools.stop': ['结束', 'End'],
    'app.tools.style': ['风格', 'Style'],
    'app.tools.concise': ['简洁', 'Concise'],
    'app.tools.detailed': ['详细', 'Detailed'],
    'app.tools.mode': ['模式', 'Mode'],
    'app.tools.chat': ['闲聊', 'Chat'],
    'app.tools.brainstorm': ['头脑风暴', 'Brainstorm'],
    'app.tools.review': ['评审', 'Review'],
    'app.tools.debate': ['辩论', 'Debate'],
    'app.tools.turnSize': ['每轮发言数', 'Speakers per turn'],
    'app.emoji.agree': ['赞同', 'Agree'],
    'app.emoji.idea': ['想法', 'Idea'],
    'app.emoji.think': ['思考', 'Thinking'],
    'app.emoji.confirm': ['确认', 'Confirm'],
    'app.emoji.pin': ['重点', 'Highlight'],
    'app.emoji.celebrate': ['庆祝', 'Celebrate'],
    'app.emoji.watch': ['关注', 'Watching'],
    'app.emoji.support': ['支持', 'Support'],
    'app.usage.current': ['当前对话已用 {percent}', 'Current chat usage: {percent}'],
    'app.usage.confirm': ['为「{topic}」追加 50,000 单位对话用量？', 'Add 50,000 units to “{topic}”?'],
    'app.usage.renewed': ['已追加对话用量。', 'Chat usage allowance increased.'],
    'app.usage.check': ['请查看当前对话用量。', 'Check current chat usage.'],
    'app.connection.connecting': ['正在连接', 'Connecting'],
    'app.connection.online': ['实时连接', 'Live connection'],
    'app.connection.polling': ['轮询同步', 'Polling for updates'],
    'app.connection.failed': ['连接失败', 'Connection failed'],
    'app.update.description': ['版本 {version} 已可下载。解压新版后启动，原有房间记录会保留。', 'Version {version} is available. Extract and launch the new version to keep using your existing chats.'],
    'work.autoSplit': ['自动规划分工', 'Automatically plan assignments'],
    'work.commands.title': ['项目命令', 'Project commands'],
    'work.commands.scope': ['单成员提案使用自动写入权限时，可以运行这里登记的命令。', 'A single member can run these commands during a proposal with automatic writes enabled.'],
    'work.commands.permissionNote': ['删除、敏感文件及超过 1 MB 的文件需要人工确认。使用自动写入权限时，单成员提案可以自动运行项目命令。', 'Deletions, sensitive files, and files over 1 MB require manual approval. With automatic writes enabled, a single member can also run registered project commands during a proposal.'],
    'work.commands.autoAllConfirmation': ['成员的修改会直接写入这个文件夹，不再逐项询问。单成员提案还可运行已登记的项目命令。删除和敏感文件仍需你确认。你可以在结果里逐项撤销文件改动。', 'Members can create or modify project files directly. A single member can also run registered project commands during a proposal. Deletions and sensitive files still require approval. You can undo individual file changes from the results.'],
    'work.commands.empty': ['此项目尚未登记命令。', 'No commands registered for this project.'],
    'work.commands.loading': ['正在加载命令…', 'Loading commands…'],
    'work.commands.retry': ['重新加载命令', 'Reload commands'],
    'work.commands.add': ['新增命令', 'Add command'],
    'work.commands.edit': ['编辑命令', 'Edit command'],
    'work.commands.editNamed': ['编辑命令「{label}」', 'Edit command “{label}”'],
    'work.commands.deleteNamed': ['删除命令「{label}」', 'Delete command “{label}”'],
    'work.commands.confirmDelete': ['删除命令「{label}」？', 'Delete command “{label}”?'],
    'work.commands.save': ['保存命令', 'Save command'],
    'work.commands.label': ['命令标签', 'Command label'],
    'work.commands.args': ['参数列表', 'Argument list'],
    'work.commands.hint': ['第一行填可执行文件，之后每行一个参数。空格是参数的一部分，输入不会按 shell 命令行拆分。', 'Enter the executable on the first line, then one argument per line. Spaces are part of each argument. Weaver passes the list without shell-style splitting.'],
    'work.commands.cwd': ['工作目录（相对于项目根目录，留空使用根目录）', 'Working directory (relative to the project root, blank for the root)'],
    'work.commands.cwdPreview': ['工作目录：{path}', 'Working directory: {path}'],
    'work.commands.invalidLabel': ['命令标签须为 1–80 个字符，且不能含换行或空字符。', 'Enter a label of 1–80 characters without line breaks or null characters.'],
    'work.commands.invalidArgs': ['请输入 1–20 行，每行须有 1–200 个字符，且不能含空字符。', 'Enter 1–20 lines with 1–200 characters per line and no null characters.'],
    'work.commands.loadError': ['无法加载项目命令。', 'Could not load project commands.'],
    'work.commands.saveError': ['无法保存项目命令。', 'Could not save the project command.'],
    'work.commands.deleteError': ['无法删除项目命令。', 'Could not delete the project command.'],
    'work.commands.invalidDirectory': ['请输入项目内已存在的相对目录。', 'Enter an existing directory relative to the project root.'],
    '请先选择要管理命令的项目。': ['请先选择要管理命令的项目。', 'Select the project whose commands you want to manage.'],
    '请先信任此项目。': ['请先信任此项目。', 'Trust this project first.'],
    '未找到此命令。': ['未找到此命令。', 'This command could not be found.'],
    'work.commandStep.running': ['运行命令：{label}…', 'Running command: {label}…'],
    'work.commandStep.result': ['运行命令：{label} · {result}', 'Run command: {label} · {result}'],
    'work.commandStep.exit': ['退出码 {code}', 'Exit code {code}'],
    '超时已终止': ['超时已终止', 'Terminated after timeout'],
    '未知命令': ['未知命令', 'Unknown command'],
    '未找到此命令': ['未找到此命令', 'Command not found'],
    '无法运行': ['无法运行', 'Could not run the command'],
    'work.writeStep.running': ['提交文件改动：{paths}…', 'Submitting file changes: {paths}…'],
    'work.writeStep.result': ['提交文件改动：{paths} · {result}', 'Submit file changes: {paths} · {result}'],
    'work.writeStep.written': ['已写入 {path}', 'Wrote {path}'],
    'work.writeStep.pending': ['{path} 已记录为待确认，尚未写入磁盘', '{path} is awaiting approval'],
    '写入被拒绝：无法预览所选文件。': ['写入被拒绝：无法预览所选文件。', 'Write rejected because the selected files could not be previewed.'],
    '没有可应用的文件改动。': ['没有可应用的文件改动。', 'No file changes to apply.'],
    '存在冲突，需人工确认': ['存在冲突，需人工确认', 'Conflicting change requires manual approval'],
    '当前权限仅自动新建文件': ['当前权限仅自动新建文件', 'Current permissions allow automatic writes for new files only'],
    '删除文件需人工确认': ['删除文件需人工确认', 'Deleting files requires manual approval'],
    '路径超出项目目录，需人工确认': ['路径超出项目目录，需人工确认', 'Path outside the project requires manual approval'],
    '写入 .git 目录需人工确认': ['写入 .git 目录需人工确认', 'Writing to .git requires manual approval'],
    '疑似密钥或敏感配置文件需人工确认': ['疑似密钥或敏感配置文件需人工确认', 'Possible credentials or sensitive configuration require manual approval'],
    '超过 1 MB 的文件需人工确认': ['超过 1 MB 的文件需人工确认', 'Files over 1 MB require manual approval'],
    '包含残留脱敏占位符，需人工检查': ['包含残留脱敏占位符，需人工检查', 'Remaining redaction placeholders require manual review'],
    'work.delete.preview': ['（将删除此文件）', '(This file will be deleted)'],
    'work.delete.proposed': ['拟删除文件', 'Proposed deletion'],
    'work.delete.done': ['已删除', 'Deleted'],
    'work.delete.applied': ['已删除 {project} / {path}', 'Deleted {project} / {path}'],
    'work.delete.donePath': ['已删除：{path}。', 'Deleted {path}.'],
    'work.delete.apply': ['确认删除文件', 'Approve file deletion'],
    'work.delete.confirm': ['确认在「{project}」应用 {count} 项改动（含 {deletions} 项文件删除）？', 'Apply {count} change(s) in “{project}”, including {deletions} file deletion(s)?'],
    'work.delete.restored': ['已恢复「{path}」。', 'Restored “{path}”.'],
    'work.splitStep.running': ['正在规划分工…', 'Planning assignments…'],
    'work.splitStep.generated': ['已为 {count} 位成员规划分工', 'Planned assignments for {count} members'],
    'work.splitStep.limit': ['已为 {count} 位成员规划分工，其中 {skipped} 位因上下文超限未应用分工', 'Planned assignments for {count} members. Skipped {skipped} due to the context limit.'],
    'work.splitStep.skipped': ['未生成分工，按原任务进行', 'No assignments were generated. Continuing with the original task.'],
    'work.reviewVote.approve': ['投给 {model} · 赞成', 'Voted for {model} · Approve'],
    'work.reviewVote.revise': ['投给 {model} · 建议修改', 'Voted for {model} · Suggest revisions'],
    'work.voteSummary': ['获得 {approve} 票赞成、{revise} 票建议修改', 'Approval votes: {approve} · Revision votes: {revise}'],
  };
  for (const [key, [zh, en]] of Object.entries(app)) {
    catalogs['zh-CN'][key] = zh;
    catalogs.en[key] = en;
  }

  const attributes = ['aria-label', 'placeholder', 'title', 'label', 'data-keywords'];
  const bindingSelector = ['[data-i18n]', ...attributes.map(attribute => `[data-i18n-${attribute}]`)].join(',');
  const shellRoots = ['head > title', '#shade', '#sidebar', 'main', 'body > dialog'];
  const dynamic = '#room-title, #connection, #shortcut-hint, #work-title, #work-empty-title, #work-empty-hint, #work-get-started, #work-folder, #work-attach, #work-approval, #work-members, #work-task, #work-run, #work-context-hint, #work-preview-title, #work-tree-preview-title, #work-trust-project, #work-default-project';
  const bindings = [];

  function addMessages(messages) {
    for (const [locale, entries] of Object.entries(messages)) {
      if (Object.hasOwn(catalogs, locale)) Object.assign(catalogs[locale], entries);
    }
  }

  function t(key, values = {}) {
    const fallback = catalogs[defaultLanguage][key] ?? key;
    const message = catalogs[language][key] ?? (language === 'en' && Object.hasOwn(shell, key) ? shell[key] : fallback);
    return message.replace(/\{([\w]+)\}/g, (placeholder, name) => Object.hasOwn(values, name) ? String(values[name]) : placeholder);
  }

  function bindText(node, render) {
    const {data} = node;
    const before = data.match(/^\s*/)[0], after = data.match(/\s*$/)[0];
    let last = data;
    bindings.push(() => {
      if (!node.isConnected || node.data !== last) return;
      last = `${before}${render()}${after}`;
      if (node.data !== last) node.data = last;
    });
  }

  function bindAttribute(node, attribute, render) {
    let last = node.getAttribute(attribute);
    bindings.push(() => {
      if (!node.isConnected || node.getAttribute(attribute) !== last) return;
      last = render();
      if (node.getAttribute(attribute) !== last) node.setAttribute(attribute, last);
    });
  }

  function bindMarkup() {
    for (const node of document.querySelectorAll(bindingSelector)) {
      const key = node.getAttribute('data-i18n');
      if (key) {
        let text = [...node.childNodes].find(child => child.nodeType === Node.TEXT_NODE && child.data.trim());
        if (!text) text = node.appendChild(document.createTextNode(''));
        bindText(text, () => t(key));
      }
      for (const attribute of attributes) {
        const key = node.getAttribute(`data-i18n-${attribute}`);
        if (key) bindAttribute(node, attribute, () => t(key));
      }
    }
    for (const root of document.querySelectorAll(shellRoots.join(','))) {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const node = walker.currentNode;
        const text = node.data.trim();
        if (node.parentElement.closest(`script, style, [data-i18n], ${dynamic}`) || !Object.hasOwn(shell, text)) continue;
        bindText(node, () => language === 'en' ? shell[text] : text);
      }
      for (const node of [root, ...root.querySelectorAll(attributes.map(attribute => `[${attribute}]`).join(','))]) {
        if (node.matches(dynamic)) continue;
        for (const attribute of attributes) {
          const value = node.getAttribute(attribute);
          if (!node.hasAttribute(`data-i18n-${attribute}`) && Object.hasOwn(shell, value)) {
            bindAttribute(node, attribute, () => language === 'en' ? shell[value] : value);
          }
        }
      }
    }
  }

  function normalizeLanguage(locale) {
    return typeof locale === 'string' && Object.hasOwn(catalogs, locale) ? locale : defaultLanguage;
  }

  function setLanguage(locale) {
    const next = normalizeLanguage(locale);
    const previous = language;
    language = next;
    document.documentElement.lang = next;
    for (const apply of bindings) apply();
    if (previous !== next) window.dispatchEvent(new CustomEvent('weaver:languagechange', {detail: {language: next}}));
    return next;
  }

  window.weaverI18n = Object.freeze({t, addMessages, normalizeLanguage, setLanguage, get language() { return language; }});
  bindMarkup();
  setLanguage(defaultLanguage);
})();
