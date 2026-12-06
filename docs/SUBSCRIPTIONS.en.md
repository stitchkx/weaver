# Model providers and subscriptions

[简体中文](SUBSCRIPTIONS.md)

Choose a connection method under **Settings → Model providers**. Once a provider is enabled and configured with model IDs, select its models under **Members and routing** in Chat or Work. Saving a configuration writes it locally. **Test reply** sends an inference request to the selected provider and may use its quota. Windows stores keys with the current user's DPAPI. Other platforms hold keys in memory until Weaver exits.

## Subscription keys

Open the direct subscription panel, select a plan, and enter its key and model IDs. The confirmation shows the plan, endpoint, and models. The provider controls included quotas and overage billing.

| Plan | Connection in Weaver | Provider documentation |
| --- | --- | --- |
| Synthetic | OpenAI Chat Completions or Anthropic Messages. Check your plan's included models and overage settings. | [API](https://dev.synthetic.new/docs/api/overview) · [Subscription terms](https://synthetic.new/blog/subscriptions) |
| NanoGPT Pro | Uses the subscription endpoint `https://api.nano-gpt.com/api/subscription/v1`. Set your key's Billing mode to **Subscription only** if you want to limit charges to your plan. Imports from the old `/api/v1` URL are switched to the subscription endpoint. | [Billing overrides](https://docs.nano-gpt.com/api-reference/miscellaneous/billing-override) · [Plan models](https://api.nano-gpt.com/api/subscription/v1/models) |
| MiniMax M Plan | Use a subscription key from the matching China mainland or global console. Both presets use OpenAI Chat Completions with M Plan quota and credits. | [China mainland](https://platform.minimaxi.com/docs/m-plan/other-tools) · [Global](https://platform.minimax.io/docs/m-plan/other-tools) |
| OpenCode Go | For coding collaboration. Use a Console key from a subscribed Go workspace. Weaver sends its own client identifier and a stable conversation ID to the Go endpoint. Extra Usage can draw from your pay-as-you-go balance after the plan allowance runs out. | [Go plan](https://opencode.ai/docs/console/go) · [Third-party clients](https://opencode.ai/docs/console/harnesses) |

A selected local JSON file can prefill `base_url`, `models` and an optional `api_key`. Synthetic Anthropic also accepts the vendor's Claude Code JSON configuration. Weaver submits the confirmed fields and keeps the original file and its path on your computer.

## API keys and custom providers

Under **Add provider**, use Anthropic Messages for Claude or the Google OpenAI-compatible API for Gemini. Eligible Google AI Pro and Ultra users can claim monthly Google Cloud credits in AI Studio and use a paid Gemini API key tied to the corresponding billing project. Google bills the Gemini API project. Nous Portal API keys draw pay-as-you-go API credits. Hermes uses its own signed-in plan allowance. [Claude accounts and APIs](https://support.claude.com/en/articles/13189465-log-in-to-your-claude-account) · [Google AI plans](https://aistudio.google.com/docs/google-ai-plans) · [Nous Portal billing](https://portal.nousresearch.com/compare/openrouter)

For a custom provider or relay, enter a display name, endpoint, API key, and model IDs. Choose OpenAI Chat Completions, OpenAI Responses, or Anthropic Messages according to what your endpoint supports. Use HTTPS or loopback HTTP. Before saving, click **Load models** to select models from the provider's catalog, or enter model IDs manually. Then save the provider. If you are running the local Hermes inference proxy, enter its loopback address and a placeholder key. For the Nous proxy, select OpenAI Chat Completions. Hermes manages the upstream credential. [Hermes inference proxy](https://github.com/NousResearch/hermes-agent/tree/main/hermes_cli/proxy)

## Account login and Magpie

Weaver offers local ChatGPT sign-in on Windows. Model access and inference depend on the scopes OpenAI grants to the account and client. Standard OpenAI API keys use API platform billing. [OpenAI sign-in](https://developers.openai.com/siwc/token-sharing-open-source) · [Inference scopes and models](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)

Magpie exposes models it has been configured to serve over its local HTTP gateway. Weaver reads that catalog while Magpie manages the accounts. Use Cursor models that Magpie already serves. Availability and billing depend on the Magpie configuration. Cursor's public Cloud Agents API creates and manages cloud agents. [Magpie account handling](https://github.com/yetone/magpie/blob/v0.1.5561/docs/subsystems/providers-accounts.md) · [Cursor Cloud Agents API](https://cursor.com/docs/cloud-agent/api/endpoints)

Direct subscription connections for Claude Pro/Max, GitHub Copilot, Kimi Code, Z.AI GLM Coding Plan, and Qwen Coding Plan are unavailable. Anthropic offers API keys to third-party clients. GitHub offers a Copilot SDK for applications. Kimi Code has separate billing from the Kimi API, and the Z.AI and Qwen coding plans restrict eligible tools or usage. [Claude third-party access](https://support.claude.com/en/articles/13189465-log-in-to-your-claude-account) · [Copilot SDK authentication](https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/authenticate) · [Kimi products](https://platform.kimi.ai/docs/guide/troubleshooting) · [Z.AI supported tools](https://docs.z.ai/devpack/tool/others) · [Qwen Coding Plan](https://www.alibabacloud.com/help/en/model-studio/coding-plan)
