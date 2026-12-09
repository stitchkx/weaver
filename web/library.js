'use strict';

window.roundtableLibrary = (() => {
  const uiText = window.weaverI18n.t;
  window.weaverI18n.addMessages({en: {
    '归档聊天': 'Archive chat',
    '删除': 'Delete',
    '恢复': 'Restore',
    '恢复「{topic}」': 'Restore “{topic}”',
    '删除「{topic}」': 'Delete “{topic}”',
    '更多操作：{topic}': 'More actions: {topic}',
    '删除本机对话「{topic}」、全部发言及关联作品？此操作无法撤销。': 'Delete local chat “{topic}”, all messages, and linked artifacts? This cannot be undone.',
    '已归档「{topic}」。': 'Archived “{topic}”.',
    '已恢复「{topic}」。': 'Restored “{topic}”.',
    '已删除「{topic}」。': 'Deleted “{topic}”.',
    '请等消息发送完成后重试。': 'Wait for the message to finish sending and try again.',
    '没有匹配的聊天': 'No matching chats',
    '暂无已归档的聊天': 'No archived chats yet',
  }});
  const memory = document.querySelector('#pinned-messages');
  const temporary = document.querySelector('#temporary-history');
  const remove = document.querySelector('#delete-history');
  function button(text, run) {
    const control = document.createElement('button');
    control.type = 'button'; control.textContent = text;
    control.addEventListener('click', async () => {
      control.disabled = true;
      try { await run(); } catch (error) { notice(error.message); }
      finally { control.disabled = false; }
    });
    return control;
  }
  function pin(snapshot, message) {
    return json(`/api/rooms/${snapshot.id}/pin`, {message_id:message.message_id, pinned:!message.pinned}).then(refresh);
  }
  function actions(copy, message, snapshot) {
    const bar = copy.querySelector('.message-actions') || copy.appendChild(element('div', undefined, 'message-actions'));
    if (!snapshot.archived && message.message_id) {
      bar.append(button(message.pinned ? '取消置顶' : '置顶', () => pin(snapshot, message)));
    }
    if (message.tag === 'summary') {
      bar.append(button('从总结新开对话', async () => {
        if (sending) return;
        select('');
        await restoreChatDraft();
        if (selected || sending || (input.value.trim() && !confirm('用这份总结替换新对话中的草稿？'))) return;
        input.value = `根据这份讨论总结继续：\n\n${message.display_text || message.text}\n\n`;
        input.dispatchEvent(new Event('input')); input.focus();
      }));
    }
  }
  function showPrivacy() {
    temporary.checked = preferences.temporaryChats === true;
    remove.disabled = !room || sending;
    const pins = (room?.messages || []).filter(m=>m.pinned && ['ai','human'].includes(m.kind));
    memory.replaceChildren();
    for (const m of pins) {
      const row = element('p', `${m.display_author || m.author} · ${(m.display_text || m.text).slice(0,100)}`);
      if (!room.archived) row.append(button('取消置顶', async()=>{await pin(room,m);showPrivacy();}));
      memory.append(row);
    }
    if (!pins.length) memory.append(element('p','本对话还没有置顶的发言。','hint'));
  }
  temporary.onchange = async () => {
    const switchDraft = ready && !selected;
    const next = temporary.checked;
    temporary.disabled = true;
    try {
      if (switchDraft) {
        await flushChatDraft();
        await draftWrites.get(chatDraftKey())?.catch(() => {});
      }
      preferences.temporaryChats = next;
      changed();
      await savePreferences();
      if (switchDraft) {
        input.value = '';
        await restoreChatDraft();
        render();
      }
    } finally {
      temporary.disabled = false;
    }
  };
  async function deleteRoom(item, {fromArchive = false, closeDialog = false} = {}) {
    if (!item) return;
    if (sending && String(item.id) === selected) {
      const msg = uiText('请等消息发送完成后重试。');
      if (fromArchive) $('archive-status').textContent = msg;
      else notice(msg);
      return;
    }
    if (!confirm(uiText('删除本机对话「{topic}」、全部发言及关联作品？此操作无法撤销。', {topic: item.topic}))) return;
    try {
      await json(`/api/rooms/${item.id}`, {}, 'DELETE');
      if (selected === String(item.id)) {
        clearTimeout(chatDraftTimer);
        draftDirty = false;
        select('');
      }
      chatDrafts.delete(`chat:${item.id}`);
      if (closeDialog) prefsDialog.close();
      rooms = rooms.filter(r => String(r.id) !== String(item.id));
      render();
      if (fromArchive) {
        $('archive-status').textContent = uiText('已删除「{topic}」。', {topic: item.topic});
        archiveSearch.focus();
      } else {
        notice(uiText('已删除「{topic}」。', {topic: item.topic}));
      }
      await refresh();
    } catch (error) {
      if (fromArchive) $('archive-status').textContent = error.message;
      else notice(error.message);
    }
  }
  remove.onclick = () => deleteRoom(room, {closeDialog: true});

  new MutationObserver(() => { if (prefsDialog.open) showPrivacy(); }).observe(prefsDialog,{attributes:true,attributeFilter:['open']});
  const categorySearch = $('settings-search');
  const archiveSearch = $('archive-search');
  const nav = prefsDialog.querySelector('.settings-nav');
  let archiveKey = '';
  function filterCategories() {
    const query = categorySearch.value.trim().toLocaleLowerCase();
    for (const group of nav.querySelectorAll('.settings-group')) {
      for (const tab of group.querySelectorAll('[data-category]')) {
        const terms = [group.getAttribute('aria-label'), tab.textContent, tab.dataset.keywords];
        tab.hidden = !terms.join(' ').toLocaleLowerCase().includes(query);
      }
      group.hidden = !group.querySelector('button:not([hidden])');
    }
    $('settings-empty').hidden = !!nav.querySelector('.settings-group:not([hidden])');
  }
  function settingsPane(browse) {
    prefsDialog.classList.toggle('browse', browse);
    $('settings-back').hidden = browse || !mobile.matches;
    const tab = nav.querySelector('[aria-current]');
    const heading = $(tab.getAttribute('aria-controls')).querySelector('h3');
    if (browse || !heading) categorySearch.focus();
    else { heading.tabIndex = -1; heading.focus(); }
  }
  function openSettings(browse) {
    categorySearch.value = ''; filterCategories();
    archiveSearch.value = ''; $('archive-status').textContent = ''; renderArchive();
    history.pushState({...history.state, settings: true}, '');
    settingsPane(browse);
  }
  prefsDialog.addEventListener('close', () => { if (history.state?.settings) history.back(); });
  window.addEventListener('popstate', () => { if (prefsDialog.open) prefsDialog.close(); });
  $('settings-back').onclick = () => settingsPane(true);
  mobile.addEventListener('change', () => {
    if (prefsDialog.open) settingsPane(prefsDialog.classList.contains('browse'));
  });
  nav.addEventListener('click', event => { if (event.target.closest('[data-category]')) settingsPane(false); });
  categorySearch.addEventListener('input', filterCategories);
  categorySearch.addEventListener('keydown', event => {
    const first = nav.querySelector('button:not([hidden])');
    if (event.key === 'Enter') first?.click();
    if (event.key === 'ArrowDown') { event.preventDefault(); first?.focus(); }
  });

  async function setArchived(item, archived) {
    if (sending) throw new Error(uiText('请等消息发送完成后重试。'));
    await json(`/api/rooms/${item.id}/archive`, {archived});
    revision++;
    rooms = rooms.map(r => r.id === item.id ? {...r, user_archived: archived} : r);
    if (archived && selected === String(item.id)) select('');
    render();
    if (archived) {
      notice(uiText('已归档「{topic}」。', {topic: item.topic}));
      (mobile.matches && !$('shade').hidden ? $('new-chat') : input).focus();
    } else {
      $('archive-status').textContent = uiText('已恢复「{topic}」。', {topic: item.topic}); archiveSearch.focus();
    }
    await refresh();
  }
  function renderArchive() {
    const query = archiveSearch.value.trim().toLocaleLowerCase();
    const archived = rooms.filter(r => r.user_archived && r.topic.toLocaleLowerCase().includes(query));
    const key = JSON.stringify([window.weaverI18n.language, query, archived]);
    if (key === archiveKey) return;
    archiveKey = key;
    const list = $('archived-list'); list.replaceChildren();
    for (const item of archived) {
      const row = element('div', undefined, 'archive-row');
      const restore = button(uiText('恢复'), async () => {
        try { await setArchived(item, false); }
        catch (error) { $('archive-status').textContent = error.message; }
      });
      restore.setAttribute('aria-label', uiText('恢复「{topic}」', {topic: item.topic}));
      const del = button(uiText('删除'), () => deleteRoom(item, {fromArchive: true}));
      del.setAttribute('aria-label', uiText('删除「{topic}」', {topic: item.topic}));
      const actions = element('div', undefined, 'archive-actions');
      actions.append(restore, del);
      row.append(element('span', item.topic), actions); list.append(row);
    }
    if (!archived.length) list.append(element('p', uiText(query ? '没有匹配的聊天' : '暂无已归档的聊天'), 'hint'));
  }
  archiveSearch.addEventListener('input', renderArchive);

  async function forkConversation(item, chosenModels) {
    const modelsToUse = chosenModels?.length ? chosenModels : (selectedModels().length ? selectedModels() : models.slice(0, 2));
    if (!modelsToUse.length) { notice(uiText('请先在设置中配置可用模型。')); return; }
    const client_id = (crypto.randomUUID ? crypto.randomUUID() : `fork-${Date.now()}-${Math.random()}`);
    const created = await json(`/api/rooms/${item.id}/fork`, {models: modelsToUse, client_id});
    await refresh();
    await openRoom(String(created.id));
  }
  async function continueConversation(item) {
    const isActiveChat = item.mode === 'chat' && !item.archived && item.phase !== 'closed';
    if (isActiveChat) {
      await openRoom(String(item.id));
      return;
    }
    await forkConversation(item, null);
  }
  function openForkModal({initialModels, max = 4, onConfirm}) {
    const dlg = $('fork-model-dialog');
    if (!dlg) return;
    const init = Array.isArray(initialModels) && initialModels.length
      ? initialModels
      : (selectedModels().length ? selectedModels() : models.slice(0, 1));
    let picked = new Set(init.slice(0, max));
    const listBox = $('fork-model-selected');
    const errEl = $('fork-model-error');
    const confirmBtn = $('fork-model-confirm');
    const pickBtn = $('fork-model-pick');
    errEl.textContent = '';

    function syncPicked() {
      listBox.replaceChildren(...[...picked].map(m => element('span', routeLabel(m), 'mp-badge')));
      confirmBtn.disabled = picked.size === 0;
    }
    syncPicked();
    pickBtn.onclick = () => {
      window.weaverModelPicker?.open({
        anchor: pickBtn,
        routes: models,
        selectedSet: picked,
        multi: true,
        onSelect: all => { picked = new Set(all.slice(0, max)); syncPicked(); },
      });
    };
    $('fork-model-close').onclick = $('fork-model-cancel').onclick = () => dlg.close();
    confirmBtn.onclick = async () => {
      confirmBtn.disabled = true;
      errEl.textContent = '';
      try {
        await onConfirm([...picked]);
        dlg.close();
      } catch (e) {
        errEl.textContent = e.message;
        confirmBtn.disabled = picked.size === 0;
      }
    };
    dlg.showModal();
  }
  function openForkDialog(item) {
    openForkModal({
      max: 4,
      onConfirm: picked => forkConversation(item, picked),
    });
  }

  const menu = element('div', undefined, 'history-menu');
  menu.id = 'history-menu'; menu.popover = 'auto'; $('sidebar').append(menu);
  let trigger;
  menu.addEventListener('toggle', () => trigger?.setAttribute('aria-expanded', String(menu.matches(':popover-open'))));
  function addMenu(row, item) {
    const contBtn = actionButton(uiText('继续'), () => void continueConversation(item).catch(e => notice(e.message)), 'history-inline-action');
    contBtn.setAttribute('aria-label', `${uiText('继续')}：${item.topic}`);
    const forkBtn = actionButton(uiText('换模型'), () => openForkDialog(item), 'history-inline-action');
    forkBtn.setAttribute('aria-label', `${uiText('换模型继续')}：${item.topic}`);
    const more = actionButton('⋯', () => {
      if (menu.matches(':popover-open')) { menu.hidePopover(); if (trigger === more) return; }
      trigger?.setAttribute('aria-expanded', 'false'); trigger = more;
      const items = [
        button(uiText('继续'), async () => { menu.hidePopover(); await continueConversation(item); }),
        button(uiText('换模型继续'), () => { menu.hidePopover(); openForkDialog(item); }),
      ];
      if (!item.temporary) {
        items.push(button(uiText('归档聊天'), async () => { menu.hidePopover(); await setArchived(item, true); }));
      }
      items.push(button(uiText('删除'), async () => { menu.hidePopover(); await deleteRoom(item); }));
      menu.replaceChildren(...items); menu.showPopover();
      const rect = more.getBoundingClientRect();
      menu.style.left = `${Math.max(4, rect.right - menu.offsetWidth)}px`;
      menu.style.top = `${Math.min(rect.bottom + 3, innerHeight - menu.offsetHeight - 4)}px`;
      items[0].focus();
    }, 'history-more');
    more.setAttribute('aria-label', uiText('更多操作：{topic}', {topic: item.topic}));
    more.setAttribute('aria-expanded', 'false'); more.setAttribute('aria-controls', menu.id);
    row.append(contBtn, forkBtn, more);
  }
  menu.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); menu.hidePopover(); trigger?.focus(); }
  });
  return {actions, openSettings, addMenu, renderArchive, openForkModal};
})();
