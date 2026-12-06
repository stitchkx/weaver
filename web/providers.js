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
  let savedRows = [];
  let magpieSettings;
  let editing = null;
  let generation = 0;
  let discoveryVersion = 0;
  let refreshId = 0;
  let busy = false;
  let category = '';

  function resetDiscovery() {
    discoveryVersion++;
    discoverButton.disabled = false;
    discovered.replaceChildren();
    if (!form.hidden) status.textContent = '';
  }
  function closeEditor() {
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
    form.hidden = true;
    $('provider-browser').hidden = false;
    $('provider-add').hidden = false;
  }
  function openEditor(row) {
    closeEditor();
    editing = row || null;
    $('codex-import').hidden = !!row;
    status.textContent = '';
    $('provider-editor-title').textContent = row ? `编辑 ${row.name}` : '添加供应商';
    $('provider-key').placeholder = row?.has_key ? '留空以保留已保存的密钥' : '输入供应商密钥';
    $('provider-name').value = row?.name || '';
    $('provider-protocol').value = row?.protocol || 'openai';
    $('provider-url').value = row?.base_url || '';
    $('provider-models').value = row?.models.join('\n') || '';
    $('provider-enabled').checked = row?.enabled ?? true;
    $('provider-delete').hidden = !row;
    $('provider-preset').parentElement.hidden = !!row;
    $('provider-preset-search').parentElement.hidden = !!row;
    filterPresets();
    updatePresetHelp();
    updateUrlHint();
    $('provider-browser').hidden = true;
    $('provider-add').hidden = true;
    form.hidden = false;
    (row ? $('provider-name') : $('provider-preset')).focus();
  }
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
  function gatewayCard(previousOpen) {
    const {port, portSource, defaultPort, gateway} = magpieSettings || {};
    const state = gateway?.catalogStatus;
    const summary = element('summary', undefined, 'supplier-summary');
    const title = element('span', undefined, 'supplier-title');
    title.append(element('strong', magpieText('title')));
    const connection = magpieText(state || 'unknown', {count: gateway?.models.length});
    summary.append(title, element('small', gateway ? `${connection} · ${gateway.address}` : connection));
    const details = element('details', undefined, 'provider-details');
    details.id = 'magpie-gateway';
    details.open = previousOpen ?? (state !== 'ready');
    details.append(summary);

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
    details.append(setup);
    const card = element('article', undefined, 'provider-row');
    card.append(details);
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
    const magpieOpen = $('magpie-gateway')?.open;
    results.replaceChildren();
    for (const row of savedRows) {
      const protocol = protocols[row.protocol]?.[0] || row.protocol;
      const source = row.source === 'subscription' ? 'subscription' : 'key';
      if (['gateway', 'subscription', 'key'].includes(filter) && source !== filter) continue;
      if ((filter === 'on' && !row.enabled) || (filter === 'off' && row.enabled)) continue;
      if (!matches([row.name, row.base_url, protocol, ...row.models])) continue;
      const card = element('article', undefined, 'provider-row');
      const heading = element('details', undefined, 'provider-details');
      const summary = element('summary', undefined, 'supplier-summary');
      const title = element('span', undefined, 'supplier-title');
      const address = element('small', `${new URL(row.base_url).host} · ${row.models.length} 个模型 · ${row.has_key ? '密钥 ••••' : '未设置密钥'}`, 'provider-address');
      address.title = row.base_url;
      title.append(element('strong', row.name), element('span', source === 'subscription' ? '订阅套餐' : 'API 计费', 'supplier-billing'));
      summary.append(title, address);
      const changeKey = action(row.has_key ? '更换密钥' : '设置密钥', () => { openEditor(row); $('provider-key').focus(); });
      heading.append(summary, element('p', `${protocol} · ${row.base_url}`, 'supplier-detail'),
        element('p', row.models.length ? row.models.join('、') : '尚未配置模型', 'supplier-detail'), changeKey);
      if (source === 'key') heading.append(action('添加另一把密钥', () => {
        openEditor();
        $('provider-editor-title').textContent = `为 ${row.name} 添加独立密钥`;
        let number = 2;
        while (savedRows.some(item => item.name === `${row.name} · 密钥 ${number}`)) number++;
        $('provider-name').value = `${row.name} · 密钥 ${number}`;
        $('provider-protocol').value = row.protocol;
        $('provider-url').value = row.base_url;
        $('provider-models').value = row.models.join('\n');
        updateUrlHint();
        $('provider-key').focus();
      }));
      const buttons = element('div', undefined, 'settings-buttons');
      const toggle = action(row.enabled ? '已启用' : '已停用', () => run(async () => {
        await json(path(row), {enabled: !row.enabled}, 'PUT');
        await refresh();
        status.textContent = `${row.name} 已${row.enabled ? '停用' : '启用'}。`;
      }));
      toggle.setAttribute('role', 'switch');
      toggle.setAttribute('aria-checked', String(row.enabled));
      toggle.setAttribute('aria-label', `启用 ${row.name}`);
      buttons.append(action('编辑', () => openEditor(row)), action(row.models.length ? '测试回复（可能计费）' : '测试连接', () => run(async () => {
        status.textContent = `正在测试 ${row.name}…`;
        const result = await json(`${path(row)}/test`, {});
        status.textContent = `${row.name} · ${result.ok ? '连接成功' : '测试失败'}${result.message ? ` · ${result.message}` : ''}`;
      })));
      buttons.lastChild.disabled = !row.has_key;
      card.append(heading, toggle, buttons);
      results.append(card);
    }
    const accountModels = models.filter(id => id.startsWith('direct/chatgpt/')).map(id => id.split('/').slice(3).join('/'));
    if (accountModels.length && ['', 'subscription', 'on'].includes(filter) && matches(['ChatGPT Plus / Pro', ...accountModels])) {
      const card = element('article', undefined, 'provider-row');
      const details = element('div', undefined, 'provider-details');
      details.append(element('strong', 'ChatGPT'), element('small', `账号订阅 · ${accountModels.length} 个模型`));
      card.append(details, action('管理账号', () => { $('chatgpt-plan').open = true; $('chatgpt-plan').scrollIntoView({block:'nearest'}); }));
      results.append(card);
    }
    const gateway = magpieSettings?.gateway;
    if ((!filter || filter === 'gateway') && matches([magpieText('title'), gateway?.address || '', ...(gateway?.models || [])])) {
      results.append(gatewayCard(magpieOpen));
    }
    if (!results.childElementCount) results.append(element('p', '没有符合条件的供应商。', 'hint'));
  }
  $('provider-search').oninput = list;
  $('provider-filter').onchange = list;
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
  $('provider-cancel').onclick = () => { closeEditor(); status.textContent = ''; $('provider-add').focus(); };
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
  return {show, refresh};
})();
function showCategory(category) { providerSettings.show(category); }
