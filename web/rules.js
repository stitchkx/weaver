(() => {
  const panel = $('room-rules');
  let panelKey;
  let fields = [];

  function currentValue(snapshot, seatId) {
    return seatId ? snapshot.chat_roles?.[seatId] || '' : snapshot.chat_rule || '';
  }

  function addField(snapshot, seatId, title, limit, editable) {
    const label = element('label', `${title}（最多 ${limit} 字）`);
    const input = element('textarea');
    input.rows = 2;
    input.cols = 24;
    input.maxLength = limit * 2; // A Unicode code point can occupy two UTF-16 units.
    input.placeholder = '未设置';
    input.readOnly = !editable;
    label.append(element('br'), input);
    const status = element('span');
    status.setAttribute('role', 'status');
    const save = actionButton('保存', async () => {
      const value = input.value.trim();
      const command = seatId ? `/role ${seatId}` : '/rule';
      if (sending || room?.id !== snapshot.id || !activeChat()) return;
      const sent = await postAction(`${command} ${value || '--clear'}`, title);
      if (room?.id === snapshot.id) {
        const expected = value === '--clear' ? '' : value;
        status.textContent = sent && currentValue(room, seatId) === expected ? '已保存' : '保存失败，请重试。';
        if (sent && currentValue(room, seatId) === expected) input.value = expected;
        sync(room);
      }
    });
    const row = element('div');
    row.append(label);
    if (editable) row.append(save, status);
    panel.append(row);
    let baseline = currentValue(snapshot, seatId);
    input.value = baseline;
    function sync(state) {
      const next = currentValue(state, seatId);
      if (!editable || input.value === baseline) input.value = next;
      baseline = next;
      const over = [...input.value.trim()].length > limit;
      input.setCustomValidity(over ? `最多 ${limit} 字。` : '');
      input.readOnly = !editable || sending;
      save.disabled = sending || over || input.value.trim() === baseline;
      if (over) status.textContent = `最多 ${limit} 字。`;
    }
    input.oninput = () => { status.textContent = ''; sync(room); };
    fields.push(sync);
  }

  window.renderRoomRules = snapshot => {
    panel.hidden = snapshot?.mode !== 'chat';
    const editable = !panel.hidden && !snapshot.archived && snapshot.phase === 'open';
    const key = panel.hidden ? '' : JSON.stringify([snapshot.id, snapshot.topic, editable,
      snapshot.seats.map(seat => [seat.id, seat.display_name || seat.label])]);
    if (key !== panelKey) {
      panelKey = key;
      panel.replaceChildren();
      fields = [];
      if (!panel.hidden) {
        panel.append(element('h3', `群聊设置 · ${snapshot.topic}`),
          element('p', editable ? '清空后保存可恢复默认。' : '当前对话的群聊设置只读。', 'hint'));
        addField(snapshot, '', '群规', 800, editable);
        for (const seat of snapshot.seats) {
          addField(snapshot, seat.id, `${seat.display_name || seat.label} 的角色`, 300, editable);
        }
      }
    }
    for (const sync of fields) sync(snapshot);
  };
  window.renderRoomRules(room);
})();
