'use strict';

(() => {
  const routes = $('route-dashboard'), usage = $('usage-dashboard');
  const node = element;
  const nf = new Intl.NumberFormat('zh-CN');
  const seconds = ms => `${(ms / 1000).toLocaleString('zh-CN', {maximumFractionDigits:2})} 秒`;
  const provider = (kind, id) => kind === 'chatgpt' ? 'ChatGPT 套餐' : kind === 'magpie' ? 'Magpie' : providerNames.get(id) || id || 'API 直连';
  function parts(route) {
    if (!route) return ['尚未配置', '未选择模型'];
    if (!route.startsWith('direct/')) return ['Magpie', route];
    const [, id, ...rest] = route.split('/');
    return id === 'chatgpt' ? ['ChatGPT 套餐', rest.slice(1).join('/')] : [provider('direct', id), rest.join('/')];
  }
  function selector(label, choices) {
    const field = node('select'); field.setAttribute('aria-label', label);
    for (const [value, text] of choices) field.add(new Option(text, value));
    return field;
  }
  const heading = (title, control) => {
    const row = node('div', undefined, 'activity-heading'); row.append(node('h4', title), control); return row;
  };
  function status() { const p = node('p', '', 'hint'); p.setAttribute('role', 'status'); return p; }
  const scope = node('span', '', 'hint'), graph = node('div', undefined, 'route-graph');
  const switcher = node('div', undefined, 'route-switches');
  const routeStatus = status(), search = node('input'), recent = node('ol', undefined, 'activity-recent');
  search.type = 'search'; search.placeholder = '搜索模型、来源、席位或结果'; search.setAttribute('aria-label', search.placeholder);
  routes.append(heading('路由拓扑', scope), graph, switcher, routeStatus, heading('最近调用', search), recent,
    node('p', '本次启动最近 50 次完成的调用，包含所有对话和供应商测试。', 'hint'));
  const period = selector('用量时间范围', [['1','今天'], ['7','近七天']]); period.value = '7';
  const grouping = selector('用量分组', [['model','按模型'], ['provider','按来源']]);
  const metrics = node('div', undefined, 'usage-metrics'), chart = node('div', undefined, 'usage-chart');
  const breakdown = node('div', undefined, 'usage-breakdown'), coverage = node('p', '', 'hint'), usageStatus = status();
  usage.append(heading('调用统计', period), metrics, heading('调用次数趋势', node('span','本机时间','hint')), chart,
    heading('用量明细', grouping), breakdown, coverage, usageStatus);
  let activity = null, ledger = null, routeError = '', usageError = '';
  let tab = '', sequence = 0, timer, recentKey, graphKey, usageKey, controlsKey;
  const controls = new Map();
  const prevActive = new Map();
  const flashState = new Map();
  const failedSeats = new Set();

  function graphSeats() {
    if (room) return room.seats.map(s => ({...s, name:identity(s.label, s.id).name}));
    return defaults.map((_, i) => ({...profile(i), id:`s${i+1}`}));
  }
  function routeNode(label, text, cls, extra) {
    const box = node('div', undefined, `route-node ${cls}`);
    const head = node('div', undefined, 'route-node-head');
    if (extra) head.append(extra);
    const meta = node('div', undefined, 'route-node-meta');
    meta.append(node('small', label), node('strong', text));
    head.append(meta);
    box.append(head);
    return box;
  }
  function routeConnector(active, flash) {
    const wrap = node('span', undefined, `route-line${active ? ' is-active' : ''}${flash ? ` is-done-${flash}` : ''}`);
    wrap.setAttribute('aria-hidden', 'true');
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'route-line-svg');
    svg.setAttribute('viewBox', '0 0 40 12');
    svg.setAttribute('preserveAspectRatio', 'none');
    const line = document.createElementNS(ns, 'line');
    line.setAttribute('x1', '0'); line.setAttribute('y1', '6');
    line.setAttribute('x2', '34'); line.setAttribute('y2', '6');
    const arrow = document.createElementNS(ns, 'polyline');
    arrow.setAttribute('points', '30,2 36,6 30,10');
    svg.append(line, arrow);
    wrap.append(svg);
    return wrap;
  }
  function drawRoutes() {
    const seats = graphSeats();
    scope.textContent = room ? `当前对话 · ${room.topic}` : '新对话默认配置';
    const rows = seats.map(s => {
      const active = Boolean(room && (room.thinking === s.label || activity?.activeCalls.some(c => c.roomId === room.id && c.seatId === s.id)));
      const wasActive = Boolean(prevActive.get(s.id));
      if (active) {
        failedSeats.delete(s.id);
      } else if (wasActive) {
        const last = (activity?.recentCalls || []).find(c => c.seatId === s.id && (!room || c.roomId === room.id));
        const outcome = last && last.success === false ? 'fail' : 'ok';
        if (outcome === 'fail') failedSeats.add(s.id);
        flashState.set(s.id, outcome);
        setTimeout(() => {
          if (flashState.get(s.id) === outcome) { flashState.delete(s.id); graphKey = ''; drawRoutes(); }
        }, 1050);
      }
      prevActive.set(s.id, active);
      const flash = flashState.get(s.id) || '';
      const hasFail = failedSeats.has(s.id);
      return [s.name, s.id, ...parts(s.model), active ? '调用中' : s.model ? '已配置' : '未启用', s.model || '', flash, hasFail];
    });
    const key = JSON.stringify(rows);
    if (key !== graphKey) {
      graphKey = key;
      graph.replaceChildren(...rows.map(([name,id,source,model,state,rawModel,flash,hasFail]) => {
        const isActive = state === '调用中';
        const row = node('div', undefined, `route-lane${isActive ? ' is-active' : ''}${flash ? ` is-done-${flash}` : ''}${hasFail ? ' has-fail-dot' : ''}`);
        row.dataset.active = String(isActive);
        row.dataset.seatId = id;
        const av = window.weaverAvatars
          ? window.weaverAvatars.createAvatarElement(document, {model: rawModel || name, label: name, style: preferences?.avatarStyle === 'minimal' ? 'minimal' : 'ai-girls', sizePx: 28})
          : null;
        const seatLabel = isActive ? `席位 ${id} · 正在回复…` : `席位 ${id}`;
        row.append(
          routeNode(seatLabel, name, 'seat-node', av),
          routeConnector(isActive, flash),
          routeNode('来源', source, 'source-node'),
          routeConnector(isActive, flash),
          routeNode(state, model, 'model-node'),
        );
        return row;
      }));
      if (!rows.length) graph.append(node('p','当前对话没有模型席位。','hint'));
    }
    syncControls(seats);
    const q = search.value.trim().toLocaleLowerCase();
    const history = (activity?.recentCalls || []).map(c => {
      const source = provider(c.pathKind, c.providerId), result = c.success ? '成功' : '失败';
      const label = c.seatId ? `${c.roomId && c.roomId === room?.id ? '当前对话 · ' : ''}席位 ${c.seatId}` : '供应商测试';
      const model = c.model || '未公开模型';
      return {c, source, result, label, model};
    }).filter(r => [r.source,r.result,r.label,r.model].join(' ').toLocaleLowerCase().includes(q));
    const listKey = JSON.stringify([history, q, activity !== null]);
    if (listKey !== recentKey) {
      recentKey = listKey;
      recent.replaceChildren(...history.map(({c, source, result, label, model}) => {
        const li = node('li'), text = node('div'); text.append(node('strong', model), node('small', `${source} · ${label} · ${new Date(c.timestamp).toLocaleString('zh-CN', {month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})} · ${seconds(c.durationMs)}`));
        li.append(text,node('span', result, c.success ? 'call-ok' : 'call-fail')); return li;
      }));
      if (!history.length) recent.append(node('li', !activity ? '等待读取调用记录…' : q ? '没有匹配的调用。' : '本次启动还没有完成的调用。','hint'));
    }
    routeStatus.textContent = routeError;
  }
  function syncControls(seats) {
    const editable = activeChat();
    const key = JSON.stringify([room?.id, editable, seats.map(s => s.id)]);
    if (controlsKey !== key) {
      controlsKey = key; switcher.replaceChildren(); controls.clear();
      if (editable) for (const seat of seats) {
        const id = seat.id, rid = room.id, field = selector(`切换席位 ${id} 的模型`, []), feedback = status();
        const item = {field, saving:false}; controls.set(id,item);
        const save = actionButton('应用', async () => {
          const current = room?.seats.find(s => s.id === id);
          if (!current || room.id !== rid || room.thinking || sending || item.saving || !field.value || field.value === current.model) return;
          item.saving = true; const requested = field.value; syncControls(graphSeats());
          try {
            const updated = await json(`${roomPath()}/route`, {seat:id, previous:current.model, model:requested}, 'PUT');
            if (selected === rid) { revision++; room = updated; render(); feedback.textContent = '路由已切换'; }
          } catch (e) { feedback.textContent = e.message; }
          finally { item.saving = false; if (selected === rid) { syncControls(graphSeats()); void refresh(); } }
        });
        item.save = save; field.onchange = () => { feedback.textContent = ''; syncControls(graphSeats()); };
        const trigger = node('button', undefined, 'mp-trigger');
        trigger.type = 'button';
        trigger.onclick = () => {
          if (!window.weaverModelPicker) return;
          window.weaverModelPicker.open({
            anchor: trigger,
            routes: [...new Set([field.value, ...models])].filter(Boolean),
            selected: field.value,
            onSelect: next => {
              field.value = next;
              field.onchange();
            },
          });
        };
        item.trigger = trigger;
        const line = node('div', undefined,'route-switch'); line.append(node('span',`席位 ${id}`),trigger,field,save,feedback); switcher.append(line);
        field.className = 'mp-sr-select';
      }
    }
    for (const seat of seats) {
      const item = controls.get(seat.id); if (!item) continue;
      const choices = [...new Set([seat.model,...models])].filter(Boolean);
      const options = choices.map(v => [v,routeLabel(v)]), signature = JSON.stringify(options);
      if (signature !== item.options || seat.model !== item.previous) {
        const keep = item.previous === seat.model && choices.includes(item.field.value) ? item.field.value : seat.model;
        item.field.replaceChildren(...options.map(([v,text]) => new Option(text,v)));
        item.field.value = keep; item.options = signature; item.previous = seat.model;
      }
      if (item.trigger) item.trigger.textContent = routeLabel(item.field.value);
      item.save.setAttribute('aria-disabled',String(!!room.thinking || sending || item.saving || item.field.value === seat.model));
    }
  }
  function drawUsage() {
    usageStatus.textContent = usageError || (!ledger ? '正在读取用量…' : '');
    const key = JSON.stringify([ledger, grouping.value, [...providerNames]]);
    if (key === usageKey) return; usageKey = key;
    metrics.replaceChildren(); chart.replaceChildren(); breakdown.replaceChildren(); coverage.textContent = '';
    if (!ledger) return;
    const groups = new Map(), buckets = new Map();
    const blank = () => ({calls:0, input:0, output:0, reported:0, elapsed:0});
    const total = blank();
    for (const r of ledger.rows) {
      const name = grouping.value === 'model' ? (r.model || '未公开模型') : provider(r.kind,r.provider);
      const id = grouping.value === 'model' ? name : JSON.stringify([r.kind,r.provider]);
      if (!groups.has(id)) groups.set(id, {...blank(), name});
      for (const k of Object.keys(total)) { total[k] += r[k]; groups.get(id)[k] += r[k]; }
      const bucket = period.value === '1' ? r.hour.slice(-2) : r.hour.slice(0,10);
      buckets.set(bucket,(buckets.get(bucket) || 0)+r.calls);
    }
    const count = (s,k) => s.reported ? nf.format(s[k]) : '—';
    for (const [label,value] of [['调用次数',nf.format(total.calls)],['已报告 Token',total.reported ? nf.format(total.input+total.output) : '—'],
      ['输入 Token',count(total,'input')],['输出 Token',count(total,'output')],['累计调用耗时',seconds(total.elapsed)]]) {
      const card = node('div'); card.append(node('small',label),node('strong',value)); metrics.append(card);
    }
    const keys = [];
    if (period.value === '1') for (let h=0;h<24;h++) keys.push(String(h).padStart(2,'0'));
    else { const d = new Date(ledger.start+'T00:00:00Z'); for (let i=0;i<7;i++) { keys.push(d.toISOString().slice(0,10)); d.setUTCDate(d.getUTCDate()+1); } }
    const peak = Math.max(1,...buckets.values());
    for (const [index,k] of keys.entries()) {
      const value = buckets.get(k) || 0, cell = node('div',undefined,'usage-column');
      const bar = node('div',undefined,'usage-bar'); bar.style.height = `${value/peak*100}%`;
      const track = node('div',undefined,'usage-track'); track.append(bar);
      const label = period.value === '1' ? (index%4 === 0 || index===23 ? k : '') : k.slice(5);
      cell.title = `${k}${period.value === '1' ? '时' : ''} · ${value} 次调用`;
      cell.setAttribute('role','img'); cell.setAttribute('aria-label',cell.title);
      cell.append(node('small', value ? nf.format(value) : '', 'usage-bar-value'),track,node('small',label)); chart.append(cell);
    }
    if (groups.size) {
      const table = node('table'), head = table.createTHead().insertRow();
      for (const text of [grouping.value === 'model' ? '模型' : '来源','调用','输入','输出','耗时']) head.append(node('th',text));
      const body = table.createTBody();
      for (const g of [...groups.values()].sort((a,b) => b.calls-a.calls || a.name.localeCompare(b.name))) {
        const tr = body.insertRow(); for (const v of [g.name,nf.format(g.calls),count(g,'input'),count(g,'output'),seconds(g.elapsed)]) tr.insertCell().textContent = v;
      }
      breakdown.append(table);
    } else breakdown.append(node('p','所选时间段尚无调用记录。','hint'));
    coverage.textContent = `${ledger.start} 至 ${ledger.end} · ${total.reported}/${total.calls} 次调用报告了 Token。含供应商测试，仅统计启用本地记录后的调用。${ledger.incomplete ? '部分记录写入失败。' : ''}`;
  }
  function renderPanel() { if (tab === 'routes') drawRoutes(); if (tab === 'usage') drawUsage(); }
  async function poll() {
    const seq = ++sequence; clearTimeout(timer);
    if (!tab || document.hidden) return;
    try {
      if (tab === 'routes') { const data = await json('/api/activity'); if (seq !== sequence) return; activity = data; routeError = ''; }
      else { const data = await json(`/api/usage?days=${period.value}`); if (seq !== sequence) return; ledger = data; usageError = ''; }
    } catch (e) { if (seq !== sequence) return; if (tab === 'routes') {activity = null; routeError = e.message;} else {ledger = null; usageError = e.message;} }
    if (seq === sequence) { renderPanel(); timer = setTimeout(poll, tab === 'routes' ? 1000 : 5000); }
  }
  function visibility() {
    const next = prefsDialog.open && !document.hidden && ['routes','usage'].find(id => !$(`settings-${id}`).hidden) || '';
    if (tab === next) return; tab = next; renderPanel(); void poll();
    if (next === 'usage') void json('/api/providers').then(data => { for (const p of data.providers) providerNames.set(p.id,p.name); renderPanel(); }).catch(() => {});
  }
  const observer = new MutationObserver(visibility);
  observer.observe(prefsDialog,{attributes:true, attributeFilter:['open']});
  for (const id of ['routes','usage']) observer.observe($(`settings-${id}`),{attributes:true,attributeFilter:['hidden']});
  document.addEventListener('visibilitychange',visibility);
  period.onchange = () => { ledger = null; drawUsage(); void poll(); };
  grouping.onchange = drawUsage; search.oninput = drawRoutes;
  window.weaverActivity = {render:renderPanel}; visibility();
})();
