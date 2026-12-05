'use strict';

(() => {
  const title = '在新对话用备用模型继续';
  const trigger = actionButton(title, openPreview);
  trigger.hidden = true;
  $('retry-reply').after(trigger);

  const dialog = element('dialog');
  dialog.setAttribute('aria-label', title);
  const destination = element('select');
  destination.setAttribute('aria-label', '新对话的模型');
  const original = element('textarea');
  original.readOnly = true;
  original.rows = 4;
  original.setAttribute('aria-label', '原用户消息');
  const status = element('p');
  status.setAttribute('role', 'status');
  const create = actionButton('打开新对话草稿', createDraft);
  const cancel = actionButton('取消', () => dialog.close());
  dialog.append(element('h2', title), element('p', '仅复制下方用户消息。新对话只有所选模型，点击发送后才会调用。'),
    original, element('p', '新对话的模型'), destination, status, cancel, create);
  document.body.append(dialog);
  let preview = null;
  let creating = false;

  function originalMessage() {
    if (!activeChat() || !room.can_retry || !room.failed_reply_model || room.thinking) return null;
    return room.messages.findLast(message => message.kind === 'human' || message.kind === 'user');
  }
  function update() {
    const message = originalMessage();
    trigger.hidden = !message;
    trigger.disabled = sending;
    if (preview && !creating && (selected !== preview.room || message?.message_id !== preview.id ||
        room?.failed_reply_model !== preview.failedModel)) dialog.close();
  }
  dialog.addEventListener('close', () => { preview = null; });
  dialog.addEventListener('cancel', event => { if (creating) event.preventDefault(); });

  async function openPreview() {
    const message = originalMessage();
    if (!message || sending || dialog.open) return;
    if (input.value) { notice('请先保存或清空输入框中的草稿，再打开备用模型对话。'); return; }
    const current = {room:selected, id:message.message_id, failedModel:room.failed_reply_model};
    preview = current;
    original.value = message.text;
    destination.replaceChildren();
    create.disabled = true;
    status.textContent = '正在读取可用模型…';
    dialog.showModal();
    try {
      const catalog = await json('/api/models');
      if (preview !== current || !dialog.open) return;
      for (const route of new Set(catalog.models)) {
        if (route !== current.failedModel) destination.add(new Option(routeLabel(route), route));
      }
      create.disabled = !destination.length;
      status.textContent = destination.length ? '' : '没有其他可用模型。可在设置中配置供应商。';
    } catch (error) { if (preview === current) status.textContent = error.message; }
  }

  async function createDraft() {
    if (!preview || sending || !destination.value || !originalMessage()) return;
    const draft = original.value;
    const route = destination.value;
    creating = sending = true;
    revision++;
    destination.disabled = cancel.disabled = create.disabled = true;
    try {
      const topic = Array.from(draft).slice(0, 4000).join('');
      const created = await json('/api/rooms', {mode:'chat', topic, models:[route], room_tokens:roomTokens,
        ...savedLimits(), converge_at:0.8, max_rounds:4, blind:false});
      dialog.close();
      select(String(created.id));
      input.value = draft;
      input.dispatchEvent(new Event('input'));
      notice(`新对话草稿 · ${routeLabel(route)}。请检查内容后发送。`);
      input.focus();
    } catch (error) { status.textContent = error.message; }
    finally {
      creating = sending = false;
      destination.disabled = cancel.disabled = create.disabled = false;
      revision++; render(); void refresh();
    }
  }
  window.roundtableBackup = {render:update};
  update();
})();
