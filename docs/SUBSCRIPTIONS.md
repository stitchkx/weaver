# 直连订阅套餐

在「设置 → 模型供应商 → 直连订阅套餐与配置导入」选择套餐、填写订阅内模型和套餐 API 密钥。也可选择一个本机 JSON 文件预填这些字段。保存前的确认框会列出计费套餐、实际接口和全部模型。保存后在「成员与路由」选择对应供应商。Windows 使用当前用户的 DPAPI 保存密钥，其他平台仅保存在进程内存。保存不发起推理，供应商卡片的测试回复会消耗配额。

| 套餐 | 织雀支持范围 | 供应商文档 |
| --- | --- | --- |
| Synthetic 订阅 | 官方允许订阅用于第三方客户端。支持 OpenAI Chat Completions 和 Anthropic Messages。请在账户中核对所选模型及超额设置。 | [API](https://dev.synthetic.new/docs/api/overview) · [订阅适用范围](https://synthetic.new/blog/subscriptions) |
| NanoGPT Pro | 预设使用订阅专用接口 `https://api.nano-gpt.com/api/subscription/v1`：发现模型只列出订阅内的模型；导入旧的 `/api/v1` 配置时自动改用订阅接口。建议同时在供应商将所用密钥的 Billing 设置为 **Subscription only**。 | [API](https://nano-gpt.com/use-cases/llm-api) · [密钥计费设置](https://docs.nano-gpt.com/api-reference/miscellaneous/billing-override) · [当前订阅模型](https://api.nano-gpt.com/api/subscription/v1/models) |
| Z.AI GLM Coding Plan | Anthropic 和 OpenAI 协议均有文档。套餐限定官方工具名单，未列入织雀。 | [工具名单与接口](https://docs.z.ai/devpack/tool/others) |
| 阿里云 Qwen Coding Plan | 套餐供交互式编程工具使用。官方明确禁止应用后端、脚本等非交互式使用。织雀后端会依次调用多个席位。 | [套餐与使用限制](https://www.alibabacloud.com/help/en/model-studio/coding-plan) |

## 导入格式

以下为单供应商 JSON。`api_key` 可省略，导入后手动输入。所有字段都在本机处理；文件路径、其他配置字段及完整文件均不会发送到服务端。导入会检查接口与协议。支持的另一种格式是 Synthetic 官方 Claude Code 设置中的 `env.ANTHROPIC_BASE_URL`、`ANTHROPIC_API_KEY` 或 `ANTHROPIC_AUTH_TOKEN`，以及 `ANTHROPIC_MODEL` 和各档默认模型。应选择含独立供应商 API 密钥的配置。导入器不查找文件、展开环境变量或读取 OAuth 会话。

```json
{
  "base_url": "https://api.synthetic.new/openai/v1",
  "models": ["syn:large:text"]
}
```

## ChatGPT 账户授权评估

OpenAI 已为符合资格的开源、本机部署应用公布不依赖 CLI 的流程。客户端生成并持久化主机标识，以系统浏览器请求授权，使用 loopback 回调、state、nonce 和 PKCE。首次注册取得属于该用户和工作区的客户端 ID。交换授权码后须验证 ID token 和实际授予的推理 scopes，安全保存并更新令牌。授权后的 HTTP 请求使用 Responses API、`store: false` 和 `stream: true`，以 `response.completed` 验证成功。[官方流程](https://developers.openai.com/siwc/token-sharing-open-source) · [模型与推理](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

本项目采用 PolyForm Noncommercial 许可。现有资料未确认此发行方式具备开源注册资格，织雀没有启用 ChatGPT 登录，也没有使用私人客户端 ID。付费或远程托管应用另有合作方申请入口。普通 OpenAI 密钥走 API 平台账单。[接入资格](https://developers.openai.com/siwc/quickstart) · [合作方申请](https://openai.com/form/sign-in-with-chatgpt-interest/) · [项目许可](../LICENSE.md)

Magpie 的公开材料说明其网关可以汇集套餐密钥和已有代理登录，并支持发现其他工具保存的登录。织雀的套餐导入使用用户选定的单个供应商配置，直接向该供应商接口请求模型。[Magpie 项目说明](https://github.com/yetone/magpie) · [供应商和账户实现说明](https://github.com/yetone/magpie/blob/main/docs/subsystems/providers-accounts.md)
