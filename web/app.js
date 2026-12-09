'use strict';

const $ = id => document.getElementById(id);
const input = $('message');
const timeline = $('timeline');
const prefsDialog = $('preferences');
const uiLanguage = $('ui-language');
const ui = window.weaverI18n;
const text = ui.t;
const systemDark = matchMedia('(prefers-color-scheme: dark)');
const mobile = matchMedia('(max-width: 720px)');
const defaults = [
  ['🦊', '小狐'], ['🦉', '阿鸮'], ['🐋', '蓝鲸'], ['🐈', '墨猫'],
  ['🦌', '白鹿'], ['🐢', '玄龟'], ['🦢', '雪鹤'], ['🐇', '玉兔'],
];
function seatCount() {
  const n = Number(preferences?.chatSeatCount);
  return Number.isInteger(n) && n >= 1 && n <= 8 ? n : 3;
}
function activeDefaults() {
  return defaults.slice(0, seatCount());
}
let preferences = {};
let prefsReady = false;
let models = [];
let rooms = [];
let selected = '';
let room = null;
let ready = false;
let sending = false;
let pendingPost = null;
let pendingRenewal = null;
let revision = 0;
let rendered = [];
let historyKey = '';
let connectionState = 'connecting';

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function notice(message = '') {
  $('notice').textContent = message;
  $('notice').hidden = !message;
}
async function request(path, body, method = 'POST') {
  const response = await fetch(path, body === undefined ? {} : {
    method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const failure = new Error(error.error?.message || error.error || text('app.requestFailed', {status:response.status}));
    failure.status = response.status;
    throw failure;
  }
  return response;
}
async function json(path, body, method) {
  return (await request(path, body, method)).json();
}
const roomPath = () => `/api/rooms/${encodeURIComponent(selected)}`;
const chatDrafts = new Map();
const draftWrites = new Map();
const draftReceipts = new Map();
const restoredDrafts = new Set();
let chatDraftTimer;
let draftDirty = false;
const chatDraftKey = () => selected ? `chat:${selected}` : preferences.temporaryChats === true ? 'temporary:new' : 'chat:new';

function saveChatDraft(key, draft, clientId = null) {
  chatDrafts.set(key, draft);
  if (!draft || clientId) restoredDrafts.delete(key);
  if (clientId) draftReceipts.set(key, clientId);
  else draftReceipts.delete(key);
  if (key === 'temporary:new') return Promise.resolve(true);
  const write = () => fetch('/api/drafts', {
    method:'PUT', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({key,text:draft,files:[],...(clientId ? {client_id:clientId} : {})}), keepalive:true,
  }).then(response => { if (!response.ok) throw new Error(); });
  const result = (draftWrites.get(key) || Promise.resolve()).catch(() => {}).then(write);
  draftWrites.set(key, result);
  return result.then(() => true, () => {
    if (chatDraftKey() === key && !sending) notice(ui.language === 'en' ? 'Could not save the draft locally.' : '草稿暂时无法保存到本机。');
    return false;
  }).finally(() => { if (draftWrites.get(key) === result) draftWrites.delete(key); });
}

async function waitForDraftWrite(write, deadline) {
  let timer;
  try {
    return await Promise.race([write, new Promise(resolve => {
      timer = setTimeout(() => resolve(false), Math.max(0, deadline - performance.now()));
    })]);
  } finally { clearTimeout(timer); }
}

function flushChatDraft() {
  clearTimeout(chatDraftTimer);
  if (!draftDirty) return Promise.resolve();
  draftDirty = false;
  return saveChatDraft(chatDraftKey(), input.value);
}

async function restoreChatDraft() {
  const key = chatDraftKey();
  if (chatDrafts.has(key) || key === 'temporary:new') {
    input.value = chatDrafts.get(key) || '';
    return;
  }
  try {
    const {text: saved, client_id: clientId} = await json(`/api/drafts?key=${encodeURIComponent(key)}`);
    if (!chatDrafts.has(key)) {
      chatDrafts.set(key, saved);
      if (saved) restoredDrafts.add(key);
      if (clientId) draftReceipts.set(key, clientId);
    }
    if (chatDraftKey() === key && !draftDirty && !input.value) {
      input.value = chatDrafts.get(key);
      render();
    }
  } catch { /* Keep the local composer usable when storage is unavailable. */ }
}

window.addEventListener('pagehide', () => { void flushChatDraft(); });
// 席位默认不选任何模型：每个模型都花用户自己的套餐或余额，只有用户亲手选的才能参与。
// （以前会自动把未选择的席位填成目录里的前几个模型，用户只选一个模型时消息也会发给其他付费模型。）
function defaultModel() {
  return '';
}
function profile(index) {
  const saved = preferences.seats?.[`s${index + 1}`] || {};
  const [emoji, name] = defaults[index];
  return {emoji: saved.emoji || emoji, image: saved.image, name: saved.name || name, model: saved.model ?? defaultModel(index)};
}
function selectedModels() {
  return defaults.map((_, index) => profile(index).model).filter(Boolean);
}
function routesReady() {
  const routes = selectedModels();
  return prefsReady && routes.length > 0 && routes.every(route => models.includes(route));
}
let providerNames = new Map();
function routeLabel(route) {
  if (!route) return text('app.route.unselected');
  if (route.startsWith('direct/chatgpt/')) {
    const parts = route.split('/');
    const profileId = parts[2] || '';
    const model = parts.slice(3).join('/');
    const alias = window.chatgptPlan?.getAlias?.(profileId);
    return alias ? `ChatGPT（${alias}） / ${model}` : text('app.route.chatgpt', {model});
  }
  if (!route.startsWith('direct/')) return `Magpie / ${route}`;
  const [, id, ...model] = route.split('/');
  return `${providerNames.get(id) || id} / ${model.join('/')}`;
}
const UI_SCALES = [80, 90, 100, 110, 125, 150];
function appearance() {
  const modified = preferences.sendShortcut === 'modifier';
  $('send-shortcut').value = modified ? 'modifier' : 'enter';
  $('shortcut-hint').textContent = text(modified ? 'app.shortcut.modifier' : 'app.shortcut.enter');
  $('send').setAttribute('aria-keyshortcuts', modified ? 'Control+Enter Meta+Enter' : 'Enter');
  window.dispatchEvent(new Event('weaver:send-shortcut-change'));
  const font = ['small','large'].includes(preferences.chatFont) ? preferences.chatFont : 'standard';
  $('chat-font').value = document.documentElement.dataset.chatFont = font;
  const motion = preferences.chatMotion === 'reduce' ? 'reduce' : 'system';
  $('chat-motion').value = document.documentElement.dataset.chatMotion = motion;
  const discussionRounds = Math.min(5, Math.max(1, Number(preferences.chatDiscussionRounds) || 3));
  if ($('chat-discussion-rounds')) $('chat-discussion-rounds').value = String(discussionRounds);
  if ($('chat-highlights')) $('chat-highlights').checked = preferences.chatHighlights !== false;
  if ($('chat-lead-writer')) $('chat-lead-writer').checked = preferences.chatLeadWriter !== false;
  if (typeof syncWorkSettingsUI === 'function') syncWorkSettingsUI();
  const theme = ['dark','light'].includes(preferences.theme) ? preferences.theme : 'system';
  const opacity = Math.min(100, Math.max(40, Number(preferences.opacity) || 94));
  const scale = UI_SCALES.includes(Number(preferences.uiScale)) ? Number(preferences.uiScale) : 100;
  if (window.weaverThemes) {
    window.weaverThemes.applyAppearance(document.documentElement, preferences, systemDark.matches);
    window.weaverThemes.renderPanel($('theme-panel'), () => preferences, patch => {
      Object.assign(preferences, patch);
      appearance();
      changed();
      void savePreferences();
    }, () => {
      Object.assign(preferences, window.weaverThemes.DEFAULTS, {opacity: 94, uiScale: 100});
      appearance();
      changed();
      void savePreferences();
    });
  } else {
    document.documentElement.dataset.dark = String(theme === 'dark' || (theme === 'system' && systemDark.matches));
  }
  document.documentElement.style.setProperty('--glass', `${opacity}%`);
  document.documentElement.style.setProperty('--ui-scale', String(scale / 100));
  document.documentElement.dataset.uiScale = String(scale);
  if ($('theme')) $('theme').value = theme;
  $('opacity').value = opacity;
  $('opacity-value').textContent = `${opacity}%`;
  if ($('ui-scale')) $('ui-scale').value = String(scale);
  const avatarStyle = preferences.avatarStyle === 'minimal' ? 'minimal' : 'ai-girls';
  if ($('avatar-style')) $('avatar-style').value = avatarStyle;
  renderAvatarPreview(avatarStyle);
  syncRedactionControls();
  applyExtensions();
}
const EXTENSION_ITEMS = [
  {id: 'usage', zh: '用量统计', en: 'Usage statistics', descZh: '按供应商和模型汇总本机调用次数与耗时。', descEn: 'Summarize local calls and latency by provider and model.', link: 'usage', defaultOn: true},
  {id: 'redaction', zh: '脱敏', en: 'Pre-send redaction', descZh: '请求发往模型前在本机替换为占位符，收到回复后还原。', descEn: 'Replace sensitive text locally before sending and restore on reply.', link: 'privacy', defaultOn: false},
  {id: 'topology', zh: '路由拓扑', en: 'Routing topology', descZh: '在成员与路由页展示席位、来源与模型的实时连线。', descEn: 'Visualize live seat, provider, and model connections.', link: 'routes', defaultOn: true},
  {id: 'highlights', zh: '分类高亮', en: 'Structured highlights', descZh: '为总结、赞同、反驳、结论与提问显示带标签的高亮块。', descEn: 'Render labeled highlight blocks for key discussion roles.', link: 'chat', defaultOn: true},
  {id: 'animations', zh: '界面动画', en: 'Interface animations', descZh: '启用路由连线、浮层展开和成员排序等过渡动效。', descEn: 'Enable transitions for routing lines, popovers, and sorting.', link: 'appearance', defaultOn: true},
  {id: 'artifacts', zh: '作品库', en: 'Artifacts shelf', descZh: '在侧栏显示作品架，保存和预览生成的代码或文档。', descEn: 'Show the Artifacts shelf in the sidebar.', link: 'artifacts', defaultOn: true},
  {id: 'workMode', zh: '工作模式', en: 'Work mode', descZh: '针对本机文件夹的多模型提案、讨论与文件写入工作台。', descEn: 'Multi-model workspace for local project folders.', link: 'work', defaultOn: true},
];
function extensionEnabled(id) {
  if (id === 'redaction') return redactionPrefs().enabled === true;
  if (id === 'highlights') return preferences.chatHighlights !== false;
  const ext = preferences.extensions || {};
  if (typeof ext[id] === 'boolean') return ext[id];
  const item = EXTENSION_ITEMS.find(x => x.id === id);
  return item ? item.defaultOn : true;
}
function setExtensionEnabled(id, on) {
  const statusEl = $('extensions-status');
  if (statusEl) statusEl.textContent = '';
  if (id === 'workMode' && !on) {
    const workStop = $('work-stop');
    if (workStop && !workStop.hidden) {
      if (statusEl) statusEl.textContent = '工作模式有任务正在运行，请先停止任务后再关闭。';
      applyExtensions();
      return;
    }
  }
  if (id === 'redaction') {
    preferences.redaction = {...redactionPrefs(), enabled: Boolean(on)};
    syncRedactionControls();
  } else if (id === 'highlights') {
    preferences.chatHighlights = Boolean(on);
    if ($('chat-highlights')) $('chat-highlights').checked = Boolean(on);
    rendered = []; timeline.replaceChildren(); render();
  } else {
    preferences.extensions = {...(preferences.extensions || {}), [id]: Boolean(on)};
  }
  applyExtensions();
  changed();
  void savePreferences();
}
function applyExtensions() {
  const usageOn = extensionEnabled('usage');
  const redactOn = extensionEnabled('redaction');
  const topoOn = extensionEnabled('topology');
  const animOn = extensionEnabled('animations');
  const artOn = extensionEnabled('artifacts');
  const workOn = extensionEnabled('workMode');

  const navUsage = document.querySelector('.settings-nav [data-category="usage"]');
  if (navUsage) navUsage.hidden = !usageOn;
  const routeGraph = document.querySelector('#route-dashboard .route-graph');
  if (routeGraph) routeGraph.hidden = !topoOn;
  document.documentElement.dataset.uiAnimations = String(animOn);
  if ($('artifact-shelf')) $('artifact-shelf').hidden = !artOn;
  if ($('mode-work')) $('mode-work').hidden = !workOn;
  if (!workOn && document.body.classList.contains('work-mode')) $('mode-chat')?.click();

  renderExtensionsPanel();
}
function renderExtensionsPanel() {
  const host = $('extensions-list');
  if (!host) return;
  const en = ui.language.startsWith('en');
  host.replaceChildren(...EXTENSION_ITEMS.map(item => {
    const on = extensionEnabled(item.id);
    const card = element('div', undefined, 'extension-card');
    card.dataset.extension = item.id;
    const info = element('div', undefined, 'extension-info');
    info.append(element('strong', en ? item.en : item.zh), element('small', en ? item.descEn : item.descZh));
    const actions = element('div', undefined, 'extension-actions');
    const linkBtn = element('button', en ? 'Open' : '前往', 'extension-link');
    linkBtn.type = 'button';
    linkBtn.disabled = !on;
    linkBtn.onclick = () => {
      if (item.link === 'artifacts') { prefsDialog.close(); $('artifact-shelf')?.click(); }
      else if (item.link === 'work') { prefsDialog.close(); $('mode-work')?.click(); }
      else showCategory(item.link);
    };
    const toggle = element('button', on ? (en ? 'On' : '已开启') : (en ? 'Off' : '已关闭'), 'extension-switch');
    toggle.type = 'button';
    toggle.setAttribute('role', 'switch');
    toggle.setAttribute('aria-checked', String(on));
    toggle.setAttribute('aria-label', en ? item.en : item.zh);
    toggle.onclick = () => setExtensionEnabled(item.id, !on);
    actions.append(linkBtn, toggle);
    card.append(info, actions);
    return card;
  }));
}
const REDACTION_DEFAULTS = {enabled: false, email: true, cn_phone: true, cn_id: true, bank_card: true, secret: true, ip: false, custom: []};
function redactionPrefs() {
  return {...REDACTION_DEFAULTS, ...(preferences.redaction || {})};
}
function syncRedactionControls() {
  const cfg = redactionPrefs();
  if ($('redaction-badge')) $('redaction-badge').hidden = !cfg.enabled;
  if ($('work-redaction-badge')) $('work-redaction-badge').hidden = !cfg.enabled;
  for (const key of ['enabled', 'email', 'cn_phone', 'cn_id', 'bank_card', 'secret', 'ip']) {
    const el = $(`redaction-${key}`);
    if (el) el.checked = Boolean(cfg[key]);
  }
  const customEl = $('redaction-custom');
  if (customEl && document.activeElement !== customEl) {
    customEl.value = Array.isArray(cfg.custom) ? cfg.custom.join('\n') : '';
  }
}
function saveRedactionFromUI() {
  const customRaw = ($('redaction-custom')?.value || '').split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  const custom = [...new Set(customRaw)].slice(0, 200);
  preferences.redaction = {
    enabled: Boolean($('redaction-enabled')?.checked),
    email: Boolean($('redaction-email')?.checked),
    cn_phone: Boolean($('redaction-cn_phone')?.checked),
    cn_id: Boolean($('redaction-cn_id')?.checked),
    bank_card: Boolean($('redaction-bank_card')?.checked),
    secret: Boolean($('redaction-secret')?.checked),
    ip: Boolean($('redaction-ip')?.checked),
    custom,
  };
  syncRedactionControls();
  changed();
  void savePreferences();
}
for (const key of ['enabled', 'email', 'cn_phone', 'cn_id', 'bank_card', 'secret', 'ip']) {
  $(`redaction-${key}`)?.addEventListener('change', saveRedactionFromUI);
}
$('redaction-custom')?.addEventListener('change', saveRedactionFromUI);
let redactionDays = 7;
const REDACT_LABELS = {email: '邮箱', cn_phone: '手机', cn_id: '身份证', bank_card: '银行卡', secret: '密钥', ip: 'IP', custom: '自定义'};
async function loadRedactionStats(days = redactionDays) {
  redactionDays = days;
  const host = $('redaction-stats');
  if (!host) return;
  for (const btn of document.querySelectorAll('[data-redact-days]')) {
    btn.setAttribute('aria-pressed', String(Number(btn.dataset.redactDays) === days));
  }
  try {
    const data = await json(`/api/redaction/stats?days=${days}`);
    host.replaceChildren();
    const total = element('p', `近 ${data.days} 天累计脱敏 ${data.total} 次`, 'redaction-total');
    host.append(total);
    const kinds = Object.entries(data.by_kind || {});
    if (kinds.length) {
      const maxK = Math.max(1, ...kinds.map(([, v]) => v));
      const list = element('div', undefined, 'redaction-bars');
      for (const [k, v] of kinds.sort((a, b) => b[1] - a[1])) {
        const row = element('div', undefined, 'redaction-bar-row');
        const fill = element('span', undefined, 'redaction-bar-fill');
        fill.style.width = `${Math.max(4, Math.round(v / maxK * 100))}%`;
        const track = element('span', undefined, 'redaction-bar-track');
        track.append(fill);
        row.append(element('span', REDACT_LABELS[k] || k), track, element('strong', String(v)));
        list.append(row);
      }
      host.append(list);
    }
    if ((data.by_provider || []).length) {
      const provs = element('p', `按供应商：${data.by_provider.map(p => `${providerNames.get(p.provider) || p.provider} (${p.count})`).join(' · ')}`, 'hint');
      host.append(provs);
    }
  } catch (err) {
    host.textContent = err.message;
  }
}
for (const btn of document.querySelectorAll('[data-redact-days]')) {
  btn.addEventListener('click', () => void loadRedactionStats(Number(btn.dataset.redactDays)));
}
const privacyPageEl = $('settings-privacy');
if (privacyPageEl) {
  new MutationObserver(() => {
    if (prefsDialog.open && !privacyPageEl.hidden) void loadRedactionStats();
  }).observe(privacyPageEl, {attributes: true, attributeFilter: ['hidden']});
}
function renderAvatarPreview(style) {
  const host = $('avatar-preview-strip');
  if (!host || !window.weaverAvatars) return;
  host.replaceChildren(...['claude', 'deepseek', 'gpt', 'gemini', 'qwen', 'mimo'].map(fam =>
    window.weaverAvatars.createAvatarElement(document, {model: fam, label: fam, style, sizePx: 64})
  ));
}
$('avatar-style')?.addEventListener('change', () => {
  preferences.avatarStyle = $('avatar-style').value === 'minimal' ? 'minimal' : 'ai-girls';
  appearance();
  changed();
  void savePreferences();
  rendered = []; timeline.replaceChildren(); render();
});
$('avatar-credits-btn')?.addEventListener('click', async () => {
  const body = $('avatar-credits-body');
  const dlg = $('avatar-credits-dialog');
  if (!body || !dlg) return;
  body.textContent = '...';
  dlg.showModal();
  try {
    const res = await fetch('/avatars/ai-girls/CREDITS.md');
    body.textContent = res.ok ? await res.text() : `HTTP ${res.status}`;
  } catch (err) {
    body.textContent = String(err);
  }
});
$('avatar-credits-close')?.addEventListener('click', () => $('avatar-credits-dialog')?.close());
function setUiScale(next) {
  const value = UI_SCALES.includes(Number(next)) ? Number(next) : 100;
  preferences.uiScale = value;
  appearance();
  changed();
  void savePreferences();
}
$('ui-scale')?.addEventListener('change', () => setUiScale($('ui-scale').value));
document.addEventListener('keydown', event => {
  if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
  const cur = UI_SCALES.includes(Number(preferences.uiScale)) ? Number(preferences.uiScale) : 100;
  const idx = UI_SCALES.indexOf(cur);
  if (event.key === '=' || event.key === '+' || event.code === 'NumpadAdd') {
    event.preventDefault();
    setUiScale(UI_SCALES[Math.min(UI_SCALES.length - 1, idx + 1)]);
  } else if (event.key === '-' || event.key === '_' || event.code === 'NumpadSubtract') {
    event.preventDefault();
    setUiScale(UI_SCALES[Math.max(0, idx - 1)]);
  } else if (event.key === '0' || event.code === 'Numpad0') {
    event.preventDefault();
    setUiScale(100);
  }
});
systemDark.addEventListener('change', appearance);
for (const [id, key] of [['send-shortcut','sendShortcut'], ['chat-font','chatFont'], ['chat-motion','chatMotion']]) {
  $(id).onchange = () => { preferences[key] = $(id).value; appearance(); changed(); };
}
$('chat-discussion-rounds')?.addEventListener('change', () => {
  const n = Math.min(5, Math.max(1, Number($('chat-discussion-rounds').value) || 3));
  preferences.chatDiscussionRounds = n;
  changed();
  if (activeChat()) void postAction(`/rounds ${n}`, `${n}`);
});
const DEFAULT_WORK_SKIP_DIRS = ['node_modules', '.git', '.venv', 'venv', '__pycache__', 'dist', 'build', '.next', 'target'];
function syncWorkSettingsUI() {
  const ctxSel = $('work-context-tokens');
  if (ctxSel) {
    const val = [16000, 32000, 64000, 128000].includes(preferences.workContextTokens) ? preferences.workContextTokens : 64000;
    ctxSel.value = String(val);
  }
  const skipArea = $('work-skip-dirs');
  if (skipArea) {
    const list = Array.isArray(preferences.workSkipDirs) ? preferences.workSkipDirs : DEFAULT_WORK_SKIP_DIRS;
    skipArea.value = list.join('\n');
  }
}
$('work-context-tokens')?.addEventListener('change', () => {
  preferences.workContextTokens = Number($('work-context-tokens').value) || 64000;
  changed();
});
$('work-skip-dirs')?.addEventListener('change', () => {
  preferences.workSkipDirs = $('work-skip-dirs').value.split(/[\r\n,]+/).map(s => s.trim()).filter(s => s && !s.includes('/') && !s.includes('\\'));
  changed();
});
const chatWebEnabled = new Map();
function chatWebKey() { return selected || 'new'; }
function isChatWebOn() { return chatWebEnabled.get(chatWebKey()) === true; }
window.weaverHasWebSearchProvider = false;
function openWebSearchSettings() {
  if (typeof openSettings === 'function') openSettings('web');
  else {
    $('settings')?.click();
    document.querySelector('[data-category="web"]')?.click();
  }
}
$('chat-web-config-btn')?.addEventListener('click', openWebSearchSettings);
$('work-web-config-btn')?.addEventListener('click', openWebSearchSettings);
function syncChatWebToggle() {
  const btn = $('chat-web-search');
  const hint = $('chat-web-hint');
  const card = $('chat-web-card');
  const on = isChatWebOn();
  if (btn) btn.setAttribute('aria-pressed', String(on));
  if (hint) hint.hidden = !on;
  if (card) card.hidden = !(on && !window.weaverHasWebSearchProvider);
}
$('chat-web-search')?.addEventListener('click', () => {
  chatWebEnabled.set(chatWebKey(), !isChatWebOn());
  syncChatWebToggle();
});
async function loadWebSearchSettings() {
  const listEl = $('web-search-list');
  if (!listEl) return;
  try {
    const data = await json('/api/web-search');
    window.weaverHasWebSearchProvider = Boolean(data.providers?.length);
    syncChatWebToggle();
    listEl.replaceChildren(...(data.providers || []).map(p => {
      const row = element('div', undefined, 'web-search-row');
      const left = element('div');
      left.append(element('strong', p.name), element('small', ` · ${p.kind}${p.key_hint ? ` · ${p.key_hint}` : ''}${p.base_url ? ` · ${p.base_url}` : ''}`, 'hint'));
      const right = element('div', undefined, 'settings-buttons');
      if (data.default_id === p.id) {
        right.append(element('span', '默认', 'supplier-billing'));
      } else {
        const defBtn = element('button', '设为默认');
        defBtn.type = 'button';
        defBtn.onclick = async () => { await json('/api/web-search/default', {default_id: p.id}, 'PUT'); await loadWebSearchSettings(); };
        right.append(defBtn);
      }
      const delBtn = element('button', '删除');
      delBtn.type = 'button';
      delBtn.onclick = async () => { await request(`/api/web-search/${encodeURIComponent(p.id)}`, {}, 'DELETE'); await loadWebSearchSettings(); };
      right.append(delBtn);
      row.append(left, right);
      return row;
    }));
  } catch (err) {
    if ($('web-search-status')) $('web-search-status').textContent = err.message;
  }
}
$('web-search-kind')?.addEventListener('change', () => {
  const isSearx = $('web-search-kind').value === 'searxng';
  if ($('web-search-url-wrap')) $('web-search-url-wrap').hidden = !isSearx;
});
$('web-search-form')?.addEventListener('submit', async ev => {
  ev.preventDefault();
  const statusEl = $('web-search-status');
  try {
    await json('/api/web-search', {
      name: $('web-search-name').value.trim(),
      kind: $('web-search-kind').value,
      base_url: $('web-search-url').value.trim(),
      api_key: $('web-search-key').value,
    }, 'POST');
    $('web-search-form').reset();
    if ($('web-search-url-wrap')) $('web-search-url-wrap').hidden = true;
    if (statusEl) statusEl.textContent = '已保存搜索服务。';
    await loadWebSearchSettings();
  } catch (err) {
    if (statusEl) statusEl.textContent = err.message;
  }
});
$('chat-lead-writer')?.addEventListener('change', () => {
  preferences.chatLeadWriter = $('chat-lead-writer').checked;
  changed();
  seatFields();
});
$('chat-highlights')?.addEventListener('change', () => {
  preferences.chatHighlights = $('chat-highlights').checked;
  changed();
  rendered = []; timeline.replaceChildren(); render();
});
const roomTokens = 150000;
const defaultLimits = {context_tokens:12000, reply_tokens:1200};
const contextField = $('context-tokens'), replyField = $('reply-tokens');
function limitError(context, reply) {
  if (!Number.isInteger(context) || context < 1 || context > 65536 || context >= roomTokens) return [contextField, 'app.limits.context'];
  if (!Number.isInteger(reply) || reply < 1 || reply > 8192) return [replyField, 'app.limits.reply'];
  if (context + reply > roomTokens) return [contextField, 'app.limits.total'];
  return null;
}
function savedLimits() {
  const {context_tokens, reply_tokens} = preferences.newChatLimits || {};
  return limitError(context_tokens, reply_tokens) ? defaultLimits : {context_tokens, reply_tokens};
}
function showLimitError(error) {
  for (const field of [contextField, replyField]) field.setAttribute('aria-invalid', String(field === error?.[0]));
  $('limits-error').textContent = error ? text(error[1]) : '';
}
function fillLimits(limits) {
  contextField.value = limits.context_tokens;
  replyField.value = limits.reply_tokens;
  showLimitError(null);
}
$('chat-limits').oninput = () => showLimitError(limitError(contextField.valueAsNumber, replyField.valueAsNumber));
$('chat-limits').onsubmit = event => {
  event.preventDefault();
  const context = contextField.valueAsNumber, reply = replyField.valueAsNumber;
  const error = limitError(context, reply);
  showLimitError(error);
  if (error) { error[0].focus(); return; }
  preferences.newChatLimits = {context_tokens:context, reply_tokens:reply};
  changed(); void savePreferences();
};
$('reset-limits').onclick = () => { fillLimits(defaultLimits); $('chat-limits').requestSubmit(); };
let saveTimer, saving = false, dirty = false;
let lastSavedPreferences = {};
let preferenceStatus;
function renderPreferenceStatus() {
  if (preferenceStatus) $('save-state').textContent = text(...preferenceStatus);
}
function setPreferenceStatus(key, values) {
  preferenceStatus = [key, values];
  renderPreferenceStatus();
}
function loadPreferences(saved) {
  if (prefsReady) return;
  preferences = saved;
  lastSavedPreferences = structuredClone(saved);
  prefsReady = true;
  const language = ui.normalizeLanguage(preferences.uiLanguage);
  if (uiLanguage) uiLanguage.value = language;
  ui.setLanguage(language);
  appearance();
}
function preferenceChanges(before, after) {
  const changes = Object.create(null);
  for (const key of new Set([...Object.keys(before), ...Object.keys(after)])) {
    if (JSON.stringify(before[key]) === JSON.stringify(after[key])) continue;
    const value = after[key];
    const nested = value && typeof value === 'object' && !Array.isArray(value);
    changes[key] = nested ? preferenceChanges(before[key] || {}, value) : value ?? null;
  }
  return changes;
}
function changed() {
  dirty = true;
  setPreferenceStatus('app.prefs.pending');
  clearTimeout(saveTimer);
  saveTimer = setTimeout(savePreferences, 300);
}
async function savePreferences() {
  if (!dirty || saving || !prefsReady) return;
  saving = true;
  $('retry-save').hidden = true;
  try {
    while (dirty) {
      dirty = false;
      const draft = structuredClone(preferences);
      await json('/api/preferences', preferenceChanges(lastSavedPreferences, draft), 'PATCH');
      lastSavedPreferences = draft;
    }
    setPreferenceStatus('app.prefs.saved');
  } catch (error) {
    dirty = true;
    setPreferenceStatus('app.prefs.saveFailed', {error:error.message});
    $('retry-save').hidden = false;
  } finally { saving = false; }
}
$('retry-save').onclick = savePreferences;
prefsDialog.addEventListener('close', savePreferences);
uiLanguage?.addEventListener('change', () => {
  preferences.uiLanguage = ui.setLanguage(uiLanguage.value);
  changed();
  void savePreferences();
});
if ($('theme')) $('theme').onchange = () => { preferences.theme = $('theme').value; appearance(); changed(); };
window.addEventListener('weaver:languagechange', appearance);
$('opacity').oninput = () => { preferences.opacity = Number($('opacity').value); appearance(); changed(); };
function fillRouteOptions(field, model) {
  field.replaceChildren(new Option(text('app.route.skipSeat'), ''));
  if (model && !models.includes(model)) field.append(new Option(text('app.route.unavailable', {model:routeLabel(model)}), model));
  for (const route of models) field.append(new Option(routeLabel(route), route));
  field.value = model;
}
function swapSeats(fromIdx, toIdx) {
  if (fromIdx === toIdx || fromIdx < 0 || toIdx < 0 || fromIdx >= defaults.length || toIdx >= defaults.length) return;
  const seats = preferences.seats ||= {};
  const snapshot = defaults.map((_, i) => ({...profile(i)}));
  const [moved] = snapshot.splice(fromIdx, 1);
  snapshot.splice(toIdx, 0, moved);
  snapshot.forEach((entry, i) => {
    seats[`s${i + 1}`] = {
      emoji: entry.emoji,
      name: entry.name,
      model: entry.model,
      ...(entry.image ? {image: entry.image} : {}),
    };
  });
  changed();
  void savePreferences();
  rendered = []; timeline.replaceChildren();
  seatFields();
  render();
  if (ready) restartRecovery();
}
function seatFields() {
  let dragFrom = -1;
  const count = seatCount();
  const seatNodes = activeDefaults().map((_, index) => {
    const row = element('div', undefined, 'seat');
    row.draggable = true;
    row.dataset.seatIndex = String(index);
    row.ondragstart = ev => {
      dragFrom = index;
      row.classList.add('is-dragging');
      ev.dataTransfer?.setData('text/plain', String(index));
    };
    row.ondragend = () => { dragFrom = -1; row.classList.remove('is-dragging'); };
    row.ondragover = ev => { ev.preventDefault(); row.classList.add('is-drag-over'); };
    row.ondragleave = () => row.classList.remove('is-drag-over');
    row.ondrop = ev => {
      ev.preventDefault();
      row.classList.remove('is-drag-over');
      const src = dragFrom >= 0 ? dragFrom : Number(ev.dataTransfer?.getData('text/plain'));
      if (Number.isInteger(src) && src >= 0) swapSeats(src, index);
    };

    const label = text('app.route.seat', {number:index + 1});
    const values = profile(index);

    const setSeatModel = nextModel => {
      const seats = preferences.seats ||= {};
      defaults.forEach((_, i) => {
        const seat = seats[`s${i + 1}`] ||= {};
        seat.model ??= profile(i).model;
      });
      (seats[`s${index + 1}`] ||= {}).model = nextModel;
      changed();
      void savePreferences();
      seatFields();
      render();
      if (ready) restartRecovery();
    };

    const mainRow = element('div', undefined, 'seat-row-main');
    const handle = element('span', '⠿', 'seat-drag-handle');
    handle.setAttribute('aria-hidden', 'true');
    const av = avatarNode(values, 40);
    const info = element('div', undefined, 'seat-row-info');
    const titleEl = element('strong', `${label} · ${values.name}`);
    const leadEnabled = preferences.chatLeadWriter !== false;
    const currentLeadId = room?.lead_writer || preferences.chatDefaultLeadWriter || 's1';
    const isLead = leadEnabled && `s${index + 1}` === currentLeadId;
    if (leadEnabled) {
      const roleText = isLead
        ? (ui.language === 'en' ? 'Lead writer' : '主笔')
        : (ui.language === 'en' ? 'Discussant' : '讨论成员');
      titleEl.append(element('span', roleText, `seat-role-badge${isLead ? ' is-lead' : ''}`));
    }
    info.append(
      titleEl,
      element('small', values.model ? routeLabel(values.model) : text('app.route.skipSeat')),
    );

    const controls = element('div', undefined, 'seat-row-controls');
    const pickerBtn = element('button', undefined, 'mp-trigger');
    pickerBtn.type = 'button';
    pickerBtn.dataset.seatPicker = String(index);
    pickerBtn.append(element('span', values.model ? routeLabel(values.model) : text('app.route.skipSeat'), 'mp-trigger-text'));
    pickerBtn.onclick = () => {
      if (!window.weaverModelPicker) return;
      window.weaverModelPicker.open({
        anchor: pickerBtn,
        routes: models,
        selected: values.model,
        allowEmpty: true,
        onSelect: next => setSeatModel(next),
        onRetry: () => { if (ready) restartRecovery({immediate: true}); },
      });
    };

    const toggle = element('button', values.model ? '开' : '关', 'seat-order-btn');
    toggle.type = 'button';
    toggle.setAttribute('role', 'switch');
    toggle.setAttribute('aria-checked', String(Boolean(values.model)));
    toggle.setAttribute('aria-label', `启用 ${label}`);
    toggle.onclick = () => {
      if (values.model) {
        row.dataset.lastModel = values.model;
        setSeatModel('');
      } else {
        setSeatModel(row.dataset.lastModel || models[0] || defaultModel(index));
      }
    };

    const upBtn = element('button', '↑', 'seat-order-btn');
    upBtn.type = 'button';
    upBtn.title = '上移';
    upBtn.setAttribute('aria-label', `上移 ${label}`);
    upBtn.disabled = index === 0;
    upBtn.onclick = () => swapSeats(index, index - 1);

    const downBtn = element('button', '↓', 'seat-order-btn');
    downBtn.type = 'button';
    downBtn.title = '下移';
    downBtn.setAttribute('aria-label', `下移 ${label}`);
    downBtn.disabled = index === count - 1;
    downBtn.onclick = () => swapSeats(index, index + 1);

    controls.append(pickerBtn, toggle, upBtn, downBtn);
    if (leadEnabled && !isLead) {
      const leadBtn = element('button', ui.language === 'en' ? 'Set lead' : '设为主笔', 'seat-order-btn seat-lead-btn');
      leadBtn.type = 'button';
      leadBtn.dataset.setLead = `s${index + 1}`;
      leadBtn.onclick = async () => {
        const sid = `s${index + 1}`;
        preferences.chatDefaultLeadWriter = sid;
        changed();
        if (room && room.mode === 'chat' && !room.archived && room.seats?.some(s => s.id === sid)) {
          try {
            room = await json(`/api/rooms/${encodeURIComponent(room.id)}/lead`, {lead_writer: sid}, 'PUT');
          } catch (err) { notice(err.message); }
        }
        seatFields(); render();
      };
      controls.append(leadBtn);
    }
    if (count > 1) {
      const delBtn = element('button', '×', 'seat-order-btn');
      delBtn.type = 'button';
      delBtn.title = '移除成员';
      delBtn.setAttribute('aria-label', `移除 ${label}`);
      delBtn.onclick = () => {
        const seats = preferences.seats ||= {};
        for (let i = index; i < count - 1; i++) {
          const next = seats[`s${i + 2}`];
          if (next) seats[`s${i + 1}`] = {...next};
          else delete seats[`s${i + 1}`];
        }
        delete seats[`s${count}`];
        preferences.chatSeatCount = Math.max(1, count - 1);
        changed(); seatFields(); render();
      };
      controls.append(delBtn);
    }
    mainRow.append(handle, av, info, controls);
    row.append(mainRow);

    // Keep native <select> synced for accessibility & compatibility
    const modelSelect = element('select', undefined, 'mp-sr-select');
    fillRouteOptions(modelSelect, values.model);
    modelSelect.setAttribute('aria-label', text('app.route.seatField', {seat:label, field:text('app.route.model')}));
    modelSelect.oninput = modelSelect.onchange = () => setSeatModel(modelSelect.value.trim());
    row.append(modelSelect);

    const details = element('details', undefined, 'seat-edit-details');
    details.append(element('summary', '自定义昵称与头像'));
    const grid = element('div', undefined, 'seat-edit-grid');
    for (const [key, title] of [['emoji','avatar'],['name','nickname']]) {
      const field = element('input');
      field.maxLength = key === 'emoji' ? 24 : 40;
      field.placeholder = defaults[index][key === 'emoji' ? 0 : 1];
      field.setAttribute('aria-label', text('app.route.seatField', {seat:label, field:text(`app.route.${title}`)}));
      field.value = values[key];
      field.oninput = () => {
        const seats = preferences.seats ||= {};
        const entry = seats[`s${index + 1}`] ||= {};
        entry[key] = field.value.trim();
        changed();
        rendered = []; timeline.replaceChildren();
        render();
      };
      grid.append(field);
    }
    const picker = element('input');
    picker.type = 'file'; picker.accept = 'image/*';
    picker.setAttribute('aria-label', text('app.route.seatField', {seat:label, field:text('app.route.localAvatar')}));
    picker.disabled = !window.roundtableAvatar;
    picker.onchange = async () => {
      if (!picker.files[0]) return;
      try {
        const image = await window.roundtableAvatar.fromFile(picker.files[0]);
        const seats = preferences.seats ||= {};
        (seats[`s${index + 1}`] ||= {}).image = image;
        changed(); rendered = []; timeline.replaceChildren(); render(); seatFields();
      } catch (error) { preferenceStatus = undefined; $('save-state').textContent = error.message; }
    };
    grid.append(picker);
    if (isImage(values.image)) {
      const remove = element('button', text('app.route.restoreAvatar'));
      remove.type = 'button';
      remove.onclick = () => {
        delete preferences.seats[`s${index + 1}`].image;
        changed(); rendered = []; timeline.replaceChildren(); render(); seatFields();
      };
      grid.append(remove);
    }
    details.append(grid);
    row.append(details);
    return row;
  });
  const listEl = $('seat-list');
  listEl.replaceChildren(...seatNodes);
  const foot = element('div', undefined, 'settings-buttons seat-list-foot');
  if (count < 8) {
    const addBtn = element('button', '＋ 添加成员', 'seat-add-btn');
    addBtn.type = 'button';
    addBtn.id = 'seat-add-member';
    addBtn.onclick = () => {
      preferences.chatSeatCount = Math.min(8, count + 1);
      const nextId = `s${preferences.chatSeatCount}`;
      const seats = preferences.seats ||= {};
      if (!seats[nextId]?.model && models.length) {
        seats[nextId] = {...(seats[nextId] || {}), model: models[(preferences.chatSeatCount - 1) % models.length]};
      }
      changed(); seatFields(); render();
    };
    foot.append(addBtn);
  }
  const enabledCount = activeDefaults().filter((_, i) => Boolean(profile(i).model)).length;
  if (enabledCount >= 4) {
    foot.append(element('small', '成员越多，消耗越大', 'hint'));
  }
  if (foot.childElementCount) listEl.append(foot);
}
async function openSettings(category = 'providers', browse = false) {
  drawer(false);
  try {
    if (!prefsReady) loadPreferences(await json('/api/preferences'));
    appearance(); fillLimits(savedLimits()); seatFields(); void loadWebSearchSettings(); prefsDialog.showModal(); showCategory(category);
    window.roundtableLibrary.openSettings(browse);
    if (ready) restartRecovery({immediate: needsCatalogFetch()});
  } catch (error) { notice(text('app.prefs.openFailed', {error:error.message})); }
}
$('settings').onclick = () => openSettings('providers', true);
$('configure-routes').onclick = () => openSettings(models.length ? 'routes' : 'providers');
$('members').onclick = $('seat-settings').onclick = () => openSettings('routes');
function drawer(open) {
  document.body.classList.toggle('drawer', open);
  $('shade').hidden = !open;
  $('menu').setAttribute('aria-expanded', String(open));
  if (mobile.matches) {
    document.querySelector('main').inert = open;
    if (open) $('new-chat').focus();
    else if ($('sidebar').contains(document.activeElement)) $('menu').focus();
  } else document.querySelector('main').inert = false;
}
$('menu').onclick = () => drawer(true);
$('shade').onclick = () => drawer(false);
mobile.addEventListener('change', () => drawer(false));
document.addEventListener('keydown', event => { if (event.key === 'Escape' && !$('shade').hidden) drawer(false); });

function historyList() {
  const query = $('history-search').value.trim().toLocaleLowerCase();
  const visible = rooms.filter(item => !item.user_archived && item.topic.toLocaleLowerCase().includes(query));
  const key = JSON.stringify([ui.language, selected, visible, query]);
  window.roundtableLibrary?.renderArchive();
  if (key === historyKey) return;
  historyKey = key;
  const nodes = visible.map(item => {
    const button = element('button', item.topic);
    button.title = item.topic;
    button.setAttribute('aria-current', String(String(item.id) === selected));
    button.onclick = () => openRoom(String(item.id));
        const row = element('div', undefined, 'history-row');
        row.append(button);
        window.roundtableLibrary?.addMenu(row, item);
        return row;
  });
  $('history').replaceChildren(...(nodes.length ? nodes : [element('p', text(query ? 'app.history.noMatches' : 'app.history.empty'), 'history-empty')]));
}
$('history-search').addEventListener('input', historyList);
function identity(author, seatId) {
  const seat = room?.seats?.find(s => s.id === seatId || s.id === author || s.label === author);
  const position = defaults.findIndex((_, i) => seat?.id === `s${i + 1}`);
  const index = preferences.roomSeatOrder?.[room?.id]?.[position] ?? position;
  if (index < 0) return {name: author || text('app.chat.member'), emoji: '💬'};
  const modelName = seat.display_name || seat.label;
  const nickname = preferences.seats?.[`s${index + 1}`]?.name;
  return {...profile(index), name: nickname ? `${modelName}（${nickname}）` : modelName};
}
function isImage(value) { return typeof value === 'string' && window.roundtableAvatar?.isImage(value); }
function avatarNode(speaker, sizePx = 32) {
  if (window.weaverAvatars) {
    let badgeInfo = null;
    if (window.weaverAvatars.computeFamilyBadges && typeof room !== 'undefined' && room?.seats?.length) {
      const roomBadges = window.weaverAvatars.computeFamilyBadges(room.seats.map(s => ({
        id: s.id,
        model: s.model || s.label,
        hasSeatImage: isImage(preferences?.seats?.[s.id]?.image),
      })));
      badgeInfo = roomBadges.get(speaker.id) || null;
    }
    return window.weaverAvatars.createAvatarElement(document, {
      model: speaker.model || speaker.name,
      label: speaker.name,
      seatImage: isImage(speaker.image) ? speaker.image : '',
      familyImages: preferences.familyAvatars,
      style: preferences.avatarStyle === 'minimal' ? 'minimal' : 'ai-girls',
      sizePx,
      badgeText: isImage(speaker.image) ? '' : (badgeInfo?.badgeText || ''),
      badgeColor: badgeInfo?.badgeColor || '',
    });
  }
  if (!isImage(speaker.image)) return element('span', speaker.emoji, 'avatar');
  const image = element('img', undefined, 'avatar'); image.alt = ''; image.src = speaker.image;
  return image;
}
function actionButton(label, handler, cls) {
  const button = element('button', label, cls);
  button.type = 'button';
  button.onclick = handler;
  return button;
}
function activeChat() { return room?.mode === 'chat' && !room.archived && room.phase !== 'closed'; }
function insertDraft(text) {
  if (!activeChat()) return;
  input.setRangeText(text, input.selectionStart, input.selectionEnd, 'end');
  input.dispatchEvent(new Event('input'));
  input.focus();
}
function jumpTo(node) {
  if (!node?.isConnected) return;
  const details = node.querySelector('details');
  if (details) details.open = true;
  node.tabIndex = -1;
  node.focus({preventScroll:true});
  node.scrollIntoView({block:'center'});
}
function linkSources(bubble, packetCount) {
  const walker = document.createTreeWalker(bubble, NodeFilter.SHOW_TEXT);
  const texts = [];
  while (walker.nextNode()) texts.push(walker.currentNode);
  for (const node of texts) {
    if (node.parentElement.closest('code, pre, a, button')) continue;
    const value = node.data, parts = [];
    let end = 0;
    for (const match of value.matchAll(/\[([1-9]\d*)\]/g)) {
      if (Number(match[1]) > packetCount) continue;
      const button = actionButton(match[0], () => jumpTo($(`packet-${match[1]}`)), 'source-jump');
      button.setAttribute('aria-label', text('app.chat.source', {number:match[1]}));
      parts.push(value.slice(end, match.index), button);
      end = match.index + match[0].length;
    }
    if (end) node.replaceWith(...parts, value.slice(end));
  }
}
function messageNode(message, packet) {
  const content = message.display_text ?? message.text;
  if (room?.mode === 'import') return window.roundtableImports.messageNode(message);
  if (message.kind === 'system') {
    const node = element('li', content, 'event');
    linkSources(node, packet);
    if (message.tag === 'summary') window.roundtableLibrary?.actions(node, message, room);
    return node;
  }
  const human = message.kind === 'human' || message.kind === 'user';
  const speaker = human ? {name:text('app.chat.user'),emoji:'👤'} : identity(message.author, message.seat_id);
  const isLeadSummary = message.tag === 'lead_summary';
  if (isLeadSummary) {
    const card = element('li', undefined, 'lead-summary-card');
    card.id = `packet-${packet}`;
    card.dataset.packet = packet;
    const head = element('div', undefined, 'lead-summary-head');
    const av = avatarNode(speaker, 32);
    av.setAttribute('aria-hidden', 'true');
    const titles = element('div');
    const heading = element('h4', ui.language === 'en' ? 'Lead writer summary' : '主笔总结');
    const sub = element('small', ui.language === 'en' ? `Summarized by ${speaker.name}` : `由 ${speaker.name} 汇总`);
    titles.append(heading, sub);
    head.append(av, titles);
    const body = window.roundtableMarkdown?.render(content, {highlights: preferences.chatHighlights !== false}) ?? element('div', content);
    body.classList.add('bubble');
    linkSources(body, packet - 1);
    card.append(head, body);
    return card;
  }
  const node = element('li', undefined, human ? 'message human' : 'message');
  const avatar = avatarNode(speaker);
  avatar.setAttribute('aria-hidden','true');
  const copy = element('div', undefined, 'copy');
  const summary = message.tag === 'summary';
  copy.append(element('div', [speaker.name, summary ? text('app.chat.summary') : message.tag].filter(Boolean).join(' · '), 'author'));
  if (!summary) { node.id = `packet-${packet}`; node.dataset.packet = packet; }
  const bubble = human ? element('p', content) : (window.roundtableMarkdown?.render(content, {highlights: preferences.chatHighlights !== false}) ?? element('div', content));
  bubble.classList.add('bubble');
  if (!human) linkSources(bubble, summary ? packet : packet - 1);
  const thinkingBlock = message.thinking ? window.weaverStepTimeline?.createThinkingBlock(message.thinking) : null;
  if (thinkingBlock) copy.append(thinkingBlock);
  if (['blind','盲答'].includes(message.tag)) {
    const details = element('details');
    details.append(element('summary', text('app.chat.openBlind')), bubble); copy.append(details);
  } else copy.append(bubble);
  const actions = element('div', undefined, 'message-actions');
  actions.append(actionButton(text('app.chat.copy'), async () => {
    try { await navigator.clipboard.writeText(content); notice(text('app.chat.copied')); }
    catch { notice(text('app.chat.copyFailed')); }
  }));
  if (activeChat()) {
    actions.append(actionButton(text('app.chat.quote'), () => {
      const quote = content.split('\n').map(line => `> ${line}`).join('\n');
      insertDraft(`${input.selectionStart ? '\n' : ''}> ${speaker.name}\n${quote}\n\n`);
    }));
    if (human) actions.append(actionButton(text('app.chat.editResend'), () => {
      if (sending || !activeChat()) return;
      $('edit-text').value = content;
      $('edit-status').textContent = '';
      $('edit-message').showModal();
      $('edit-text').focus();
    }));
  }
  if (message.kind === 'ai' && !room.temporary) {
    const index = room.messages.indexOf(message);
    node.dataset.artifactSource = index;
    actions.append(actionButton(text('app.chat.saveArtifact'), () => window.roundtableArtifacts.save(room.id, index)));
  }
  copy.append(actions);
  node.append(avatar, copy);
  window.roundtableLibrary?.actions(copy, message, room);
  return node;
}
const chatStepsCtrl = window.weaverStepTimeline?.createController($('chat-step-timeline'));
function resetChatStream() {
  const live = $('chat-stream-live');
  if (live) live.hidden = true;
  const t = $('chat-stream-text'); if (t) t.textContent = '';
  const n = $('chat-stream-note'); if (n) { n.textContent = ''; n.hidden = true; }
  const tb = $('chat-stream-thinking-body'); if (tb) tb.textContent = '';
  const td = $('chat-stream-thinking'); if (td) td.hidden = true;
}
function handleChatLiveEvent(data) {
  if (!data || data.id !== selected) return;
  if (data.step) {
    chatStepsCtrl?.upsert(data.step);
    return;
  }
  if (data.stream) {
    const s = data.stream;
    const live = $('chat-stream-live');
    if (!live) return;
    if (s.done) {
      resetChatStream();
      return;
    }
    live.hidden = false;
    const authorEl = $('chat-stream-author');
    if (authorEl && s.label) authorEl.textContent = identity(s.label).name;
    const noteEl = $('chat-stream-note');
    if (s.reset) {
      const textEl = $('chat-stream-text'); if (textEl) textEl.textContent = '';
      const tb = $('chat-stream-thinking-body'); if (tb) tb.textContent = '';
      const td = $('chat-stream-thinking'); if (td) td.hidden = true;
      if (noteEl) {
        noteEl.textContent = s.note || '正在补充查询…';
        noteEl.hidden = false;
      }
      return;
    }
    if (s.delta) {
      if (noteEl) noteEl.hidden = true;
      const textEl = $('chat-stream-text');
      if (textEl) textEl.textContent += s.delta;
    }
    if (s.thinking_delta) {
      if (noteEl) noteEl.hidden = true;
      const td = $('chat-stream-thinking');
      const tb = $('chat-stream-thinking-body');
      if (td && tb) {
        td.hidden = false;
        tb.textContent += s.thinking_delta;
      }
    }
    const scroll = $('scroll');
    if (scroll && scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 120) {
      scroll.scrollTop = scroll.scrollHeight;
    }
  }
}
const tools = $('group-tools');
let pendingAction = null;
async function postAction(command, label) {
  if (!activeChat() || sending || !command) return false;
  if (command === '/stop' && !window.confirm(text('app.chat.confirmStop'))) return false;
  if (/^\/(续|renew)\s+\d+$/.test(command) && !window.confirm(text('app.chat.confirmCommand', {command}))) return false;
  if (pendingAction?.text !== command || pendingAction.id !== selected) {
    pendingAction = {text:command, id:selected, key:crypto.randomUUID().replaceAll('-', '')};
  }
  tools.open = false;
  sending = true; revision++; notice(); render();
  try {
    const previous = room.messages.length;
    room = await json(`${roomPath()}/post`, {text:command, client_id:pendingAction.key});
    pendingAction = null;
    const result = room.messages.slice(previous).findLast(m => m.kind === 'system');
    notice(result?.display_text ?? result?.text ?? (label ? text('app.chat.actionSent', {label}) : text('app.chat.sent')));
    return true;
  } catch (error) {
    notice(error.message);
    $('edit-status').textContent = error.message;
    return false;
  } finally { sending = false; revision++; render(); void refresh(); }
}
$('cancel-edit').onclick = () => $('edit-message').close();
$('edit-form').onsubmit = async event => {
  event.preventDefault();
  const field = $('edit-text');
  if (sending || !field.value.trim()) return;
  field.readOnly = true;
  try { if (await postAction(field.value.trim())) $('edit-message').close(); }
  finally { field.readOnly = false; }
};
function renderDiscussionCommands() {
  const commands = [
    ['discussion', [['pause','/pause'],['resume','/resume'],['summary','/summary'],['stop','/stop']]],
    ['style', [['concise','/style concise'],['detailed','/style detailed']]],
    ['mode', [['chat','/mode chat'],['brainstorm','/mode brainstorm'],['review','/mode review'],['debate','/mode debate']]],
    ['turnSize', [1,2,3,4].map(n => [String(n), `/pace ${n}`])],
  ];
  $('discussion-commands').replaceChildren(...commands.map(([title, entries]) => {
    const row = element('div', undefined, 'tool-row');
    row.append(element('span', text(`app.tools.${title}`)));
    for (const [key, command] of entries) {
      const label = command.startsWith('/pace ') ? key : text(`app.tools.${key}`);
      const button = actionButton(label, () => postAction(command, label));
      button.title = command;
      row.append(button);
    }
    return row;
  }));
}
renderDiscussionCommands();
const mentionChooser = roundtableMentions.attach(input, $('mention-list'), $('mention-status'), () => {
  if (!selected) return roundtableMentions.draftNames(selectedModels());
  return room && !room.archived ? room.seats.map(seat => seat.display_name || seat.label) : [];
});
let membersKey = '';
function renderTools() {
  $('retry-reply').hidden = !activeChat() || !room.can_retry || !!room.thinking;
  $('retry-reply').disabled = sending;
  window.roundtableBackup?.render();
  tools.hidden = !activeChat();
  if (tools.hidden) tools.open = false;
  const names = (room?.seats || []).map(seat => seat.display_name || seat.label);
  const key = JSON.stringify([ui.language, names]);
  if (key !== membersKey) {
    membersKey = key;
    $('mention-members').replaceChildren(element('span', text('app.chat.mention')), ...names.map(name => actionButton(`@${name}`, () => {
      tools.open = false;
      const prefix = input.value.slice(0, input.selectionStart);
      insertDraft(`${prefix && !/\s$/.test(prefix) ? ' ' : ''}@${name} `);
    })));
  }
  for (const button of tools.querySelectorAll('button')) {
    button.disabled = sending;
    const [command, value] = button.title.split(' ');
    const state = room?.[`chat_${command.slice(1)}`];
    if (value && state != null) button.setAttribute('aria-pressed', String(String(state) === value));
    else button.removeAttribute('aria-pressed');
    if (typeof room?.chat_paused === 'boolean' && command === '/resume') button.disabled ||= !room.chat_paused;
    if (typeof room?.chat_paused === 'boolean' && command === '/pause') button.disabled ||= room.chat_paused && !room.thinking;
  }
}
tools.addEventListener('toggle', () => { if (tools.open) showEmoji(false); });
$('retry-reply').onclick = () => postAction('/retry', text('app.chat.retry'));
function closeTools() { tools.open = false; tools.querySelector('summary').focus(); }
document.addEventListener('keydown', event => { if (event.key === 'Escape' && tools.open) closeTools(); });
document.addEventListener('pointerdown', event => { if (tools.open && !tools.contains(event.target)) tools.open = false; });
function searchMessages() {
  const query = $('search-query').value.trim().toLocaleLowerCase();
  const results = [];
  if (query) for (const node of timeline.children) {
    const author = node.querySelector('.author')?.textContent || text('app.chat.searchRoom');
    const content = node.dataset.searchText;
    if (!`${author}\n${content}`.toLocaleLowerCase().includes(query)) continue;
    const index = Math.max(0, content.toLocaleLowerCase().indexOf(query) - 20);
    results.push(actionButton(`${author} · ${index ? '…' : ''}${content.slice(index, index + 100)}`, () => {
      $('conversation-search').close(); jumpTo(node);
    }));
  }
  $('search-results').replaceChildren(...results);
  $('search-status').textContent = query ? text('app.chat.searchFound', {count:results.length}) : '';
}
$('search-toggle').onclick = () => {
  $('conversation-search').showModal(); searchMessages(); $('search-query').focus(); $('search-query').select();
};
$('search-query').oninput = searchMessages;
const renewalSize = 50000;
function renderUsage() {
  const known = Number.isFinite(room?.spent) && room.limit > 0;
  $('usage').hidden = !known;
  const ratio = known ? room.spent / room.limit : 0;
  if (known) {
    const percent = new Intl.NumberFormat(ui.language, {style:'percent', maximumFractionDigits:1}).format(ratio);
    $('usage').textContent = text('app.usage.current', {percent});
  }
  $('renew').hidden = !known || room.archived || ratio < (room.converge_at ?? 0.8);
  $('renew').disabled = sending;
}
$('renew').onclick = async () => {
  if (sending || $('renew').hidden || !window.confirm(text('app.usage.confirm', {topic:room.topic}))) return;
  sending = true; revision++; render();
  try {
    const payload = {text:`/续 ${renewalSize}`};
    if (room.mode === 'chat') {
      pendingRenewal ||= crypto.randomUUID().replaceAll('-', '');
      payload.client_id = pendingRenewal;
    }
    const before = room.limit;
    room = await json(`${roomPath()}/post`, payload);
    pendingRenewal = null;
    $('renew-status').textContent = room.limit > before ? text('app.usage.renewed') : (room.messages.at(-1)?.text || text('app.usage.check'));
  } catch (error) { $('renew-status').textContent = error.message; }
  finally { sending = false; revision++; render(); refresh(); }
};
function render() {
  renderUsage(); renderTools(); mentionChooser.refresh();
  window.roundtableImports?.render();
  window.renderRoomRules?.(room);
  window.weaverActivity?.render();
  $('search-toggle').hidden = !room;
  const scroll = $('scroll');
  const follow = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 70;
  $('room-title').textContent = room?.topic || text(selected ? 'app.chat.loading' : 'app.chat.new');
  $('room-title').title = $('room-title').textContent;
  $('welcome').hidden = !!selected;
  $('route-hint').hidden = !ready || routesReady();
  $('active-routes').textContent = room?.seats?.length ? text('app.route.current', {
    models:room.seats.map(seat => routeLabel(seat.model)).join(ui.language === 'zh-CN' ? '、' : ', '),
  }) : '';
  $('members').replaceChildren(...activeDefaults().map((_, i) => profile(i)).filter(seat => seat.model).map(avatarNode), element('span', text('app.chat.members')));
  $('export').hidden = !room;
  $('archived-state').hidden = !room?.archived;

  $('composer').hidden = !!room?.archived;
  syncChatWebToggle();
  $('send').disabled = !ready || sending || (selected ? !room : !routesReady()) || !input.value.trim();
  const allMessages = room?.messages || [];
  const rawMessages = room?.mode === 'chat' ? allMessages.filter(m => !(m.kind === 'system' && m.tag === 'topic')) : allMessages;
  const isPassMsg = m => m && m.kind === 'ai' && (m.tag === 'pass' || ['本轮没有补充。', '本轮没有补充'].includes(String(m.display_text ?? m.text ?? '').trim()));
  const entries = [];
  let sawAi = false;
  for (let i = 0; i < rawMessages.length; ) {
    const m = rawMessages[i];
    if (m.kind === 'human' || m.kind === 'user') {
      sawAi = false;
      entries.push({type: 'msg', m});
      i++;
      continue;
    }
    if (isPassMsg(m)) {
      const grp = [];
      while (i < rawMessages.length && isPassMsg(rawMessages[i])) { grp.push(rawMessages[i]); i++; }
      const next = rawMessages[i];
      const hasLead = Boolean(room?.lead_writer);
      const allConv = !sawAi && (Boolean(next && next.tag === 'lead_summary') || hasLead);
      const names = [];
      const seen = new Set();
      for (const item of grp) {
        const n = identity(item.author, item.seat_id).name;
        if (n && !seen.has(n)) { seen.add(n); names.push(n); }
      }
      const rawItems = grp.filter(item => item.raw_text).map(item => ({author: identity(item.author, item.seat_id).name, text: item.raw_text}));
      const textLine = allConv
        ? (ui.language === 'en' ? 'Discussion converged; handing off to lead writer' : '讨论已收敛，交给主笔总结')
        : (ui.language === 'en' ? `${names.join(', ')}: nothing to add this round` : `${names.join('、')}：本轮无补充`);
      entries.push({type: 'pass_group', text: textLine, rawItems, ids: grp.map(g => g.id)});
      continue;
    }
    if (m.kind === 'ai' && m.tag !== 'summary' && m.tag !== 'lead_summary') sawAi = true;
    entries.push({type: 'msg', m});
    i++;
  }
  const keys = entries.map(e => JSON.stringify([ui.language, activeChat(), e]));
  let common = 0;
  while (common < keys.length && keys[common] === rendered[common]) common++;
  while (timeline.childElementCount > common) timeline.lastElementChild.remove();
  let packet = 0;
  for (const [index, entry] of entries.entries()) {
    if (entry.type === 'msg' && ['human', 'user', 'ai'].includes(entry.m.kind) && entry.m.tag !== 'summary') packet++;
    if (index < common) continue;
    if (entry.type === 'pass_group') {
      const li = element('li', undefined, 'pass-summary-line');
      li.append(element('span', entry.text));
      if (entry.rawItems.length) {
        const det = element('details', undefined, 'pass-raw-details');
        det.append(element('summary', ui.language === 'en' ? 'Show collapsed duplicate text' : '查看被折叠的重复内容'));
        for (const r of entry.rawItems) {
          det.append(element('div', `${r.author}：${r.text}`, 'pass-raw-item'));
        }
        li.append(det);
      }
      li.dataset.searchText = entry.text;
      timeline.append(li);
    } else {
      const node = messageNode(entry.m, packet);
      node.dataset.searchText = entry.m.display_text ?? entry.m.text;
      timeline.append(node);
    }
  }
  if ($('conversation-search').open && (common !== keys.length || common !== rendered.length)) searchMessages();
  rendered = keys;
  const thinking = room?.thinking;
  $('reply-wait').hidden = !thinking || room.archived;
  if (thinking) $('thinker').textContent = text('app.chat.typing', {name:identity(thinking).name});
  else resetChatStream();
  if (room?.steps?.length) chatStepsCtrl?.render(room.steps, {active: Boolean(thinking)});
  else if (!thinking) chatStepsCtrl?.clear();
  renderChatWebResearch(room?.web_research || null);
  if (follow) scroll.scrollTop = scroll.scrollHeight;
  historyList();
}
function renderChatWebResearch(wr) {
  const box = $('chat-web-research');
  if (!box) return;
  if (!wr || (!wr.queries?.length && !wr.sources?.length && !wr.notice)) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  const label = wr.summary_label || (wr.sources?.length ? `已联网：网页 ×${wr.sources.length}` : wr.notice);
  const list = element('ul');
  for (const s of wr.sources || []) {
    const li = element('li');
    const a = document.createElement('a');
    a.textContent = s.title || s.url;
    a.href = s.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
    li.append(a);
    list.append(li);
  }
  box.replaceChildren(element('summary', label), list);
  box.hidden = false;
}
function select(id) {
  resetChatStream();
  chatStepsCtrl?.clear();
  renderChatWebResearch(null);
  if (ready) void flushChatDraft();
  pendingAction = null; tools.open = false; showEmoji(false);
  $('conversation-search').close(); $('edit-message').close();
  $('search-query').value = ''; $('search-results').replaceChildren(); $('edit-text').value = '';
  pendingRenewal = null; $('renew-status').textContent = '';
  if (id !== selected) pendingPost = null;
  revision++; selected = id; room = null;
  input.value = ''; rendered = []; timeline.replaceChildren(); notice(); drawer(false);
  if (ready) void restoreChatDraft();
  render();
}
async function openRoom(id) {
  if (sending) return;
  select(id);
  const version = revision;
  try {
    const result = await json(roomPath());
    if (revision === version) { room = result; render(); $('scroll').scrollTop = $('scroll').scrollHeight; }
  } catch (error) { if (revision === version) notice(error.message); }
}
$('new-chat').onclick = () => { if (!sending) { select(''); input.focus(); } };
input.oninput = () => {
  restoredDrafts.delete(chatDraftKey());
  draftDirty = true;
  clearTimeout(chatDraftTimer);
  if (ready) chatDraftTimer = setTimeout(flushChatDraft, 250);
  if (pendingPost && pendingPost.draft !== input.value) pendingPost = null;
  if (chatDrafts.get(chatDraftKey()) !== input.value) draftReceipts.delete(chatDraftKey());
  $('send').disabled = !ready || sending || (selected ? !room : !routesReady()) || !input.value.trim();
};
function showEmoji(open) {
  $('emoji-palette').hidden = !open;
  $('emoji-toggle').setAttribute('aria-expanded', String(open));
}
function renderEmojiPalette() {
  const symbols = [['👍','agree'], ['💡','idea'], ['🤔','think'], ['✅','confirm'], ['📌','pin'], ['🎉','celebrate'], ['👀','watch'], ['🙌','support']];
  $('emoji-palette').replaceChildren(...symbols.map(([symbol, label]) => {
    const button = element('button', symbol);
    button.type = 'button'; button.setAttribute('aria-label', text(`app.emoji.${label}`));
    button.onclick = () => {
      input.setRangeText(symbol, input.selectionStart, input.selectionEnd, 'end');
      showEmoji(false); input.focus(); input.dispatchEvent(new Event('input'));
    };
    return button;
  }));
}
renderEmojiPalette();
$('emoji-toggle').onclick = () => {
  showEmoji($('emoji-palette').hidden);
  if (!$('emoji-palette').hidden) $('emoji-palette').firstElementChild.focus();
};
$('composer').addEventListener('keydown', event => {
  if (event.key === 'Escape' && !$('emoji-palette').hidden) { showEmoji(false); $('emoji-toggle').focus(); }
});
function sendsWithShortcut(event) {
  return event.key === 'Enter' && !event.shiftKey && !event.altKey && !event.isComposing &&
    event.keyCode !== 229 && (event.ctrlKey || event.metaKey) === (preferences.sendShortcut === 'modifier');
}
input.onkeydown = event => {
  if (mentionChooser.keydown(event)) return;
  if (sendsWithShortcut(event)) {
    event.preventDefault(); if (!event.repeat && !$('send').disabled) $('composer').requestSubmit();
  }
};
$('composer').onsubmit = async event => {
  event.preventDefault();
  const draft = input.value, message = draft.trim();
  if (!message || $('send').disabled || room?.archived) return;
  if (room && /^\/(续|renew)\s+\d+$/.test(message) && !window.confirm(text('app.chat.confirmCommand', {command:message}))) return;
  const originalDraftKey = chatDraftKey();
  const wantWeb = isChatWebOn();
  const draftWarning = () => ui.language === 'en'
    ? 'Could not save the draft locally. After restarting, a repeated send may not be detected.'
    : '草稿未能保存到本机，重启后可能无法识别重复发送。';
  let shownDraftWarning;
  void flushChatDraft();
  sending = true; revision++; notice(); render();
  try {
    let draftDeadline;
    if (!selected) {
      const topic = Array.from(message).slice(0, 4000).join('');
      const seats = activeDefaults().map((_, index) => ({index, model: profile(index).model})).filter(seat => seat.model);
      const discussionRounds = Math.min(5, Math.max(1, Number(preferences.chatDiscussionRounds) || 3));
      const leadEnabled = preferences.chatLeadWriter !== false;
      const defaultLead = preferences.chatDefaultLeadWriter || 's1';
      const leadWriter = (leadEnabled && seats.length >= 2)
        ? (seats.some((_, idx) => `s${idx + 1}` === defaultLead) ? defaultLead : 's1')
        : null;
      const created = await json('/api/rooms', {mode:'chat', topic, models:seats.map(seat => seat.model),
        room_tokens:roomTokens, ...savedLimits(), converge_at:0.8, max_rounds:4, blind:false,
        discussion_rounds:discussionRounds, lead_writer:leadWriter});
      selected = String(created.id);
      if (wantWeb) chatWebEnabled.set(selected, true);
      clearTimeout(chatDraftTimer);
      draftDirty = false;
      draftDeadline = performance.now() + 1500;
      const moved = await waitForDraftWrite(saveChatDraft(chatDraftKey(), input.value), draftDeadline);
      if (moved) void saveChatDraft(originalDraftKey, '');
      if (seats.some((seat, position) => seat.index !== position)) {
        (preferences.roomSeatOrder ||= {})[selected] = seats.map(seat => seat.index);
        changed();
      }
      room = created.messages ? created : {id:selected, topic, mode:'chat', messages:[], seats:[]};
      rooms = [{id:selected, topic}, ...rooms.filter(item => String(item.id) !== selected)]; render();
    }
    const payload = {text:message};
    if (room.mode === 'chat') {
      if (pendingPost?.id !== selected || pendingPost.draft !== draft) {
        const key = chatDraftKey();
        const savedId = chatDrafts.get(key) === draft ? draftReceipts.get(key) : null;
        const last = room.messages?.findLast(m => m.kind === 'human' || m.kind === 'user');
        if (restoredDrafts.has(key) && !savedId && last?.text === message && !window.confirm(ui.language === 'en'
          ? 'The last message is identical. Send it again?' : '上一条消息内容相同。仍要发送吗？')) return;
        pendingPost = {id:selected, draft, key:savedId || crypto.randomUUID().replaceAll('-', '')};
      }
      payload.client_id = pendingPost.key;
      if (wantWeb || isChatWebOn()) payload.web_search = true;
      draftDeadline ??= performance.now() + 1500;
      // Only bound the wait. Late saves and the eventual clear must stay in order.
      if (await waitForDraftWrite(saveChatDraft(chatDraftKey(), draft, payload.client_id), draftDeadline)) {
        if (originalDraftKey !== chatDraftKey()) void saveChatDraft(originalDraftKey, '');
      } else {
        shownDraftWarning = draftWarning();
        notice(shownDraftWarning);
      }
      if (input.value !== draft) { draftDirty = true; void flushChatDraft(); }
    }
    room = await json(`${roomPath()}/post`, payload);
    if (shownDraftWarning && $('notice').textContent === shownDraftWarning) notice();
    pendingPost = null;
    if (originalDraftKey !== chatDraftKey()) void saveChatDraft(originalDraftKey, '');
    if (input.value === draft) {
      clearTimeout(chatDraftTimer);
      draftDirty = false;
      input.value = '';
      void saveChatDraft(chatDraftKey(), '');
    } else {
      draftDirty = true;
      void flushChatDraft();
    }
    $('scroll').scrollTop = $('scroll').scrollHeight;
  } catch (error) {
    const failure = ui.language === 'en' ? `Send failed: ${error.message}` : `发送失败：${error.message}`;
    notice(shownDraftWarning ? `${failure} ${draftWarning()}` : error.message);
  }
  finally { revision++; sending = false; render(); refresh(); }
};
$('export').onclick = async () => {
  const id = selected;
  try {
    const response = await request(`${roomPath()}/export`);
    const url = URL.createObjectURL(await response.blob());
    const link = element('a'); link.href = url; link.download = `织雀-${id}.md`;
    document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000);
  } catch (error) { notice(error.message); }
};
let refreshing = false, pending = false;
async function refresh() {
  if (!ready || sending) return;
  if (refreshing) { pending = true; return; }
  refreshing = true;
  const version = revision;
  try {
    const [history, snapshot] = await Promise.allSettled([json('/api/rooms'), selected ? json(roomPath()) : null]);
    if (version !== revision) return;
    if (history.status === 'fulfilled') {
      rooms = history.value.rooms;
      if (selected && snapshot.status === 'rejected' && !rooms.some(item => item.id === selected)) {
        select(''); prefsDialog.close(); notice(text('app.chat.deleted')); return;
      }
    }
    if (snapshot.status === 'fulfilled' && snapshot.value) room = snapshot.value;
    render();
  } finally {
    refreshing = false;
    if (pending) { pending = false; void refresh(); }
  }
}
function renderConnection() {
  $('connection').textContent = text(`app.connection.${connectionState}`);
  $('connection').classList.toggle('online', connectionState === 'online');
}
function connect() {
  const url = new URL('/ws', location.href); url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const socket = new WebSocket(url);
  socket.onopen = () => { connectionState = 'online'; renderConnection(); refresh(); };
  socket.onmessage = event => {
    try {
      const data = JSON.parse(event.data);
      if (data && (data.stream || data.step)) {
        handleChatLiveEvent(data);
        return;
      }
    } catch { /* fall back to refresh */ }
    refresh();
  };
  socket.onerror = () => socket.close();
  socket.onclose = () => { connectionState = 'polling'; renderConnection(); setTimeout(connect, 3000); };
}
const shownVersions = new Set();
async function checkUpdate() {
  if (!ready || document.querySelector('dialog[open]')) return;
  try {
    const {update} = await json('/api/updates');
    if (!update || shownVersions.has(update.version) || document.querySelector('dialog[open]')) return;
    $('update-description').textContent = text('app.update.description', {version:update.version});
    $('update-link').href = update.url; $('update-dialog').showModal(); shownVersions.add(update.version);
  } catch { /* Release lookup is independent of local chat. */ }
}
let startupDelay = 1000;
let recoveryDelay = 1000;
let recoveryTimer = null;
let recoveryGeneration = 0;
let catalogLoaded = false;
let lastCatalogSig = '';
let lastCatalogAttemptAt = 0;
let stableCatalogRetries = 0;
let failedCatalogRetries = 0;
let failedPrefsRetries = 0;
const MAX_STABLE_CATALOG_RETRIES = 6;
const MAX_FAILED_RECOVERY_RETRIES = 10;
const VISIBILITY_REFRESH_THROTTLE_MS = 30000;

