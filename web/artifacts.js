'use strict';

window.roundtableArtifacts = (() => {
  const dialog = $('artifacts'), body = $('artifact-body'), status = $('artifact-status');
  let generation = 0;
  function view(title) {
    ++generation;
    $('artifact-heading').textContent = title;
    status.textContent = '';
    body.replaceChildren();
    if (!dialog.open) dialog.showModal();
    return generation;
  }
  function button(label, run) {
    const control = actionButton(label, async () => {
      control.disabled = true;
      try { await run(); } catch (err) { status.textContent = err.message; }
      finally { control.disabled = false; }
    });
    return control;
  }
  function field(label, control) {
    const wrapper = element('label', label);
    control.setAttribute('aria-label', label);
    wrapper.append(control);
    return wrapper;
  }
  function option(select, label, value) { select.add(new Option(label, value)); }
  async function shelf() {
    const token = view('作品架 · Artifacts');
    const create = button('创建作品', () => {
      if (sending) return;
      const draft = input.value;
      dialog.close();
      if (selected && !activeChat()) select('');
      input.value = (draft ? draft + '\n\n' : '') + '请制作一个可离线打开的独立 HTML 作品（报告、图表或小工具），将样式和交互写在同一文件中，用 html 代码块返回完整内容。我的需求是：';
      input.dispatchEvent(new Event('input')); input.focus();
    });
    create.disabled = sending; body.append(create);
    const items = await json('/api/artifacts');
    if (generation !== token) return;
    if (!items.length) body.append(element('p', '还没有作品。在 AI 回复下选择「保存为作品」。', 'hint'));
    for (const item of items) body.append(button(`${item.title} · v${item.version}`, () => open(item, item.version)));
  }
  async function save(roomId, index) {
    const token = view('保存为作品');
    try {
      const [langs, items] = await Promise.all([json(`/api/artifact-parts/${roomId}/${index}`), json('/api/artifacts')]);
      if (generation !== token) return;
      const part = element('select'), target = element('select'), title = element('input');
      langs.forEach((lang,i) => option(part, i ? `代码块 ${i} · ${lang}` : '完整回复 · Markdown', i));
      option(target, '新建作品', '');
      for (const item of items.filter(item => item.room === roomId)) option(target, `${item.title} · 新版本`, item.id);
      title.maxLength = 100;
      title.value = (room?.topic || '作品').slice(0, 100);
      const titleField = field('作品名称', title);
      target.onchange = () => { titleField.hidden = !!target.value; };
      body.append(field('保存内容', part), field('保存到', target), titleField, button('保存', async () => {
        const result = await json('/api/artifacts', {room:roomId, message_index:index, part:Number(part.value),
          id:target.value || null, title:title.value});
        if (generation === token) await open(result, result.version);
      }));
    } catch (err) { if (generation === token) status.textContent = err.message; }
  }
  async function saveWork({threadId, title: defaultTitle, text}) {
    const token = view('保存为作品');
    try {
      const [langs, items] = await Promise.all([
        json('/api/artifact-parts/text', {text}),
        json('/api/artifacts'),
      ]);
      if (generation !== token) return;
      const roomKey = `work:${threadId}`;
      const part = element('select'), target = element('select'), title = element('input');
      langs.forEach((lang, i) => option(part, i ? `代码块 ${i} · ${lang}` : '完整回复 · Markdown', i));
      option(target, '新建作品', '');
      for (const item of items.filter(item => item.room === roomKey)) option(target, `${item.title} · 新版本`, item.id);
      title.maxLength = 100;
      title.value = (defaultTitle || '工作作品').slice(0, 100);
      const titleField = field('作品名称', title);
      target.onchange = () => { titleField.hidden = !!target.value; };
      body.append(field('保存内容', part), field('保存到', target), titleField, button('保存', async () => {
        const result = await json('/api/artifacts/work', {
          thread_id: threadId, text, part: Number(part.value),
          id: target.value || null, title: title.value,
        });
        if (generation === token) await open(result, result.version);
      }));
    } catch (err) { if (generation === token) status.textContent = err.message; }
  }
  function download(item) {
    const extensions = {markdown:'md', html:'html', htm:'html', python:'py', javascript:'js', typescript:'ts', json:'json', css:'css'};
    const url = URL.createObjectURL(new Blob([item.content], {type:'text/plain;charset=utf-8'}));
    const link = element('a'); link.href = url;
    link.download = `${item.title.replace(/[^\p{L}\p{N}_-]/gu, '_')}-v${item.version}.${Object.hasOwn(extensions, item.language) ? extensions[item.language] : 'txt'}`;
    link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function open(item, version) {
    const token = view('读取作品…');
    const data = await json(`/api/artifacts/${item.id}/${version}`);
    if (generation !== token) return;
    $('artifact-heading').textContent = data.title;
    const versions = element('select');
    for (let i = item.version; i > 0; i--) option(versions, `v${i}`, i);
    versions.value = version;
    versions.onchange = () => open(item, Number(versions.value)).catch(err => { status.textContent = err.message; });
    body.append(field('版本', versions));
    const source = element('pre', data.content);
    if (data.static_html !== undefined) {
      const preview = element('iframe'); preview.title = '静态 HTML 预览';
      preview.setAttribute('sandbox', ''); preview.referrerPolicy = 'no-referrer';
      preview.srcdoc = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'">${data.static_html}`;
      const details = element('details'); details.append(element('summary', '查看 HTML 源码'), source);
      body.append(element('p', '静态预览仅展示文字和结构。下载原始 HTML 可保留样式和交互。', 'hint'), preview, details);
    } else if (['markdown','md'].includes(data.language)) body.append(window.roundtableMarkdown.render(data.content));
    else body.append(source);
    const isWork = String(data.room || '').startsWith('work:');
    const link = isWork ? null : element('a', '查看原发言');
    if (link) {
      link.href = `#room=${encodeURIComponent(data.room)}&reply=${data.message_index}`;
      link.onclick = event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault(); dialog.close(); void follow(link.hash);
      };
    }
    const footerNodes = [
      ...(link ? [link] : []),
      button(['html','htm'].includes(data.language) ? '下载原始 HTML' : '下载', () => download(data)),
      button('返回作品架', shelf),
      button('删除作品', async () => {
        if (!confirm(`删除「${data.title}」及其全部版本？`)) return;
        await json(`/api/artifacts/${item.id}`, {}, 'DELETE'); await shelf();
      }),
    ];
    body.append(...footerNodes);
  }
  async function follow(hash) {
    const params = new URLSearchParams(hash.slice(1));
    const id = params.get('room'), index = params.get('reply');
    if (!/^[a-f0-9]{32}$/.test(id) || !/^\d{1,9}$/.test(index)) return;
    if (room?.id !== id) {
      if (input.value.trim() && !confirm('切换到作品来源对话会清空当前草稿，继续？')) return;
      await openRoom(id);
    }
    const node = room?.id === id && timeline.querySelector(`[data-artifact-source="${index}"]`);
    if (node) jumpTo(node); else notice('当前无法打开原发言。');
  }
  $('artifact-close').onclick = () => dialog.close();
  dialog.addEventListener('close', () => { ++generation; body.replaceChildren(); status.textContent = ''; });
  $('artifact-shelf').onclick = () => { drawer(false); shelf().catch(err => { status.textContent = err.message; }); };
  window.addEventListener('hashchange', () => follow(location.hash));
  return {save, saveWork, follow};
})();
