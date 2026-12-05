# 模型供应商与订阅

[English](SUBSCRIPTIONS.en.md)

在「设置 → 模型供应商」选择接入方式。已启用且配置了模型的供应商可以在「成员与路由」选为对话或工作的席位。保存配置只写本机。点击「测试回复」会向选定供应商发出推理请求，可能消耗额度。Windows 使用当前用户的 DPAPI 保存密钥，其他平台的密钥仅保存在运行内存中。

## 套餐密钥

打开「直连订阅套餐与配置导入」，选择套餐，填入该套餐的密钥和模型 ID。确认框会显示套餐、服务地址和模型。额度和超额行为由供应商控制。

| 套餐 | 在织雀中使用 | 供应商文档 |
| --- | --- | --- |
| Synthetic | 支持 OpenAI Chat Completions 和 Anthropic Messages。请核对订阅内的模型和超额设置。 | [API](https://dev.synthetic.new/docs/api/overview) · [订阅适用范围](https://synthetic.new/blog/subscriptions) |
| NanoGPT Pro | 使用订阅专用的 `https://api.nano-gpt.com/api/subscription/v1`。建议将密钥的 Billing 设为 **Subscription only**。旧 `/api/v1` 配置导入时会改用订阅接口。 | [密钥计费设置](https://docs.nano-gpt.com/api-reference/miscellaneous/billing-override) · [订阅内模型](https://api.nano-gpt.com/api/subscription/v1/models) |
| MiniMax M Plan | 分中国大陆与国际站，均支持 OpenAI Chat Completions。使用对应控制台的 M Plan 订阅密钥，调用可使用套餐额度和 M Plan 积分。 | [中国大陆](https://platform.minimaxi.com/docs/m-plan/other-tools) · [国际站](https://platform.minimax.io/docs/m-plan/other-tools) |
| OpenCode Go | 用于编程协作。使用已订阅 Go 的工作区 Console 密钥及 Go 专用端点。织雀发送自身客户端标识和对话标识。开启 Extra Usage 后，超额调用可扣按量余额。 | [Go 套餐](https://opencode.ai/docs/console/go) · [第三方客户端](https://opencode.ai/docs/console/harnesses) |

可选择一个本机 JSON 文件预填 `base_url`、`models` 和可选的 `api_key`。Synthetic Anthropic 也支持供应商提供的 Claude Code JSON 配置。只提交用户核对后的字段，配置文件路径和原始文件留在本机。示例中的模型 ID 用实际套餐内的模型替换。

```json
{
  "base_url": "https://api.synthetic.new/openai/v1",
  "models": ["syn:large:text"]
}
```

## API 密钥与自定义供应商

打开「添加供应商」。Claude 使用 Anthropic 的 Messages API，Gemini 使用 Google 的 OpenAI 兼容 API。Google AI Pro 或 Ultra 用户可先在 AI Studio 领取每月 Google Cloud 赠金，再配置绑定到相应计费项目的付费 Gemini API Key。用量按 Gemini API 项目计费。Nous Portal API Key 也按 API 用量从余额扣除，Hermes 登录后的套餐内额度由 Hermes 使用。[Claude 账户与 API](https://support.claude.com/en/articles/13189465-log-in-to-your-claude-account) · [Google AI 计划](https://aistudio.google.com/docs/google-ai-plans) · [Nous Portal 计费](https://portal.nousresearch.com/compare/openrouter)

自定义供应商和中转可填写显示名称、接口地址、相应密钥和模型 ID。选择服务商支持的 OpenAI Chat Completions、OpenAI Responses 或 Anthropic Messages。地址使用 HTTPS 或本机回环 HTTP。保存前可点击「读取模型」，从供应商的模型目录中选择；也可手动填写模型 ID。选定模型后再保存供应商。已自行启动 Hermes 本机推理代理时，也可填入代理的回环地址和占位密钥。Nous 代理使用 OpenAI Chat Completions，并由 Hermes 管理真实凭据。[Hermes 本机推理代理](https://github.com/NousResearch/hermes-agent/tree/main/hermes_cli/proxy)

## 账户登录与 Magpie

织雀有 Windows 本机 ChatGPT 授权入口。实际可用模型和推理额度取决于 OpenAI 是否授予当前账户和客户端相应权限。OpenAI API 密钥走 API 平台账单。[OpenAI 账户授权](https://developers.openai.com/siwc/token-sharing-open-source) · [推理权限与模型](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

Magpie 可以通过本机 HTTP 网关提供已经在 Magpie 里配置并公开给网关的模型。织雀从网关读模型目录，供应商账号由 Magpie 管理。Cursor 的公开 Cloud Agents API 用于启动和管理云代理。可使用 Magpie 网关中已提供的 Cursor 模型；实际权限和计费由 Magpie 的配置决定。[Magpie 账户机制](https://github.com/yetone/magpie/blob/v0.1.5561/docs/subsystems/providers-accounts.md) · [Cursor Cloud Agents API](https://cursor.com/docs/cloud-agent/api/endpoints)

Claude Pro/Max、GitHub Copilot、Kimi Code、Z.AI GLM Coding Plan 和 Qwen Coding Plan 暂无织雀直连套餐入口。Claude 的第三方客户端可用正式 API 密钥。GitHub 另有面向应用的 Copilot SDK。Kimi Code 与 Kimi 开放平台各自计费，Z.AI 和阿里云的编程套餐受客户端或场景限制。[Claude 第三方接入](https://support.claude.com/en/articles/13189465-log-in-to-your-claude-account) · [Copilot SDK 认证](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/authenticate) · [Kimi 产品区别](https://platform.kimi.ai/docs/guide/troubleshooting) · [Z.AI 支持的工具](https://docs.z.ai/devpack/tool/others) · [Qwen Coding Plan](https://www.alibabacloud.com/help/en/model-studio/coding-plan)