function catalogSignature(list) {
  return JSON.stringify([...list].sort());
}
function missingSelectedModels() {
  return selectedModels().filter(route => !models.includes(route));
}
function needsCatalogFetch() {
  return !catalogLoaded || (prefsReady ? missingSelectedModels().length > 0 : !models.length);
}
function needsBackgroundCatalog() {
  if (failedCatalogRetries >= MAX_FAILED_RECOVERY_RETRIES) return false;
  if (!catalogLoaded) return true;
  if (!prefsReady) return !models.length && stableCatalogRetries < MAX_STABLE_CATALOG_RETRIES;
  const missing = missingSelectedModels();
  if (!missing.length) return false;
  // Direct routes come from local in-memory provider settings; a 200 catalog missing only direct/ routes will not self-heal.
  if (!missing.some(route => !route.startsWith('direct/'))) return false;
  return stableCatalogRetries < MAX_STABLE_CATALOG_RETRIES;
}
function needsBackgroundPrefs() {
  return !prefsReady && failedPrefsRetries < MAX_FAILED_RECOVERY_RETRIES;
}
function applyCatalog(list, {resetStable = false} = {}) {
  models = list;
  const sig = catalogSignature(list);
  const changed = !catalogLoaded || sig !== lastCatalogSig;
  catalogLoaded = true;
  failedCatalogRetries = 0;
  lastCatalogSig = sig;
  lastCatalogAttemptAt = Date.now();
  if (resetStable || changed) stableCatalogRetries = 0;
  else stableCatalogRetries++;
  if (prefsDialog.open) seatFields();
}
function clearRecoveryTimer() {
  if (recoveryTimer !== null) {
    clearTimeout(recoveryTimer);
    recoveryTimer = null;
  }
}
function recoverStartup() {
  clearRecoveryTimer();
  const wantCatalog = needsBackgroundCatalog();
  const wantPrefs = needsBackgroundPrefs();
  if (!wantCatalog && !wantPrefs) return;
  const gen = recoveryGeneration;
  recoveryTimer = setTimeout(async () => {
    recoveryTimer = null;
    if (gen !== recoveryGeneration) return;
    if (!document.hidden) {
      const fetchCatalog = needsBackgroundCatalog();
      const fetchPrefs = needsBackgroundPrefs();
      if (fetchCatalog) lastCatalogAttemptAt = Date.now();
      const [catResult, prefResult] = await Promise.allSettled([
        fetchCatalog ? json('/api/models') : Promise.resolve(null),
        fetchPrefs ? json('/api/preferences') : Promise.resolve(null),
      ]);
      if (gen !== recoveryGeneration) return;
      let hadFailure = false;
      if (fetchCatalog) {
        if (catResult.status === 'fulfilled') applyCatalog(catResult.value.models);
        else {
          hadFailure = true;
          failedCatalogRetries++;
          stableCatalogRetries = 0;
        }
      }
      if (fetchPrefs) {
        if (prefResult.status === 'fulfilled') {
          failedPrefsRetries = 0;
          loadPreferences(prefResult.value);
        } else {
          hadFailure = true;
          failedPrefsRetries++;
        }
      }
      render();
      recoveryDelay = Math.min(recoveryDelay * 2, hadFailure ? 300000 : 30000);
    }
    if (gen === recoveryGeneration) recoverStartup();
  }, recoveryDelay);
}
function restartRecovery({immediate = false} = {}) {
  clearRecoveryTimer();
  recoveryGeneration++;
  recoveryDelay = 1000;
  stableCatalogRetries = 0;
  failedCatalogRetries = 0;
  failedPrefsRetries = 0;
  if (!immediate) {
    recoverStartup();
    return;
  }
  const gen = recoveryGeneration;
  const fetchCatalog = needsCatalogFetch();
  const fetchPrefs = !prefsReady;
  if (fetchCatalog) lastCatalogAttemptAt = Date.now();
  void Promise.allSettled([
    fetchCatalog ? json('/api/models') : Promise.resolve(null),
    fetchPrefs ? json('/api/preferences') : Promise.resolve(null),
  ]).then(([catResult, prefResult]) => {
    if (gen !== recoveryGeneration) return;
    if (fetchCatalog) {
      if (catResult.status === 'fulfilled') applyCatalog(catResult.value.models, {resetStable: true});
      else failedCatalogRetries++;
    }
    if (fetchPrefs) {
      if (prefResult.status === 'fulfilled') {
        failedPrefsRetries = 0;
        loadPreferences(prefResult.value);
      } else {
        failedPrefsRetries++;
      }
    }
    render();
    recoverStartup();
  });
}
function resumeRecoveryOnReturn() {
  if (!document.hidden && (needsCatalogFetch() || !prefsReady) && recoveryTimer === null
      && Date.now() - lastCatalogAttemptAt >= VISIBILITY_REFRESH_THROTTLE_MS) {
    restartRecovery({immediate: true});
  }
}
async function start() {
  if (ready) return;
  appearance(); renderConnection(); render();
  try {
    const hash = new URLSearchParams(location.hash.slice(1));
    if (hash.has('token')) {
      try { await json('/api/session', {token:hash.get('token')}); }
      catch (error) { if (!(await fetch('/api/rooms')).ok) throw error; }
      history.replaceState(null,'',location.pathname + location.search);
    }
    lastCatalogAttemptAt = Date.now();
    const [catalog, historyResult] = await Promise.allSettled([
      json('/api/models'), json('/api/rooms'), json('/api/preferences').then(loadPreferences),
    ]);
    if (historyResult.status === 'fulfilled') rooms = historyResult.value.rooms;
    if (catalog.status === 'fulfilled') applyCatalog(catalog.value.models, {resetStable: true});

    if (catalog.status === 'rejected' && historyResult.status === 'rejected') throw historyResult.reason;
    ready = true;
    if (draftDirty) void flushChatDraft();
    else void restoreChatDraft();
    notice(); render(); connect(); recoverStartup();
    void window.roundtableArtifacts?.follow(location.hash);
    setInterval(() => { if (!document.hidden && (connectionState !== 'online' || room?.thinking)) refresh(); }, 2000);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) {
        refresh();
        resumeRecoveryOnReturn();
      }
    });
    window.addEventListener('focus', resumeRecoveryOnReturn);
    void checkUpdate(); setInterval(checkUpdate, 3600000);
  } catch (error) {
    connectionState = 'failed'; renderConnection(); notice(error.message);
    if (!ready) {
      setTimeout(start, startupDelay);
      startupDelay = Math.min(startupDelay * 2, 30000);
    }
  }
}
window.addEventListener('weaver:languagechange', () => {
  appearance(); renderConnection(); renderPreferenceStatus(); renderDiscussionCommands(); renderEmojiPalette();
  if (prefsDialog.open) {
    seatFields();
    if ($('limits-error').textContent) showLimitError(limitError(contextField.valueAsNumber, replyField.valueAsNumber));
    $('settings-search').dispatchEvent(new Event('input'));
  }
  render();
});
void start();
