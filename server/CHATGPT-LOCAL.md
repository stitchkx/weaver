# ChatGPT 套餐连接（个人本机 Windows）

打开设置 → 供应商 → ChatGPT Plus / Pro，选择 Continue with ChatGPT。在系统浏览器选择账户、工作区并允许使用套餐。返回织雀，在成员与路由中选择 ChatGPT 套餐模型。可添加不同注册，在本机切换账户、刷新目录或断开当前连接。ChatGPT 设置中的用量控制适用于该账户的应用。

每轮输出长度是提示目标。此预览接口不接受 `max_output_tokens`，单轮实际用量可能超过预算。服务返回用量时采用实际值，否则估算。账户或策略拒绝请求时，请查看授权及套餐用量。

本实现直接使用已公开的 OAuth/OIDC、模型目录和 Responses HTTP 协议。使用 Windows 当前用户 DPAPI 加密注册、令牌及身份；在同一数据目录重启可复用连接。便携程序可复制到新机器；新机器或其他 Windows 用户需用独立数据目录重新登录。运行包包含 Python 源码、PyJWT（MIT）与 cryptography（Apache-2.0 或 BSD-3-Clause）；具体许可见随包的 dist-info 目录。

OpenAI Cookbook 明确将个人本地项目列为可使用 ChatGPT 套餐的类别。用户须有符合条件的 Plus 或 Pro 套餐、工作区权限和实际授权。公开发布须另核对开源项目资格、服务条款及品牌指南。付费、商业或远程托管应用须按 OpenAI 的申请流程确认资格；本机连接不授予托管运营权。

- https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt
- https://developers.openai.com/siwc/token-sharing-open-source/sign-in
- https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions
- https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference
- https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations
- https://openai.com/form/sign-in-with-chatgpt-interest/
