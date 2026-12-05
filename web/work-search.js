(() => {
  'use strict';
  const {t, addMessages} = window.weaverI18n;
  addMessages({en:{
    '搜索文件内容': 'Search file contents',
    '在工作区中查找文字': 'Find text in the workspace',
    '查找': 'Search',
    '正在搜索工作区…': 'Searching the workspace…',
    '请先选择工作区。': 'Choose a workspace first.',
    '加入参考文件': 'Add to reference files',
    '移出参考文件': 'Remove from reference files',
    '{path} · 第 {line} 行': '{path} · Line {line}',
    '找到 {matches} 处，检查了 {scanned} 个文件。': 'Matches: {matches}. Files scanned: {scanned}.',
    '跳过了 {count} 个文件。': 'Files skipped: {count}.',
    '已达搜索上限。': 'Search limit reached.',
  }});
  const mount = document.getElementById('work-local-search');
  if (!mount) return;
  const panel = document.createElement('details');
  const toggle = document.createElement('summary');
  const form = document.createElement('form');
  const query = document.createElement('input');
  query.type = 'search'; query.maxLength = 160;
  const run = document.createElement('button');
  const status = document.createElement('p'); status.setAttribute('role', 'status');
  const hits = document.createElement('ol');
  form.append(query, run); panel.append(toggle, form, status, hits); mount.append(panel);
  let generation = 0;
  let selection = {selected:new Set(), busy:false};
  let result, statusKey = '';
  function showStatus() {
    if (!result) { status.textContent = t(statusKey); return; }
    const summary = [t('找到 {matches} 处，检查了 {scanned} 个文件。',{matches:result.matches.length,scanned:result.scanned})];
    if (result.skipped) summary.push(t('跳过了 {count} 个文件。',{count:result.skipped}));
    if (result.truncated) summary.push(t('已达搜索上限。'));
    status.textContent = summary.join(' ');
  }
  function showSelection() {
    for (const button of hits.querySelectorAll('button')) {
      const selected = selection.selected.has(button.dataset.path);
      button.disabled = selection.busy || (Boolean(button.dataset.path) && !selected && selection.selected.size >= 12);
      if (button.dataset.path) {
        button.textContent = t(selected ? '移出参考文件' : '加入参考文件');
        button.setAttribute('aria-label',`${button.textContent} ${button.dataset.path}`);
      }
    }
  }
  function showLabels() {
    toggle.textContent = t('搜索文件内容');
    query.placeholder = t('在工作区中查找文字');
    query.setAttribute('aria-label',query.placeholder);
    run.textContent = t('查找');
    for (const button of hits.querySelectorAll('[data-location]')) {
      button.textContent = t('{path} · 第 {line} 行',{path:button.dataset.location,line:button.dataset.line});
    }
    showSelection(); showStatus();
  }
  showLabels();
  window.addEventListener('weaver:languagechange',showLabels);
  document.addEventListener('work:file-selection', ({detail}) => { selection = detail; showSelection(); });
  document.addEventListener('work:workspace-change', () => {
    generation++; run.disabled = false; query.value = ''; result = null; statusKey = '';
    hits.replaceChildren(); panel.open = false; showStatus();
  });
  form.onsubmit = async event => {
    event.preventDefault();
    const text = query.value.trim();
    if (!text) { query.focus(); return; }
    const version = ++generation;
    run.disabled = true; result = null; statusKey = '正在搜索工作区…'; hits.replaceChildren(); showStatus();
    try {
      const {workspace} = await json('/api/work/status');
      if (!workspace) throw Error('请先选择工作区。');
      const params = new URLSearchParams({workspace_id:workspace.id, q:text});
      const data = await json(`/api/work/search?${params}`);
      if (version !== generation) return;
      for (const hit of data.matches) {
        const item = document.createElement('li'), location = document.createElement('button');
        const snippet = document.createElement('p'), attach = document.createElement('button');
        const file = {workspaceId:workspace.id,path:hit.path};
        const act = detail => document.dispatchEvent(new CustomEvent('work:search-file',{detail}));
        location.type = attach.type = 'button';
        location.dataset.location = hit.path;
        location.dataset.line = hit.line;
        location.onclick = () => act({...file,line:hit.line});
        attach.dataset.path = hit.path;
        attach.onclick = () => act(file);
        snippet.textContent = hit.snippet; item.append(location, snippet, attach); hits.append(item);
      }
      result = data; showLabels();
    } catch (error) { if (version === generation) { statusKey = error.message; showStatus(); } }
    finally { if (version === generation) run.disabled = false; }
  };
})();
