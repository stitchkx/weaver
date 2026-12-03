'use strict';

(() => {
  const panel = document.getElementById('subscription-plans');
  const plans = [
    {name: 'Synthetic 订阅 · Anthropic', protocol: 'anthropic', base_url: 'https://api.synthetic.new/anthropic/v1', model: 'syn:large:text', terms: '确认模型包含在当前订阅内，并核对账户的超额计费设置。', docs: 'https://dev.synthetic.new/docs/api/overview'},
    {name: 'Synthetic 订阅 · OpenAI', protocol: 'openai', base_url: 'https://api.synthetic.new/openai/v1', model: 'syn:large:text', terms: '确认模型包含在当前订阅内，并核对账户的超额计费设置。', docs: 'https://dev.synthetic.new/docs/api/overview'},
    {name: 'NanoGPT Pro', protocol: 'openai', base_url: 'https://api.nano-gpt.com/api/subscription/v1', model: '', terms: '使用 NanoGPT 的订阅专用接口：发现模型只列出订阅内的模型。建议同时在 NanoGPT 将此密钥的 Billing 设为 Subscription only，双重防止扣余额。', docs: 'https://docs.nano-gpt.com/api-reference/miscellaneous/billing-override'},
  ];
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
  function field(label, tag) {
    const control = node(tag);
    const wrapper = node('label', label);
    wrapper.append(control);
    form.append(wrapper);
    return control;
  }
  const file = field('从本机导入单个供应商 JSON（可选）', 'input');
  file.type = 'file';
  file.accept = '.json,application/json';
  form.append(node('small', '支持 base_url、models、api_key 配置，或 Synthetic 的 Claude Code settings.json。仅读取你选择的文件；确认后保存。'));
  const select = field('计费套餐与协议', 'select');
  for (const plan of plans) select.append(node('option', plan.name));
  const address = field('接口地址', 'input');
  address.readOnly = true;
  const models = field('订阅内模型 ID（每行一个）', 'textarea');
  models.required = true;
  const key = field('套餐 API 密钥', 'input');
  key.type = 'password'; key.required = true; key.autocomplete = 'new-password';
  const details = node('p');
  form.append(details);
  const submit = node('button', '核对并保存订阅');
  submit.type = 'submit';
  form.append(submit);
  const status = node('p');
  status.setAttribute('role', 'status');
  panel.append(form, status);
  const limits = node('p');
  limits.append(link('Z.AI GLM Coding Plan', 'https://docs.z.ai/devpack/tool/others'), ' 限官方列出的工具，织雀未列入。', link('阿里云 Qwen Coding Plan', 'https://www.alibabacloud.com/help/en/model-studio/coding-plan'), ' 限交互式编程工具，禁止应用后端和自动调用。', link('ChatGPT 账户授权', 'https://developers.openai.com/siwc/token-sharing-open-source'), ' 支持符合条件的应用经 OAuth 使用 Responses API；请使用上方的 ChatGPT 登录，OpenAI API 密钥单独计费。');
  panel.append(limits);
  let generation = 0;
  function reset() {
    generation++;
    const plan = plans[select.selectedIndex];
    address.value = plan.base_url;
    models.value = plan.model;
    key.value = ''; file.value = ''; status.textContent = '';
    details.replaceChildren(plan.terms, ' ', link('供应商文档', plan.docs));
    if (plan.name === 'NanoGPT Pro') details.append(' ', link('订阅模型目录', 'https://api.nano-gpt.com/api/subscription/v1/models'));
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
      status.textContent = '已读取选定配置。请核对套餐、地址和模型。';
    } catch {
      if (version === generation) status.textContent = '无法导入。请选择支持的套餐端点和配置格式（最大 256 KiB）。';
    }
  };
  let saving = false;
  form.onsubmit = async event => {
    event.preventDefault();
    if (saving) return;
    const plan = plans[select.selectedIndex];
    const ids = [...new Set(models.value.split(/[\n,，]+/).map(id => id.trim()).filter(Boolean))];
    if (!ids.length || ids.some(id => id.includes(key.value))) { status.textContent = '请核对模型 ID。'; return; }
    if (!confirm(`确认使用以下订阅套餐？\n\n${plan.name}\n${plan.base_url}\n模型：${ids.join('、')}\n\n${plan.terms}`)) return;
    saving = true; form.inert = true;
    try {
      await json('/api/providers', {name: plan.name, protocol: plan.protocol, base_url: plan.base_url, models: ids, enabled: true, source: 'subscription', api_key: key.value});
      clear();
      status.textContent = '订阅已保存。可在成员与路由中选择模型。';
      try { await providerSettings.refresh(); } catch { status.textContent += ' 请重新打开设置刷新列表。'; }
    } catch (error) { status.textContent = error.message; }
    finally { saving = false; form.inert = false; }
  };
})();
