(() => {
  'use strict';
  const mount = document.getElementById('work-local-search');
  if (!mount) return;
  const panel = document.createElement('details');
  const toggle = document.createElement('summary');
  toggle.textContent = '搜索文件内容';
  const form = document.createElement('form');
  const query = document.createElement('input');
  query.type = 'search'; query.placeholder = '在工作区中查找文字'; query.maxLength = 160;
  query.setAttribute('aria-label', query.placeholder);
  const run = document.createElement('button'); run.textContent = '查找';
  const status = document.createElement('p'); status.setAttribute('role', 'status');
  const hits = document.createElement('ol');
  form.append(query, run); panel.append(toggle, form, status, hits); mount.append(panel);
  let generation = 0;
  let selection = {selected:new Set(), busy:false};
  function showSelection() {
    for (const button of hits.querySelectorAll('button')) {
      const selected = selection.selected.has(button.dataset.path);
      button.disabled = selection.busy || (Boolean(button.dataset.path) && !selected && selection.selected.size >= 12);
      if (button.dataset.path) {
        button.textContent = selected ? '移出参考文件' : '加入参考文件';
        button.setAttribute('aria-label',`${button.textContent} ${button.dataset.path}`);
      }
    }
  }
  document.addEventListener('work:file-selection', ({detail}) => { selection = detail; showSelection(); });
  document.addEventListener('work:workspace-change', () => {
    generation++; run.disabled = false; query.value = ''; status.textContent = ''; hits.replaceChildren(); panel.open = false;
  });
  form.onsubmit = async event => {
    event.preventDefault();
    if (!query.value.trim()) { query.focus(); return; }
    const version = ++generation;
    run.disabled = true; status.textContent = '正在搜索工作区…'; hits.replaceChildren();
    try {
      const {workspace} = await json('/api/work/status');
      if (!workspace) throw Error('请先选择工作区。');
      const params = new URLSearchParams({workspace_id: workspace.id, q: query.value.trim()});
      const data = await json(`/api/work/search?${params}`);
      if (version !== generation) return;
      for (const hit of data.matches) {
        const item = document.createElement('li'), location = document.createElement('button');
        const snippet = document.createElement('p'), attach = document.createElement('button');
        const file = {workspaceId:workspace.id,path:hit.path};
        const act = detail => document.dispatchEvent(new CustomEvent('work:search-file',{detail}));
        location.type = attach.type = 'button';
        location.textContent = `${hit.path} · 第 ${hit.line} 行`;
        location.onclick = () => act({...file,line:hit.line});
        attach.dataset.path = hit.path;
        attach.onclick = () => act(file);
        snippet.textContent = hit.snippet; item.append(location, snippet, attach); hits.append(item);
      }
      showSelection();
      status.textContent = `找到 ${data.matches.length} 处${data.truncated ? '（已达搜索上限）' : ''}，检查了 ${data.scanned} 个文件${data.skipped ? `，跳过 ${data.skipped} 个` : ''}。`;
    } catch (error) { if (version === generation) status.textContent = error.message; }
    finally { if (version === generation) run.disabled = false; }
  };
})();
