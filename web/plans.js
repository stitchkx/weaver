'use strict';

(() => {
  const panel = document.getElementById('subscription-plans');
  const plans = [
    {name: 'Synthetic 订阅 · Anthropic', label: 'Synthetic subscription · Anthropic', protocol: 'anthropic', base_url: 'https://api.synthetic.new/anthropic/v1', model: 'syn:large:text', terms: '确认模型包含在当前订阅内，并核对账户的超额计费设置。', en: 'Check that your plan includes the model and review your overage settings.', docs: 'https://dev.synthetic.new/docs/api/overview'},
    {name: 'Synthetic 订阅 · OpenAI', label: 'Synthetic subscription · OpenAI', protocol: 'openai', base_url: 'https://api.synthetic.new/openai/v1', model: 'syn:large:text', terms: '确认模型包含在当前订阅内，并核对账户的超额计费设置。', en: 'Check that your plan includes the model and review your overage settings.', docs: 'https://dev.synthetic.new/docs/api/overview'},
    {name: 'NanoGPT Pro', protocol: 'openai', base_url: 'https://api.nano-gpt.com/api/subscription/v1', model: '', terms: '使用 NanoGPT 的订阅专用接口。建议在 NanoGPT 将此密钥的 Billing 设为 Subscription only。', en: 'This uses the NanoGPT subscription endpoint. Set the key’s Billing mode to Subscription only to limit charges to the plan.', docs: 'https://docs.nano-gpt.com/api-reference/miscellaneous/billing-override'},
    {name: 'MiniMax M Plan · 中国大陆', protocol: 'openai', base_url: 'https://api.minimax.cn/v1', model: '', terms: '使用中国大陆控制台的 M Plan 订阅密钥。调用使用套餐额度和 M Plan 积分。', en: 'Use an M Plan subscription key from the China mainland console. Calls use M Plan quota and credits.', label: 'MiniMax M Plan · China mainland', docs: 'https://platform.minimaxi.com/docs/m-plan/other-tools'},
    {name: 'MiniMax M Plan · 国际', protocol: 'openai', base_url: 'https://api.minimax.io/v1', model: '', terms: '使用国际站控制台的 M Plan 订阅密钥。调用使用套餐额度和 M Plan 积分。', en: 'Use an M Plan subscription key from the global console. Calls use M Plan quota and credits.', label: 'MiniMax M Plan · Global', docs: 'https://platform.minimax.io/docs/m-plan/other-tools'},
    {name: 'OpenCode Go', protocol: 'openai', base_url: 'https://opencode.ai/inference/go/openai/v1', model: '', terms: '用于编程协作。使用已订阅 Go 的工作区 Console 密钥。开启 Extra Usage 后，超出套餐额度会扣按量余额。', en: 'For coding collaboration. Use a Console key from a Go workspace. Extra Usage draws from your pay-as-you-go balance after the plan allowance runs out.', docs: 'https://opencode.ai/docs/console/go'},
  ];
  const english = () => window.weaverI18n.language === 'en';
  const text = (zh, en) => english() ? en : zh;
  const planName = plan => text(plan.name, plan.label || plan.name);
  const planTerms = plan => text(plan.terms, plan.en || plan.terms);
  function node(tag, text) {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    return n;
  }
  function link(text, href) {
    const a = node('a', text);
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }
  const form = node('form');
  form.autocomplete = 'off';
  const localizedText = [];
  function localized(tag, zh, en) {
    const element = node(tag);
    const label = document.createTextNode(text(zh, en));
    element.append(label);
    localizedText.push(() => { label.data = text(zh, en); });
    return element;
  }
  function field(zh, en, tag) {
    const control = node(tag);
    const wrapper = localized('label', zh, en);
    wrapper.append(control);
    form.append(wrapper);
    return control;
  }
  const file = field('从本机导入单个供应商 JSON（可选）', 'Import a local provider JSON file (optional)', 'input');
  file.type = 'file';
  file.accept = '.json,application/json';
  form.append(localized('small', '支持 base_url、models、api_key 配置，或 Synthetic 的 Claude Code settings.json。仅读取你选择的文件；确认后保存。',
    'Import base_url, models and api_key, or a Synthetic Claude Code settings.json file. Review the selected file before saving.'));
  const select = field('计费套餐与协议', 'Subscription and protocol', 'select');
  for (const [index, plan] of plans.entries()) {
    const option = node('option', planName(plan));
    option.value = String(index);
    select.append(option);
  }
  const address = field('接口地址', 'Endpoint URL', 'input');
  address.readOnly = true;
  const models = field('订阅内模型 ID（每行一个）', 'Included model IDs (one per line)', 'textarea');
  models.required = true;
  const key = field('套餐 API 密钥', 'Subscription API key', 'input');
  key.type = 'password'; key.required = true; key.autocomplete = 'new-password';
  const details = node('p');
  form.append(details);
  const submit = localized('button', '核对并保存订阅', 'Review and save subscription');
  submit.type = 'submit';
  form.append(submit);
  const status = node('p');
  status.setAttribute('role', 'status');
  panel.append(form, status);
  const limits = node('p');
  function renderLimits() {
    limits.replaceChildren(
      link('Z.AI GLM Coding Plan', 'https://docs.z.ai/devpack/tool/others'),
      text(' 限官方列出的工具，织雀未列入。', ' is limited to the listed clients. '),
      link(text('阿里云 Qwen Coding Plan', 'Alibaba Cloud Qwen Coding Plan'), 'https://www.alibabacloud.com/help/en/model-studio/coding-plan'),
      text(' 限交互式编程工具，禁止应用后端和自动调用。', ' is for interactive coding tools. '),
      link(text('ChatGPT 账户授权', 'ChatGPT sign-in'), 'https://developers.openai.com/siwc/token-sharing-open-source'),
      text(' 适用于有资格使用套餐的账户。OpenAI API 密钥单独计费。', ' requires an eligible account. OpenAI API keys use separate billing.'),
    );
  }
  renderLimits();
  panel.append(limits);
  let generation = 0;
  function renderTerms() {
    const plan = plans[select.selectedIndex];
    details.replaceChildren(planTerms(plan), ' ', link(english() ? 'Provider documentation' : '供应商文档', plan.docs));
    if (plan.name === 'NanoGPT Pro') details.append(' ', link(english() ? 'Plan model catalog' : '订阅模型目录', 'https://api.nano-gpt.com/api/subscription/v1/models'));
  }
  window.addEventListener('weaver:languagechange', () => {
    for (const update of localizedText) update();
    for (const [index, option] of Array.from(select.options).entries()) option.textContent = planName(plans[index]);
    renderLimits();
    renderTerms();
  });
  function reset() {
    generation++;
    const plan = plans[select.selectedIndex];
    address.value = plan.base_url;
    models.value = plan.model;
    key.value = ''; file.value = ''; status.textContent = '';
    renderTerms();
  }
  reset();
  select.onchange = reset;
  function clear() { select.selectedIndex = 0; reset(); }
  panel.addEventListener('toggle', () => { if (!panel.open) clear(); });
  prefsDialog.addEventListener('close', () => { panel.open = false; clear(); });
  prefsDialog.addEventListener('click', event => {
    if (event.target.closest('[data-category], #provider-add')) { panel.open = false; clear(); }
  });
  file.onchange = async () => {
    const selected = file.files[0];
    reset();
    if (!selected) return;
    const version = generation;
    try {
      if (selected.size > 262144) throw Error();
      const data = JSON.parse(await selected.text());
      if (version !== generation) return;
      const env = data.env;
      const url = (env ? env.ANTHROPIC_BASE_URL : data.base_url).replace(/\/$/, '');
      const index = plans.findIndex(p => p.base_url === url || (p.protocol === 'anthropic' && p.base_url === url + '/v1') || (url === 'https://api.synthetic.new/v1' && p.base_url === 'https://api.synthetic.new/openai/v1') || (url === 'https://api.nano-gpt.com/api/v1' && p.base_url === 'https://api.nano-gpt.com/api/subscription/v1'));
      if (index < 0 || (env && plans[index].protocol !== 'anthropic') || (data.protocol && data.protocol !== plans[index].protocol)) throw Error();
      const secret = env ? env.ANTHROPIC_API_KEY || env.ANTHROPIC_AUTH_TOKEN : data.api_key;
      const ids = env ? [env.ANTHROPIC_MODEL, env.ANTHROPIC_DEFAULT_SONNET_MODEL, env.ANTHROPIC_DEFAULT_OPUS_MODEL, env.ANTHROPIC_DEFAULT_HAIKU_MODEL].filter(Boolean) : data.models ?? (data.model ? [data.model] : []);
      if (!Array.isArray(ids) || ids.length > 256 || ids.some(id => typeof id !== 'string' || !/^[a-z\d_.:-][a-z\d_./:@+-]{0,254}$/i.test(id)) || (secret != null && (typeof secret !== 'string' || !/^[!-~]{1,8192}$/.test(secret) || /[$<>]/.test(secret) || ids.some(id => id.includes(secret))))) throw Error();
      select.selectedIndex = index; reset();
      key.value = secret || ''; models.value = [...new Set(ids)].join('\n');
      status.textContent = text('已读取选定配置。请核对套餐、地址和模型。', 'Configuration loaded. Review the plan, endpoint and models.');
    } catch {
      if (version === generation) status.textContent = text('无法导入。请选择支持的套餐端点和配置格式（最大 256 KiB）。', 'Import failed. Choose a supported plan endpoint and configuration file (up to 256 KiB).');
    }
  };
  let saving = false;
  form.onsubmit = async event => {
    event.preventDefault();
    if (saving) return;
    const plan = plans[select.selectedIndex];
    const ids = [...new Set(models.value.split(/[\n,，]+/).map(id => id.trim()).filter(Boolean))];
    if (!ids.length || ids.some(id => id.includes(key.value))) { status.textContent = text('请核对模型 ID。', 'Check the model IDs.'); return; }
    const prompt = english() ? `Save this subscription?\n\n${planName(plan)}\n${plan.base_url}\nModels: ${ids.join(', ')}\n\n${planTerms(plan)}` : `确认使用以下订阅套餐？\n\n${plan.name}\n${plan.base_url}\n模型：${ids.join('、')}\n\n${plan.terms}`;
    if (!confirm(prompt)) return;
    saving = true; form.inert = true;
    try {
      await json('/api/providers', {name: plan.name, protocol: plan.protocol, base_url: plan.base_url, models: ids, enabled: true, source: 'subscription', api_key: key.value});
      clear();
      status.textContent = text('订阅已保存。可在成员与路由中选择模型。', 'Subscription saved. Choose a model under Members and routing.');
      try { await providerSettings.refresh(); } catch { status.textContent += text(' 请重新打开设置刷新列表。', ' Reopen Settings to refresh the list.'); }
    } catch (error) { status.textContent = error.message; }
    finally { saving = false; form.inert = false; }
  };
})();
