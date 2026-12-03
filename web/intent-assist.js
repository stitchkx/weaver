(() => {
  'use strict';
  const dialog = $('intent-dialog');
  const select = $('intent-seat');
  const cost = $('intent-cost');
  const run = $('intent-run');
  let session, quote, generation = 0;
  const current = s => s && session === s && dialog.open && activeChat() &&
    selected === s.id && room.id === s.id && input.value === s.draft && !sending;

  async function preview() {
    const s = session, version = ++generation;
    quote = null;
    run.disabled = true;
    if (!select.value) { cost.textContent = '当前没有可选成员。'; return; }
    cost.textContent = '正在估算 token…';
    try {
      const q = await json(s.path + '/quote', {seat:select.value, draft:s.draft});
      if (!current(s) || generation !== version) return;
      quote = q;
      cost.textContent = `${routeLabel(q.model)} · 预计输入 ${q.input} token，输出预算 ${q.output_limit} token。按该席位的套餐或余额计费，网关未返回用量时按估算记账。`;
      run.disabled = false;
    } catch (error) { if (session === s && generation === version) cost.textContent = error.message; }
  }
  $('intent-open').onclick = () => {
    tools.open = false;
    if (!activeChat() || selected !== room.id || sending) return;
    if (!input.value.trim()) { notice('请先在输入框写下问题和发言安排。'); input.focus(); return; }
    const seats = room.seats.filter(seat => !seat.muted && models.includes(seat.model));
    select.replaceChildren(...seats.map(seat => new Option(`${seat.display_name || seat.label}（${seat.id}） · ${seat.model}`, seat.id)));
    select.disabled = false;
    session = {id:selected, path:roomPath() + '/intent', draft:input.value};
    dialog.showModal();
    void preview();
  };
  select.onchange = preview;
  dialog.addEventListener('close', () => { session = null; quote = null; generation++; });
  run.onclick = async () => {
    const s = session;
    if (!current(s) || !quote || run.disabled) return;
    const token = quote.quote;
    quote = null;
    run.disabled = select.disabled = true;
    cost.textContent = '正在识别，关闭窗口可放弃提案。本次调用仍计入用量。';
    try {
      const result = await json(s.path + '/interpret', {seat:select.value, draft:s.draft, quote:token});
      if (!current(s)) {
        if (session === s) cost.textContent = '房间或草稿已经变化，提案已丢弃。';
        return;
      }
      if (result.draft) {
        input.value = result.draft;
        input.dispatchEvent(new Event('input', {bubbles:true}));
      }
      dialog.close();
      notice(`${result.draft ? '安排已写入草稿，可编辑后发送。' : '没有识别出明确安排，已保留原草稿。'}本次${result.estimated ? '估计' : '使用'} ${result.used} token。`);
      input.focus();
    } catch (error) { if (session === s) cost.textContent = error.message; }
  };
})();
