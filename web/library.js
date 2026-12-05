'use strict';

window.roundtableLibrary = (() => {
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
  remove.onclick = async () => {
    const current = room;
    if (!current || sending || !confirm(`删除本机对话「${current.topic}」、全部发言及关联作品？此操作无法撤销。`)) return;
    try {
      await json(`/api/rooms/${current.id}`, {}, 'DELETE');
      if (selected === current.id) {
        clearTimeout(chatDraftTimer);
        draftDirty = false;
      }
      chatDrafts.delete(`chat:${current.id}`);
      prefsDialog.close(); select(''); rooms=rooms.filter(r=>r.id!==current.id); render(); await refresh();
    } catch (error) { notice(error.message); }
  };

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
    if (sending) throw new Error('请等消息发送完成后重试。');
    await json(`/api/rooms/${item.id}/archive`, {archived});
    revision++;
    rooms = rooms.map(r => r.id === item.id ? {...r, user_archived: archived} : r);
    if (archived && selected === String(item.id)) select('');
    render();
    if (archived) {
      notice(`已归档「${item.topic}」。`);
      (mobile.matches && !$('shade').hidden ? $('new-chat') : input).focus();
    } else {
      $('archive-status').textContent = `已恢复「${item.topic}」。`; archiveSearch.focus();
    }
    await refresh();
  }
  function renderArchive() {
    const query = archiveSearch.value.trim().toLocaleLowerCase();
    const archived = rooms.filter(r => r.user_archived && r.topic.toLocaleLowerCase().includes(query));
    const key = JSON.stringify([query, archived]);
    if (key === archiveKey) return;
    archiveKey = key;
    const list = $('archived-list'); list.replaceChildren();
    for (const item of archived) {
      const row = element('div', undefined, 'archive-row');
      const restore = button('恢复', async () => {
        try { await setArchived(item, false); }
        catch (error) { $('archive-status').textContent = error.message; }
      });
      restore.setAttribute('aria-label', `恢复「${item.topic}」`);
      row.append(element('span', item.topic), restore); list.append(row);
    }
    if (!archived.length) list.append(element('p', query ? '没有匹配的聊天' : '暂无已归档的聊天', 'hint'));
  }
  archiveSearch.addEventListener('input', renderArchive);

  const menu = element('div', undefined, 'history-menu');
  menu.id = 'history-menu'; menu.popover = 'auto'; $('sidebar').append(menu);
  let trigger;
  menu.addEventListener('toggle', () => trigger?.setAttribute('aria-expanded', String(menu.matches(':popover-open'))));
  function addMenu(row, item) {
    if (item.mode !== 'chat' || item.phase !== 'open' || item.archived || item.temporary) return;
    const more = actionButton('⋯', () => {
      if (menu.matches(':popover-open')) { menu.hidePopover(); if (trigger === more) return; }
      trigger?.setAttribute('aria-expanded', 'false'); trigger = more;
      const archive = button('归档聊天', async () => { menu.hidePopover(); await setArchived(item, true); });
      menu.replaceChildren(archive); menu.showPopover();
      const rect = more.getBoundingClientRect();
      menu.style.left = `${Math.max(4, rect.right - menu.offsetWidth)}px`;
      menu.style.top = `${Math.min(rect.bottom + 3, innerHeight - menu.offsetHeight - 4)}px`;
      archive.focus();
    }, 'history-more');
    more.setAttribute('aria-label', `更多操作：${item.topic}`);
    more.setAttribute('aria-expanded', 'false'); more.setAttribute('aria-controls', menu.id);
    row.append(more);
  }
  menu.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); menu.hidePopover(); trigger?.focus(); }
  });
  return {actions, openSettings, addMenu, renderArchive};
})();
