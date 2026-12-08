'use strict';

const providerSettings = (() => {
  const root = '/api/providers';
  const magpiePath = '/api/magpie';
  const ui = window.weaverI18n;
  const gatewayMessages = {
    title: ['Magpie 本机网关', 'Magpie local gateway'],
    ready: ['已连接 · {count} 个可用模型', 'Connected · {count} available models'],
    empty: ['已连接 · Magpie 未列出可用的聊天模型', 'Connected · Magpie listed no available chat models'],
    unavailable: ['无法读取模型目录 · 请检查 Magpie 和网关端口', 'Could not read models · Check Magpie and the gateway port'],
    offline: ['未连接 · 请启动 Magpie', 'Offline · Start Magpie'],
    unknown: ['暂时无法读取网关状态', 'Could not read the gateway status'],
    environment: ['请在本机启动 Magpie 并登录，确认网关监听 127.0.0.1:{port}。当前端口由 ROUNDTABLE_MAGPIE_PORT 指定；如需在织雀中修改，请移除此环境变量后重启织雀。',
      'Start Magpie on this computer, sign in, and verify that the gateway is listening on 127.0.0.1:{port}. ROUNDTABLE_MAGPIE_PORT sets this port. To change it in Weaver, remove the environment variable and restart Weaver.'],
    setup: ['请在本机启动 Magpie 并登录，确认网关监听 127.0.0.1。默认端口为 {port}；如果 Magpie 使用其他端口，在此填写它显示的网关端口。',
      'Start Magpie on this computer, sign in, and verify that the gateway is listening on 127.0.0.1. The default port is {port}. If Magpie uses another port, enter the gateway port it shows.'],
    port: ['网关端口', 'Gateway port'],
    reset: ['留空可恢复默认端口。', 'Leave blank to restore the default port.'],
    retry: ['重新检查连接', 'Check connection'],
    save: ['保存端口并检查', 'Save port and check connection'],
    invalid: ['请输入 1 至 65535 的整数端口。', 'Enter a whole-number port from 1 to 65535.'],
    loading: ['正在读取 Magpie 模型目录…', 'Reading the Magpie model catalog…'],
    connected: ['Magpie 已连接。可在「成员与路由」中选择模型。', 'Magpie is connected. Choose models in Members and routing.'],
  };
  ui.addMessages(Object.fromEntries(['zh-CN', 'en'].map((locale, index) => [locale, Object.fromEntries(
    Object.entries(gatewayMessages).map(([key, values]) => [`magpie.${key}`, values[index]]),
  )])));
  const magpieText = (key, values) => ui.t(`magpie.${key}`, values);
  const discoveryMessages = {
    action: ['读取模型', 'Load models'],
    missingAddress: ['请输入接口地址。', 'Enter the endpoint URL.'],
    missingKey: ['请输入供应商密钥以读取模型。', 'Enter the provider API key to load models.'],
    loading: ['正在读取模型目录…', 'Loading models…'],
    loaded: ['勾选需要的模型，然后保存供应商。', 'Select the models you want and save the provider.'],
    empty: ['接口未返回模型，可手动填写模型 ID。', 'The endpoint returned no models. You can enter model IDs manually.'],
  };
  ui.addMessages(Object.fromEntries(['zh-CN', 'en'].map((locale, index) => [locale, Object.fromEntries(
    Object.entries(discoveryMessages).map(([key, values]) => [`provider.discovery.${key}`, values[index]]),
  )])));
  const discoveryText = key => ui.t(`provider.discovery.${key}`);
  const layoutMessages = {
    payg: ['按量付费', 'Pay-as-you-go'],
    plan: ['套餐', 'Plan'],
    gateway: ['网关', 'Gateway'],
    modelsCount: ['{count} 个模型', '{count} models'],
    keySet: ['密钥 ••••', 'Key ••••'],
    keyUnset: ['未设置密钥', 'No key'],
    groupApi: ['API 密钥', 'API keys'],
    groupApiIntl: ['国际', 'International'],
    groupApiCn: ['国内', 'China'],
    groupRelay: ['第三方中转', 'Third-party relays'],
    groupSub: ['订阅登录', 'Subscription sign-in'],
    addedBadge: ['已添加', 'Added'],
    chatgptSub: ['本机账户授权登录', 'Local account sign-in'],
    plansTitle: ['直连订阅套餐', 'Direct subscription plans'],
    plansSub: ['Synthetic · NanoGPT · MiniMax · OpenCode', 'Synthetic · NanoGPT · MiniMax · OpenCode'],
    magpieSub: ['本机多模型网关', 'Local multi-model gateway'],
    relayOpenAI: ['OpenAI 兼容中转', 'OpenAI-compatible relay'],
    relayResponses: ['Responses 兼容中转', 'Responses-compatible relay'],
    relayAnthropic: ['Anthropic 兼容中转', 'Anthropic-compatible relay'],
  };
  ui.addMessages(Object.fromEntries(['zh-CN', 'en'].map((locale, index) => [locale, Object.fromEntries(
    Object.entries(layoutMessages).map(([key, values]) => [`provider.layout.${key}`, values[index]]),
  )])));
  const layoutText = (key, values) => ui.t(`provider.layout.${key}`, values);
  const form = $('provider-form');
  const status = $('provider-status');
  const discoverButton = $('provider-discover');
  const discovered = $('discovered-models');
  discoverButton.textContent = discoveryText('action');
  discoverButton.hidden = false;
  const presets = {
    OpenAI: ['openai', 'https://api.openai.com/v1', ''],
    Anthropic: ['anthropic', 'https://api.anthropic.com/v1', ''],
    DeepSeek: ['openai', 'https://api.deepseek.com', 'deepseek-flash\ndeepseek-v4-pro'],
    Qwen: ['openai', 'https://dashscope.aliyuncs.com/compatible-mode/v1', ''],
    Gemini: ['openai', 'https://generativelanguage.googleapis.com/v1beta/openai/', ''],
    OpenRouter: ['openai', 'https://openrouter.ai/api/v1', ''],
    'Nous Portal API': ['openai', 'https://inference-api.nousresearch.com/v1', ''],
    'xAI Grok': ['responses', 'https://api.x.ai/v1', ''],
    'Kimi API': ['openai', 'https://api.moonshot.ai/v1', ''],
    'Z.AI GLM API': ['openai', 'https://api.z.ai/api/paas/v4', ''],
    custom: ['openai', '', ''],
    'relay-openai': ['openai', '', ''],
    'relay-responses': ['responses', '', ''],
    'relay-anthropic': ['anthropic', '', ''],
  };
  const protocols = {
    openai: ['OpenAI Chat Completions', '/chat/completions'],
    responses: ['OpenAI Responses', '/responses'],
    anthropic: ['Anthropic Messages', '/messages'],
  };
  const siteUrls = {
    OpenAI: 'https://platform.openai.com',
    Anthropic: 'https://console.anthropic.com',
    DeepSeek: 'https://platform.deepseek.com',
    Qwen: 'https://dashscope.console.aliyun.com',
    Gemini: 'https://aistudio.google.com',
    OpenRouter: 'https://openrouter.ai',
    'Nous Portal API': 'https://portal.nousresearch.com',
    'xAI Grok': 'https://console.x.ai',
    'Kimi API': 'https://platform.moonshot.ai',
    'Z.AI GLM API': 'https://open.bigmodel.cn',
    chatgpt: 'https://chatgpt.com',
  };
  let savedRows = [];
  let magpieSettings;
  let editing = null;
  let generation = 0;
  let discoveryVersion = 0;
  let refreshId = 0;
  let busy = false;
  let category = '';
  let lastTrigger = null;
  let formSnapshot = null;

  function resetDiscovery() {
    discoveryVersion++;
    discoverButton.disabled = false;
    discovered.replaceChildren();
    if (!form.hidden) status.textContent = '';
  }
  function maskAccount(value) {
    const raw = String(value || '');
    if ($('provider-mask-accounts')?.checked === false) return raw;
    return raw.replace(/([a-zA-Z0-9._%+-])([a-zA-Z0-9._%+-]*)@([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})/g, '$1***@$3');
  }
  const brandRules = [
    ['chatgpt', /\bchatgpt\b|chatgpt\.com/i],
    ['openai', /\bopenai\b|api\.openai\.com/i],
    ['anthropic', /\banthropic\b|\bclaude\b|anthropic\.com/i],
    ['deepseek', /\bdeepseek\b|deepseek\.com/i],
    ['qwen', /\bqwen\b|dashscope\.aliyuncs\.com|通义/i],
    ['gemini', /\bgemini\b|generativelanguage\.googleapis\.com/i],
    ['openrouter', /\bopenrouter\b|openrouter\.ai/i],
    ['xai', /\bxai\b|\bgrok\b|api\.x\.ai/i],
    ['moonshot', /\bkimi\b|\bmoonshot\b|moonshot\.(ai|cn)/i],
    ['zhipu', /\bz\.?ai\b|\bglm\b|\bzhipu\b|bigmodel\.cn|api\.z\.ai/i],
  ];
  function resolveBrandSlug(name, baseUrl = '', key = '') {
    const k = String(key || '').toLowerCase();
    if (k.startsWith('relay-') || k === 'custom' || k === 'magpie' || k === 'plans') return null;
    const text = `${key || ''} ${name || ''} ${baseUrl || ''}`;
    for (const [slug, pattern] of brandRules) {
      if (pattern.test(text)) return slug;
    }
    return null;
  }
  function avatarCircle(name, baseUrl = '', key = '', small = false) {
    const slug = resolveBrandSlug(name, baseUrl, key);
    if (slug) {
      const wrap = element('span', undefined, `brand-icon-wrap${small ? ' is-sm' : ''}`);
      wrap.setAttribute('aria-hidden', 'true');
      const img = element('img', undefined, 'brand-icon-img');
      img.src = `/brands/${slug}.svg`;
      img.alt = '';
      img.loading = 'lazy';
      img.decoding = 'async';
      wrap.append(img);
      return wrap;
    }
    if (small) return null;
    const ch = (String(name || '?').trim()[0] || '?').toUpperCase();
    const el = element('span', ch, 'provider-avatar');
    el.setAttribute('aria-hidden', 'true');
    return el;
  }
  window.weaverBrands = {resolveBrandSlug, brandAvatar: avatarCircle};
  function currentFormSnapshot() {
    return JSON.stringify({
      name: $('provider-name').value || '',
      protocol: $('provider-protocol').value || '',
      url: $('provider-url').value || '',
      key: $('provider-key').value || '',
      models: $('provider-models').value || '',
      enabled: Boolean($('provider-enabled').checked),
    });
  }
  function isFormDirty() {
    return !form.hidden && formSnapshot !== null && currentFormSnapshot() !== formSnapshot;
  }
  function closeEditor({restoreFocus = false} = {}) {
    resetImport();
    $('codex-import').open = false;
    $('codex-entries').replaceChildren();
    $('codex-entries').onchange = null;
    $('codex-entries').required = false;
    $('codex-entries').parentElement.hidden = true;
    generation++;
    form.reset();
    $('provider-key').value = '';
    resetDiscovery();
    editing = null;
    formSnapshot = null;
    form.hidden = true;
    $('provider-edit-actions').hidden = true;
    $('provider-edit-actions').replaceChildren();
    $('chatgpt-plan').hidden = true;
    $('subscription-plans').hidden = true;
    $('magpie-detail').hidden = true;
    $('provider-save').hidden = true;
    $('provider-delete').hidden = true;
    $('provider-dialog-enabled-wrap').hidden = true;
    $('provider-dialog-site').hidden = true;
    const dlg = $('provider-detail');
    if (dlg.open && typeof dlg.close === 'function') dlg.close();
    else dlg.open = false;
    dlg.hidden = true;
    if (restoreFocus && lastTrigger && typeof lastTrigger.focus === 'function') {
      const target = lastTrigger;
      lastTrigger = null;
      target.focus();
    }
  }
  function requestClose() {
    if (isFormDirty() && !confirm('有未保存的修改，确定放弃修改？')) return false;
    closeEditor({restoreFocus: true});
    status.textContent = '';
    return true;
  }
  function openDetailShell(title, opts = {}) {
    const trigger = opts.trigger ?? (typeof document !== 'undefined' ? document.activeElement : null);
    closeEditor({restoreFocus: false});
    lastTrigger = trigger;
    status.textContent = '';
    $('provider-editor-title').textContent = title;
    const iconHost = $('provider-dialog-icon');
    iconHost.replaceChildren();
    if (opts.iconName || opts.iconKey) {
      iconHost.append(avatarCircle(opts.iconName || title, opts.iconUrl || '', opts.iconKey || ''));
    }
    const siteLink = $('provider-dialog-site');
    if (opts.siteUrl) {
      siteLink.href = opts.siteUrl;
      siteLink.hidden = false;
    } else {
      siteLink.hidden = true;
    }
    $('provider-save').hidden = !opts.showSave;
    $('provider-dialog-enabled-wrap').hidden = !opts.showEnabled;
    const dlg = $('provider-detail');
    dlg.hidden = false;
    if (!dlg.open) {
      if (typeof dlg.showModal === 'function') dlg.showModal();
      else dlg.open = true;
    }
  }
  function openChatGPT() {
    openDetailShell('ChatGPT Plus / Pro', {
      iconName: 'ChatGPT', iconUrl: 'chatgpt.com', iconKey: 'chatgpt', siteUrl: siteUrls.chatgpt,
    });
    $('chatgpt-plan').hidden = false;
    window.chatgptPlan?.load();
    $('provider-back').focus();
  }
  function openSubscriptions() {
    openDetailShell(layoutText('plansTitle'), {iconName: layoutText('plansTitle'), iconKey: 'plans'});
    $('subscription-plans').hidden = false;
    window.subscriptionPlans?.open();
    $('provider-back').focus();
  }
  function openMagpie() {
    openDetailShell(magpieText('title'), {iconName: magpieText('title'), iconKey: 'magpie'});
    renderMagpieDetail();
    $('magpie-detail').hidden = false;
    ($('magpie-port') || $('magpie-retry') || $('provider-back')).focus();
  }
  function resolveSiteUrl(row, presetKey) {
    if (presetKey && siteUrls[presetKey]) return siteUrls[presetKey];
    if (row) {
      for (const [k, url] of Object.entries(siteUrls)) {
        if (row.name.toLowerCase().includes(k.toLowerCase())) return url;
      }
      const slug = resolveBrandSlug(row.name, row.base_url);
      if (slug === 'openai') return siteUrls.OpenAI;
      if (slug === 'anthropic') return siteUrls.Anthropic;
      if (slug === 'deepseek') return siteUrls.DeepSeek;
      if (slug === 'qwen') return siteUrls.Qwen;
      if (slug === 'gemini') return siteUrls.Gemini;
      if (slug === 'openrouter') return siteUrls.OpenRouter;
      if (slug === 'xai') return siteUrls['xAI Grok'];
      if (slug === 'moonshot') return siteUrls['Kimi API'];
      if (slug === 'zhipu') return siteUrls['Z.AI GLM API'];
    }
    return '';
  }
  function openEditor(row, presetKey) {
    openDetailShell(row ? `编辑 ${row.name}` : '添加供应商', {
      iconName: row ? row.name : (presetKey || '添加供应商'),
      iconUrl: row ? row.base_url : (presets[presetKey]?.[1] || ''),
      iconKey: presetKey || '',
      siteUrl: resolveSiteUrl(row, presetKey),
      showSave: true,
      showEnabled: true,
    });
    editing = row || null;
    $('codex-import').hidden = !!row;
    $('provider-key').placeholder = row?.has_key ? '留空以保留已保存的密钥' : '输入供应商密钥';
    $('provider-name').value = row?.name || '';
    $('provider-protocol').value = row?.protocol || 'openai';
    $('provider-url').value = row?.base_url || '';
    $('provider-models').value = row?.models.join('\n') || '';
    const isEnabled = row?.enabled ?? true;
    $('provider-enabled').checked = isEnabled;
    $('provider-dialog-enabled').checked = isEnabled;
    $('provider-delete').hidden = !row;
    $('provider-preset').parentElement.hidden = !!row;
    $('provider-preset-search').parentElement.hidden = !!row;
    const editActions = $('provider-edit-actions');
    editActions.replaceChildren();
    if (row) {
      const testBtn = action(row.models.length ? '测试回复（可能计费）' : '测试连接', () => run(async () => {
        status.textContent = `正在测试 ${row.name}…`;
        const result = await json(`${path(row)}/test`, {});
        status.textContent = `${row.name} · ${result.ok ? '连接成功' : '测试失败'}${result.message ? ` · ${result.message}` : ''}`;
      }));
      testBtn.disabled = !row.has_key;
      const changeKey = action(row.has_key ? '更换密钥' : '设置密钥', () => $('provider-key').focus());
      editActions.append(testBtn, changeKey);
      if (row.source !== 'subscription') {
        editActions.append(action('添加另一把密钥', () => {
          openEditor(null);
          $('provider-editor-title').textContent = `为 ${row.name} 添加独立密钥`;
          let number = 2;
          while (savedRows.some(item => item.name === `${row.name} · 密钥 ${number}`)) number++;
          $('provider-name').value = `${row.name} · 密钥 ${number}`;
          $('provider-protocol').value = row.protocol;
          $('provider-url').value = row.base_url;
          $('provider-models').value = row.models.join('\n');
          updateUrlHint();
          formSnapshot = currentFormSnapshot();
          $('provider-key').focus();
        }));
      }
      editActions.hidden = false;
    } else {
      editActions.hidden = true;
    }
    filterPresets();
    if (!row && presetKey && Object.hasOwn(presets, presetKey)) {
      $('provider-preset').value = presetKey;
      $('provider-preset').onchange({target: $('provider-preset')});
    } else {
      updatePresetHelp();
      updateUrlHint();
    }
    form.hidden = false;
    formSnapshot = currentFormSnapshot();
    (row ? $('provider-name') : presetKey ? $('provider-key') : $('provider-preset')).focus();
  }
  $('provider-enabled').onchange = () => { $('provider-dialog-enabled').checked = $('provider-enabled').checked; };
  $('provider-dialog-enabled').onchange = () => { $('provider-enabled').checked = $('provider-dialog-enabled').checked; };
  $('provider-detail').addEventListener?.('cancel', event => {
    event.preventDefault();
    requestClose();
  });
  function filterPresets() {
    const query = $('provider-preset-search').value.trim().toLowerCase();
    for (const option of $('provider-preset').options) {
      const [protocol, url] = presets[option.value];
      option.hidden = option.value !== 'custom' && ![option.text, protocol, url].some(value => value.toLowerCase().includes(query));
    }
  }
  function updatePresetHelp() {
    const preset = $('provider-preset').value;
    for (const help of form.querySelectorAll('[data-provider-preset]')) {
      help.hidden = !!editing || help.dataset.providerPreset !== preset;
    }
  }
  $('provider-preset-search').oninput = filterPresets;
  $('provider-preset').onchange = event => {
    const preset = event.target.value;
    const [protocol, url, modelIds] = presets[preset];
    $('provider-name').value = preset.startsWith('relay-') ? `${protocols[protocol][0]} 中转` : preset === 'custom' ? '' : preset;
    $('provider-protocol').value = protocol;
    $('provider-url').value = url;
    $('provider-models').value = modelIds;
    updatePresetHelp();
    updateUrlHint();
    $('provider-key').value = '';
    resetDiscovery();
  };
  function updateUrlHint() {
    const suffix = protocols[$('provider-protocol').value][1];
    $('provider-url-hint').textContent = `可粘贴基础地址或以 ${suffix} 结尾的完整请求地址。请保留中转商给出的路径。`;
  }
  $('provider-protocol').onchange = () => {
    updateUrlHint();
    resetDiscovery();
  };
  $('provider-url').oninput = resetDiscovery;
  $('provider-key').oninput = resetDiscovery;
  function baseAddress(value, protocol) {
    if (editing?.base_url === value && editing.protocol === protocol) return value;
    // Match the raw path only, without rewriting a URL's credentials, query or fragment.
    const match = /^(https?:\/\/[^/\\?#@\s]+)(\/[^\\?#@\s]*)?$/i.exec(value);
    if (!match) return value; // The server validates the complete address.
    const pathname = (match[2] || '').replace(/\/+$/, '');
    for (const [name, suffix] of Object.values(protocols)) {
      if (!pathname.endsWith(suffix)) continue;
      if (suffix !== protocols[protocol][1]) throw Error(`此地址使用 ${name}，请核对接口协议。`);
      return match[1] + pathname.slice(0, -suffix.length);
    }
    return value;
  }
  function action(label, handler) {
    const button = element('button', label);
    button.type = 'button';
    button.onclick = handler;
    return button;
  }
  function path(row) { return `${root}/${encodeURIComponent(row.id)}`; }
  function renderMagpieDetail() {
    const host = $('magpie-detail');
    if (!host) return;
    const {port, portSource, defaultPort, gateway} = magpieSettings || {};
    const state = gateway?.catalogStatus;
    const box = element('div', undefined, 'magpie-detail-box');
    box.id = 'magpie-gateway';
    box.open = state !== 'ready';
    const connection = magpieText(state || 'unknown', {count: gateway?.models.length});
    box.append(element('p', gateway ? `${connection} · ${gateway.address}` : connection, 'supplier-detail'));

    const setup = element('form');
    setup.autocomplete = 'off';
    const locked = portSource === 'environment';
    if (magpieSettings) {
      const instructions = locked ? magpieText('environment', {port}) : magpieText('setup', {port: defaultPort});
      const help = element('p', instructions, 'supplier-detail');
      help.id = 'magpie-port-help';
      setup.append(help);
      if (!locked) {
        const input = element('input');
        input.id = 'magpie-port';
        input.type = 'text';
        input.inputMode = 'numeric';
        input.pattern = '[0-9]{1,5}';
        input.maxLength = 5;
        input.size = 6;
        input.value = portSource === 'manual' ? String(port) : '';
        input.placeholder = String(defaultPort);
        const label = element('label', `${magpieText('port')} `);
        label.htmlFor = input.id;
        const hint = element('small', magpieText('reset'));
        hint.id = 'magpie-port-hint';
        input.setAttribute('aria-describedby', `${help.id} ${hint.id}`);
        setup.append(label, input, hint);
      }
    }
    const buttons = element('div', undefined, 'settings-buttons');
    const retry = action(magpieText('retry'), () => checkGateway());
    retry.id = 'magpie-retry';
    buttons.append(retry);
    if (magpieSettings && !locked) {
      const save = element('button', magpieText('save'));
      save.type = 'submit';
      buttons.prepend(save);
      setup.onsubmit = event => {
        event.preventDefault();
        const raw = $('magpie-port').value.trim();
        const value = raw ? Number(raw) : null;
        if (raw && (!/^[0-9]{1,5}$/.test(raw) || value < 1 || value > 65535)) {
          status.textContent = magpieText('invalid');
          return;
        }
        return checkGateway({port: value});
      };
    }
    setup.append(buttons);
    box.append(setup);
    host.replaceChildren(box);
  }
  function gatewayRow() {
    const {gateway} = magpieSettings || {};
    const state = gateway?.catalogStatus;
    const card = element('article', undefined, 'provider-row');
    card.setAttribute('data-provider-type', 'magpie');
    const main = element('div', undefined, 'provider-main');
    const titleRow = element('div', undefined, 'provider-title-row');
    titleRow.append(element('strong', magpieText('title')), element('span', layoutText('gateway'), 'supplier-billing'));
    const connection = magpieText(state || 'unknown', {count: gateway?.models.length});
    const sub = element('small', gateway ? `${connection} · ${gateway.address}` : connection, 'provider-address');
    sub.title = gateway ? `${connection} · ${gateway.address}` : connection;
    main.append(titleRow, sub);
    const right = element('div', undefined, 'provider-right');
    const meta = element('span', undefined, 'provider-key-meta');
    const dot = element('span', undefined, state === 'ready' ? 'provider-dot is-on' : 'provider-dot');
    dot.setAttribute('aria-hidden', 'true');
    meta.append(dot, element('span', state === 'ready' ? `${gateway?.models?.length || 0}` : (gateway?.address || '127.0.0.1')));
    const detailBtn = action('›', openMagpie);
    detailBtn.className = 'provider-chevron';
    detailBtn.setAttribute('aria-label', `管理 ${magpieText('title')}`);
    right.append(meta, detailBtn);
    card.append(avatarCircle(magpieText('title'), '', 'magpie'), main, right);
    return card;
  }
  async function checkGateway(changes) {
    await run(async () => {
      if (changes) await json(magpiePath, changes, 'PUT');
      status.textContent = magpieText('loading');
      await refresh();
      const state = magpieSettings?.gateway.catalogStatus;
      status.textContent = magpieText(state === 'ready' ? 'connected' : state || 'unknown');
    });
    $('magpie-retry')?.focus({preventScroll: true});
  }
  function list() {
    const query = $('provider-search').value.trim().toLowerCase();
    const filter = $('provider-filter').value;
    const matches = parts => parts.some(part => part.toLowerCase().includes(query));
    const results = $('provider-list');
    results.replaceChildren();
    for (const row of savedRows) {
      const protocol = protocols[row.protocol]?.[0] || row.protocol;
      const source = row.source === 'subscription' ? 'subscription' : 'key';
      if (['gateway', 'subscription', 'key'].includes(filter) && source !== filter) continue;
      if ((filter === 'on' && !row.enabled) || (filter === 'off' && row.enabled)) continue;
      if (!matches([row.name, row.base_url, protocol, ...row.models])) continue;
      const card = element('article', undefined, 'provider-row');
      const main = element('div', undefined, 'provider-main');
      const titleRow = element('div', undefined, 'provider-title-row');
      titleRow.append(element('strong', row.name), element('span', layoutText(source === 'subscription' ? 'plan' : 'payg'), 'supplier-billing'));
      let host = row.base_url;
      try { host = new URL(row.base_url).host; } catch { /* keep raw */ }
      const address = element('small', `${host} · ${layoutText('modelsCount', {count: row.models.length})}`, 'provider-address');
      address.title = row.base_url;
      main.append(titleRow, address);

      const right = element('div', undefined, 'provider-right');
      const keyMeta = element('span', undefined, 'provider-key-meta');
      const dot = element('span', undefined, row.enabled && row.has_key ? 'provider-dot is-on' : 'provider-dot');
      dot.setAttribute('aria-hidden', 'true');
      keyMeta.append(dot, element('span', row.key_hint || layoutText(row.has_key ? 'keySet' : 'keyUnset')));
      const toggle = action(row.enabled ? '已启用' : '已停用', () => run(async () => {
        await json(path(row), {enabled: !row.enabled}, 'PUT');
        await refresh();
        status.textContent = `${row.name} 已${row.enabled ? '停用' : '启用'}。`;
      }));
      toggle.setAttribute('role', 'switch');
      toggle.setAttribute('aria-checked', String(row.enabled));
      toggle.setAttribute('aria-label', `启用 ${row.name}`);
      const detailBtn = action('›', () => openEditor(row));
      detailBtn.className = 'provider-chevron';
      detailBtn.setAttribute('aria-label', `编辑 ${row.name}`);
      right.append(keyMeta, toggle, detailBtn);
      card.append(avatarCircle(row.name, row.base_url), main, right);
      results.append(card);
    }
    const accountModels = models.filter(id => id.startsWith('direct/chatgpt/')).map(id => id.split('/').slice(3).join('/'));
    if (accountModels.length && ['', 'subscription', 'on'].includes(filter) && matches(['ChatGPT Plus / Pro', ...accountModels])) {
      const card = element('article', undefined, 'provider-row');
      const main = element('div', undefined, 'provider-main');
      const titleRow = element('div', undefined, 'provider-title-row');
      titleRow.append(element('strong', 'ChatGPT'), element('span', layoutText('plan'), 'supplier-billing'));
      main.append(titleRow, element('small', `chatgpt.com · ${layoutText('modelsCount', {count: accountModels.length})}`, 'provider-address'));
      const right = element('div', undefined, 'provider-right');
      const acctLabel = window.chatgptPlan?.currentDisplayLabel?.() || maskAccount(window.chatgptPlan?.currentLabel?.() || '');
      if (acctLabel) {
        const meta = element('span', undefined, 'provider-key-meta');
        const dot = element('span', undefined, 'provider-dot is-on');
        dot.setAttribute('aria-hidden', 'true');
        meta.append(dot, element('span', acctLabel));
        right.append(meta);
      }
      const manage = action('›', openChatGPT);
      manage.className = 'provider-chevron';
      manage.setAttribute('aria-label', '管理 ChatGPT 账号');
      right.append(manage);
      card.append(avatarCircle('ChatGPT', 'chatgpt.com', 'chatgpt'), main, right);
      results.append(card);
    }
    const gateway = magpieSettings?.gateway;
    if ((!filter || filter === 'gateway') && matches([magpieText('title'), gateway?.address || '', ...(gateway?.models || [])])) {
      results.append(gatewayRow());
    }
    renderMagpieDetail();
    if (!results.childElementCount) results.append(element('p', '没有符合条件的供应商。', 'hint'));
    renderCatalog();
  }
  function findConfiguredRow(presetKey, subHost) {
    const preset = presets[presetKey];
    let presetHost = (subHost || '').toLowerCase();
    if (preset && preset[1]) {
      try { presetHost = new URL(preset[1]).host.toLowerCase(); } catch { /* keep */ }
    }
    return savedRows.find(row => {
      if (row.name.toLowerCase() === presetKey.toLowerCase()) return true;
      if (presetHost) {
        try {
          if (new URL(row.base_url).host.toLowerCase() === presetHost) return true;
        } catch { /* ignore */ }
      }
      return false;
    }) || null;
  }
  function renderCatalogCard(item) {
    const btn = element('button', undefined, `provider-catalog-card${item.added ? ' is-added' : ''}`);
    btn.type = 'button';
    btn.setAttribute('data-catalog-key', item.key);
    btn.title = `${item.name} — ${item.sub}`;
    btn.onclick = item.onClick;
    const info = element('span', undefined, 'provider-catalog-info');
    const titleEl = element('strong', item.name);
    titleEl.title = item.name;
    const subEl = element('small', item.sub);
    subEl.title = item.sub;
    info.append(titleEl, subEl);
    btn.append(avatarCircle(item.name, item.sub, item.key), info);
    if (item.added) {
      btn.append(element('span', layoutText('addedBadge'), 'provider-added-badge'));
    }
    return btn;
  }
  function renderCatalog() {
    const host = $('provider-catalog');
    if (!host) return;
    const query = ($('provider-quick-input')?.value || '').trim().toLowerCase();
    const hasChatGPT = models.some(id => id.startsWith('direct/chatgpt/')) || Boolean(window.chatgptPlan?.currentLabel?.());
    const hasMagpie = Boolean(magpieSettings?.gateway?.connected);
    const hasSubPlan = savedRows.some(row => row.source === 'subscription');
    const apiItem = item => {
      const configured = findConfiguredRow(item.key, item.sub);
      return {
        ...item,
        added: Boolean(configured),
        onClick: () => openEditor(configured, configured ? undefined : item.key),
      };
    };
    const groups = [
      {title: layoutText('groupSub'), items: [
        {key: 'chatgpt', name: 'ChatGPT Plus / Pro', sub: layoutText('chatgptSub'), added: hasChatGPT, onClick: openChatGPT},
        {key: 'magpie', name: magpieText('title'), sub: layoutText('magpieSub'), added: hasMagpie, onClick: openMagpie},
        {key: 'plans', name: layoutText('plansTitle'), sub: layoutText('plansSub'), added: hasSubPlan, onClick: openSubscriptions},
      ]},
      {title: layoutText('groupApi'), subgroups: [
        {title: layoutText('groupApiIntl'), items: [
          {key: 'OpenAI', name: 'OpenAI', sub: 'api.openai.com'},
          {key: 'Anthropic', name: 'Claude (Anthropic)', sub: 'api.anthropic.com'},
          {key: 'Gemini', name: 'Gemini', sub: 'generativelanguage.googleapis.com'},
          {key: 'xAI Grok', name: 'xAI Grok', sub: 'api.x.ai'},
          {key: 'OpenRouter', name: 'OpenRouter', sub: 'openrouter.ai'},
          {key: 'Nous Portal API', name: 'Nous Portal API', sub: 'inference-api.nousresearch.com'},
        ].map(apiItem)},
        {title: layoutText('groupApiCn'), items: [
          {key: 'DeepSeek', name: 'DeepSeek', sub: 'api.deepseek.com'},
          {key: 'Qwen', name: 'Qwen', sub: 'dashscope.aliyuncs.com'},
          {key: 'Kimi API', name: 'Kimi API', sub: 'api.moonshot.ai'},
          {key: 'Z.AI GLM API', name: 'Z.AI GLM API', sub: 'api.z.ai'},
        ].map(apiItem)},
      ]},
      {title: layoutText('groupRelay'), items: [
        {key: 'relay-openai', name: layoutText('relayOpenAI'), sub: 'Chat Completions'},
        {key: 'relay-responses', name: layoutText('relayResponses'), sub: 'OpenAI Responses'},
        {key: 'relay-anthropic', name: layoutText('relayAnthropic'), sub: 'Anthropic Messages'},
      ].map(item => ({...item, added: false, onClick: () => openEditor(null, item.key)}))},
    ];
    host.replaceChildren();
    const matchItem = item => !query || `${item.name} ${item.sub} ${item.key}`.toLowerCase().includes(query);
    for (const group of groups) {
      if (group.subgroups) {
        const subBlocks = group.subgroups
          .map(sg => ({title: sg.title, visible: sg.items.filter(matchItem)}))
          .filter(sg => sg.visible.length);
        if (!subBlocks.length) continue;
        const sec = element('div', undefined, 'provider-group');
        sec.append(element('h5', group.title));
        for (const sg of subBlocks) {
          sec.append(element('h6', sg.title, 'provider-subgroup-title'));
          const grid = element('div', undefined, 'provider-catalog-grid');
          for (const item of sg.visible) grid.append(renderCatalogCard(item));
          sec.append(grid);
        }
        host.append(sec);
      } else {
        const visible = group.items.filter(matchItem);
        if (!visible.length) continue;
        const sec = element('div', undefined, 'provider-group');
        sec.append(element('h5', group.title));
        const grid = element('div', undefined, 'provider-catalog-grid');
        for (const item of visible) grid.append(renderCatalogCard(item));
        sec.append(grid);
        host.append(sec);
      }
    }
  }
  $('provider-search').oninput = list;
  $('provider-filter').onchange = list;
  $('provider-mask-accounts').onchange = list;
  $('provider-quick-input').oninput = renderCatalog;
  $('provider-quick-input').onkeydown = event => {
    if (event.key !== 'Enter') return;
    const raw = $('provider-quick-input').value.trim();
    const urlMatch = raw.match(/https?:\/\/\S+/i);
    if (!urlMatch) return;
    event.preventDefault();
    const url = urlMatch[0];
    const rest = raw.replace(url, '').trim();
    $('provider-quick-input').value = '';
    openEditor(null, 'custom');
    $('provider-url').value = url;
    if (rest && !/\s/.test(rest)) $('provider-key').value = rest;
    updateUrlHint();
  };
  $('provider-import-toggle').onclick = () => {
    const panel = $('provider-import');
    panel.hidden = !panel.hidden;
    $('provider-import-toggle').setAttribute('aria-expanded', String(!panel.hidden));
  };
  $('provider-back').onclick = () => { requestClose(); };
  window.addEventListener('weaver:languagechange', () => {
    discoverButton.textContent = discoveryText('action');
    if (!magpieSettings) return;
    const draft = $('magpie-port')?.value;
    list();
    if (draft !== undefined && $('magpie-port')) $('magpie-port').value = draft;
  });
  $('provider-delete').onclick = () => {
    const row = editing;
    if (row && confirm(`删除供应商「${row.name}」及其密钥？使用此供应商的席位将无法调用模型。`)) run(async () => {
      await request(path(row), {}, 'DELETE');
      closeEditor();
      await refresh();
      status.textContent = `已删除 ${row.name}。`;
    });
  };
  async function refresh() {
    const version = ++refreshId;
    const [catalog, providers] = await Promise.allSettled([json(magpiePath), json(root)]);
    if (version !== refreshId) return;
    if (catalog.status === 'fulfilled') {
      magpieSettings = catalog.value;
      if (typeof applyCatalog === 'function') applyCatalog(catalog.value.models, {resetStable: true});
      else models = catalog.value.models;
    } else {
      magpieSettings = undefined;
    }
    if (providers.status === 'fulfilled') {
      const {providers: rows, key_storage} = providers.value;
      providerNames = new Map(rows.map(row => [row.id, row.name]));
      savedRows = rows;
      $('key-storage').textContent = key_storage === 'windows-dpapi' ? '密钥由 Windows 当前账户加密保存。' : '密钥仅在本次运行期间保留，重启后需重新输入。';
    }
    list();
    $('seat-list').querySelectorAll('select').forEach((field, i) => fillRouteOptions(field, profile(i).model));
    render();
    if (typeof restartRecovery === 'function' && ready) restartRecovery();
    if (providers.status === 'rejected') throw providers.reason;

  }
  async function run(work) {
    if (busy) return;
    busy = true;
    const panel = $('settings-providers');
    panel.setAttribute('aria-busy', 'true');
    $('provider-import').inert = true;
    form.inert = true;
    $('provider-list').inert = true;
    $('provider-add').disabled = true;
    try { await work(); }
    catch (error) { status.textContent = error.message; }
    finally {
      busy = false;
      $('provider-import').inert = false;
      form.inert = false;
      $('provider-list').inert = false;
      $('provider-add').disabled = false;
      panel.removeAttribute('aria-busy');
    }
  }
  function manualModels() {
    return [...new Set($('provider-models').value.split(/[\n,，]+/).map(id => id.trim()).filter(Boolean))];
  }
  discoverButton.onclick = async () => {
    if (busy || discoverButton.disabled) return;
    resetDiscovery();
    const version = discoveryVersion;
    const protocol = $('provider-protocol').value;
    const address = $('provider-url').value.trim();
    const api_key = $('provider-key').value;
    const current = () => version === discoveryVersion && !form.hidden && prefsDialog.open &&
      protocol === $('provider-protocol').value && api_key === $('provider-key').value &&
      address === $('provider-url').value.trim();
    try {
      const base_url = baseAddress(address, protocol);
      if (!base_url) throw Error(discoveryText('missingAddress'));

      const useSavedKey = !api_key && editing?.has_key && editing.protocol === protocol &&
        editing.base_url === base_url.replace(/\/+$/, '');
      if (!api_key && !useSavedKey) throw Error(discoveryText('missingKey'));

      discoverButton.disabled = true;
      status.textContent = discoveryText('loading');
      const {models: ids} = useSavedKey
        ? await json(`${path(editing)}/discover`, {})
        : await json(`${root}/discover`, {protocol, base_url, api_key});
      if (!current()) return;
      const selectedIds = new Set(manualModels());
      for (const id of new Set(ids)) {
        const {input, label} = checkbox(id);
        input.checked = selectedIds.has(id);
        input.value = id;
        input.onchange = () => {
          const selected = new Set(manualModels());
          if (input.checked) selected.add(id); else selected.delete(id);
          $('provider-models').value = [...selected].join('\n');
        };
        discovered.append(label);
      }
      status.textContent = discoveryText(ids.length ? 'loaded' : 'empty');
    } catch (error) {
      if (current()) status.textContent = error.message;
    } finally {
      if (version === discoveryVersion) {
        if (current()) discoverButton.disabled = false;
        else resetDiscovery();
      }
    }
  };
  $('provider-models').oninput = () => {
    const selected = new Set(manualModels());
    for (const box of $('discovered-models').querySelectorAll('input')) box.checked = selected.has(box.value);
  };
  form.onsubmit = event => {
    event.preventDefault();
    run(async () => {
      if (discoverButton.disabled) resetDiscovery();
      const row = editing;
      const protocol = $('provider-protocol').value;
      const payload = {name: $('provider-name').value.trim(), protocol, base_url: baseAddress($('provider-url').value.trim(), protocol), models: manualModels(), enabled: $('provider-enabled').checked};
      if (!row || $('provider-key').value) payload.api_key = $('provider-key').value;
      await json(row ? path(row) : root, payload, row ? 'PUT' : 'POST');
      closeEditor();
      await refresh();
      status.textContent = `已保存 ${payload.name}。${payload.models.length ? '可在「成员与路由」中选择模型。' : '可编辑此供应商，读取或手动添加模型。'}`;
      $('provider-add').focus();
    });
  };
  let importVersion = 0;
  let candidates = [];
  function resetImport() {
    importVersion++;
    candidates = [];
    $('provider-file').value = '';
    $('provider-preview').hidden = true;
    $('provider-candidates').replaceChildren();
    $('provider-commit').disabled = true;
  }
  function checkbox(text) {
    const label = element('label');
    const input = element('input');
    input.type = 'checkbox';
    label.append(input, document.createTextNode(text));
    return {input, label};
  }
  function previewCandidate(row) {
    const card = element('div', undefined, 'import-candidate');
    const pick = checkbox(row.name);
    const include = checkbox('同时保存此接口的文件密钥 ••••');
    const terms = row.source === 'subscription' ? '订阅套餐' : 'API 计费';
    card.append(pick.label, element('small', `${row.base_url} · ${protocols[row.protocol][0]} · ${terms}`),
      element('small', `${row.enabled === false ? '停用' : '启用'} · ${row.models.length ? row.models.join('、') : '尚未配置模型'}`));
    if (savedRows.some(saved => saved.name === row.name && saved.base_url === row.base_url)) {
      card.append(element('small', '此名称与地址已存在；导入将新增一条配置。'));
    }
    if (row.secret) card.append(include.label);
    else card.append(element('small', '密钥需另行填写'));
    include.input.disabled = true;
    pick.input.onchange = () => {
      include.input.disabled = !pick.input.checked;
      if (!pick.input.checked) include.input.checked = false;
      $('provider-commit').disabled = !candidates.some(item => item.pick.checked);
    };
    candidates.push({row, pick: pick.input, include: include.input, card});
    $('provider-candidates').append(card);
  }
  $('provider-file').onchange = async event => {
    const file = event.target.files[0];
    resetImport();
    status.textContent = '';
    if (!file) return;
    const version = importVersion;
    try {
      const toml = /\.toml$/i.test(file.name);
      if (!toml && !/\.json$/i.test(file.name)) throw Error('请选择 TOML 或 JSON 文件。');
      if (file.size > (toml ? 65536 : 262144)) throw Error(toml ? 'TOML 文件最大为 64 KiB。' : 'JSON 文件最大为 256 KiB。');
      const {previewCodex, previewProvidersJSON} = await import('./codex-preview.mjs');
      const text = await file.text();
      if (version !== importVersion) return;
      const {providers, issues} = toml ? previewCodex(text, true) : previewProvidersJSON(text);
      providers.forEach(previewCandidate);
      for (const issue of issues) $('provider-candidates').append(element('small', `无法导入 · ${issue}`));
      $('provider-preview').hidden = false;
      status.textContent = `可导入 ${providers.length} 个接口。${issues.length ? `已跳过 ${issues.length} 项。` : ''}${providers.length ? '请选择要添加的供应商。' : '请选择其他配置文件。'}`;
    } catch (error) { if (version === importVersion) status.textContent = error.message; }
  };
  $('provider-dismiss').onclick = () => { resetImport(); status.textContent = ''; };
  $('provider-commit').onclick = () => run(async () => {
    const version = importVersion;
    let saved = 0;
    let failure = '';
    for (const item of candidates.filter(candidate => candidate.pick.checked)) {
      if (version !== importVersion) break;
      const {name, base_url, models, protocol, enabled = true, source = 'key'} = item.row;
      try {
        const payload = {name, base_url: baseAddress(base_url, protocol), models, protocol, enabled, source};
        if (item.include.checked) payload.api_key = item.row.secret;
        await json(root, payload, 'POST');
        saved++;
        item.row.secret = '';
        item.card.remove();
        candidates = candidates.filter(candidate => candidate !== item);
      } catch (error) { failure = `${name}：${error.message}`; break; }
    }
    if (version === importVersion) {
      if (!failure) resetImport();
      status.textContent = `已导入 ${saved} 个供应商。${failure}`;
    }
    if (saved) {
      try { await refresh(); }
      catch { status.textContent += ' 请重新打开设置刷新列表。'; }
    }
  });
  $('provider-add').onclick = () => openEditor(null);
  $('codex-file').onchange = async event => {
    const file = event.target.files[0];
    const version = ++generation;
    resetDiscovery();
    const select = $('codex-entries');
    select.replaceChildren(); select.parentElement.hidden = true;
    select.onchange = null;
    select.required = false;
    if (!file) return;
    try {
      if (file.size > 65536) throw Error('请选择 64 KiB 以内的 config.toml。');
      const {previewCodex} = await import('./codex-preview.mjs');
      const {providers, selectedIndex} = previewCodex(await file.text());
      if (version !== generation) return;
      const prompt = new Option('请选择接口', '');
      prompt.disabled = true;
      select.add(prompt);
      providers.forEach((row, index) => select.add(new Option(`${row.name} · ${row.base_url}`, String(index))));
      select.selectedIndex = selectedIndex + 1;
      select.required = true;
      select.parentElement.hidden = false;
      select.onchange = () => {
        if (!select.value) return;
        const row = providers[Number(select.value)];
        $('provider-preset').value = 'custom';
        updatePresetHelp();
        $('provider-name').value = row.name; $('provider-url').value = row.base_url;
        $('provider-protocol').value = row.protocol;
        $('provider-protocol').dispatchEvent(new Event('change'));
        $('provider-models').value = row.models.join('\n'); $('provider-key').value = '';
        status.textContent = '已预填接口。核对后输入该地址的 API 密钥并保存。';
      };
      if (selectedIndex >= 0) select.onchange();
      else status.textContent = '请选择要填写的接口。';
    } catch (error) { if (version === generation) status.textContent = error.message; }
  };
  $('provider-cancel').onclick = () => { requestClose(); };
  prefsDialog.addEventListener('close', () => { closeEditor(); status.textContent = ''; category = ''; });
  function show(next) {
    if (next !== 'providers') closeEditor();
    const previous = category;
    category = next;
    for (const page of prefsDialog.querySelectorAll('[data-page]')) page.hidden = page.id !== `settings-${next}`;
    for (const tab of prefsDialog.querySelectorAll('[data-category]')) {
      if (tab.dataset.category === next) tab.setAttribute('aria-current', 'page');
      else tab.removeAttribute('aria-current');
    }
    prefsDialog.querySelector('.settings-content').scrollTop = 0;
    if (next === 'diagnostics') gatewayDiagnostics.load();
    if ((next === 'providers' || next === 'routes') && previous !== next) refresh().catch(error => { status.textContent = error.message; });
  }
  for (const tab of prefsDialog.querySelectorAll('[data-category]')) tab.onclick = () => show(tab.dataset.category);
  return {show, refresh, openChatGPT, openSubscriptions, openMagpie, openEditor, closeEditor, getSavedRows: () => savedRows};
})();
function showCategory(category) { providerSettings.show(category); }
