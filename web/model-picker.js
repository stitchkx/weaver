/* Unified Model Picker component with search, provider groups, favorites, keyboard nav, and animations (Requirement 10). */
(function () {
  let activePopover = null;
  // Share dimensions between pickers in this window, never screen coordinates.
  let pickerSize = null;
  const clamp = (n, low, high) => Math.max(low, Math.min(n, high));
  let activeCleanup = null;
  let lastRefreshAt = 0;

  function isEn() {
    return (window.weaverI18n?.language || document.documentElement.lang || '').startsWith('en');
  }
  function t(zh, en) { return isEn() ? en : zh; }

  function maskAccount(raw, unmask = false) {
    const text = String(raw || '').trim();
    if (!text) return '';
    const maskOn = !unmask && document.getElementById('provider-mask-accounts')?.checked !== false;
    if (!maskOn) return text;
    if (text.includes('@')) {
      const [local, domain] = text.split('@');
      return `${local.slice(0, 1)}***@${domain}`;
    }
    return text;
  }

  function classifyRoute(route, providerMap, unmask = false) {
    if (!route) return {groupId: 'other', groupName: t('其他', 'Other'), badge: '', name: '', sub: ''};
    if (route.startsWith('direct/chatgpt/')) {
      const parts = route.split('/');
      const profileId = parts[2] || '';
      const model = parts.slice(3).join('/');
      const formatted = window.chatgptPlan?.formatRouteAccount?.(profileId, {unmask}) || '';
      const acct = formatted || maskAccount(window.chatgptPlan?.currentLabel?.() || '', unmask);
      return {
        groupId: 'chatgpt',
        groupName: 'ChatGPT',
        badge: t('套餐', 'Plan'),
        name: model,
        sub: acct || 'chatgpt.com',
        profileId,
      };
    }
    if (route.startsWith('direct/')) {
      const [, id, ...rest] = route.split('/');
      const prov = providerMap?.get(id);
      const provName = prov?.name || (typeof providerNames !== 'undefined' && providerNames.get(id)) || id;
      const isPlan = prov?.source === 'subscription';
      return {
        groupId: `provider:${id}`,
        groupName: provName,
        badge: isPlan ? t('套餐', 'Plan') : t('直连', 'Direct'),
        name: rest.join('/'),
        sub: prov?.key_hint || provName,
      };
    }
    return {
      groupId: 'magpie',
      groupName: 'Magpie',
      badge: t('经 Magpie', 'via Magpie'),
      name: route,
      sub: 'Magpie',
    };
  }

  function getFavorites() {
    const list = (typeof preferences !== 'undefined' && Array.isArray(preferences.favoriteModels))
      ? preferences.favoriteModels : [];
    return new Set(list);
  }

  function toggleFavorite(route) {
    if (typeof preferences === 'undefined') return false;
    const favs = new Set(Array.isArray(preferences.favoriteModels) ? preferences.favoriteModels : []);
    if (favs.has(route)) favs.delete(route);
    else favs.add(route);
    preferences.favoriteModels = [...favs];
    if (typeof changed === 'function') changed();
    if (typeof savePreferences === 'function') void savePreferences();
    return favs.has(route);
  }

  function close() {
    if (activeCleanup) { activeCleanup(); activeCleanup = null; }
    if (activePopover) { activePopover.remove(); activePopover = null; }
  }

  function open({
    anchor,
    routes = [],
    selected = '',
    selectedSet = null,
    multi = false,
    allowEmpty = false,
    error = '',
    onSelect,
    onRetry,
    providerMap = null,
  } = {}) {
    close();
    const pop = document.createElement('div');
    pop.className = 'mp-popover';
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', t('选择模型', 'Select model'));

    const searchWrap = document.createElement('div');
    searchWrap.className = 'mp-search-wrap';
    const search = document.createElement('input');
    search.type = 'search';
    search.className = 'mp-search';
    search.placeholder = t('筛选，或输入模型 id…', 'Filter or type model id…');
    search.setAttribute('aria-label', search.placeholder);
    let tempUnmask = false;
    const unmaskBtn = document.createElement('button');
    unmaskBtn.type = 'button';
    unmaskBtn.className = 'mp-unmask-btn';
    unmaskBtn.textContent = '👁';
    function syncUnmaskBtn() {
      const lbl = tempUnmask ? t('隐藏账户', 'Hide account') : t('显示账户', 'Show account');
      unmaskBtn.setAttribute('aria-pressed', String(tempUnmask));
      unmaskBtn.setAttribute('aria-label', lbl);
      unmaskBtn.title = lbl;
    }
    syncUnmaskBtn();
    unmaskBtn.onclick = () => {
      tempUnmask = !tempUnmask;
      syncUnmaskBtn();
      const scrollTop = list.scrollTop;
      rebuildItems();
      render();
      list.scrollTop = scrollTop;
    };
    searchWrap.append(search, unmaskBtn);

    const body = document.createElement('div');
    body.className = 'mp-body';
    const nav = document.createElement('div');
    nav.className = 'mp-nav';
    nav.setAttribute('role', 'tablist');
    const list = document.createElement('div');
    list.className = 'mp-list';
    list.setAttribute('role', 'listbox');
    const footer = document.createElement('div');
    footer.className = 'mp-footer';
    const refreshBtn = document.createElement('button');
    refreshBtn.type = 'button';
    refreshBtn.className = 'mp-footer-btn';
    refreshBtn.dataset.mpAction = 'refresh';
    const spinIcon = document.createElement('span');
    spinIcon.className = 'mp-spin-icon';
    spinIcon.textContent = '⟳';
    const refreshLabel = document.createElement('span');
    refreshLabel.textContent = t('刷新模型', 'Refresh models');
    refreshBtn.append(spinIcon, refreshLabel);

    const editBtn = document.createElement('button');
    editBtn.type = 'button';
    editBtn.className = 'mp-footer-btn';
    editBtn.dataset.mpAction = 'edit';
    const editIcon = document.createElement('span');
    editIcon.className = 'mp-spin-icon';
    editIcon.textContent = '⚙';
    const editLabel = document.createElement('span');
    editLabel.textContent = t('编辑模型…', 'Edit models…');
    editBtn.append(editIcon, editLabel);
    footer.append(refreshBtn, editBtn);

    body.append(nav, list);
    pop.append(searchWrap, body, footer);

    const host = anchor?.closest('dialog[open]') || document.body;
    host.append(pop);
    activePopover = pop;

    // Position inside viewport without overflowing 380px narrow screen
    let drag = null;
    function position() {
      drag = null;
      const width = Math.min(pickerSize?.width ?? 440, innerWidth - 16);
      const height = Math.min(pickerSize?.height ?? 380, innerHeight - 16);
      const rect = anchor?.getBoundingClientRect();
      const left = rect ? rect.left : (innerWidth - width) / 2;
      let top = rect ? rect.bottom + 6 : innerHeight * 0.14;
      if (rect && top + height > innerHeight - 8 && rect.top > innerHeight - rect.bottom) {
        top = rect.top - height - 6;
      }
      Object.assign(pop.style, {
        width: `${width}px`, height: pickerSize ? `${height}px` : '',
        left: `${clamp(left, 8, innerWidth - width - 8)}px`,
        top: `${clamp(top, 8, innerHeight - height - 8)}px`,
      });
    }
    position();

    for (const edge of ['n', 's', 'e', 'w', 'nw', 'ne', 'sw', 'se']) {
      const grip = document.createElement('div');
      grip.className = `mp-grip mp-${edge}`;
      grip.title = t('拖动调整大小，双击恢复默认', 'Drag to resize, double-click to reset');
      grip.onpointerdown = e => {
        if (drag || e.button !== 0 || !e.isPrimary) return;
        e.preventDefault();
        grip.setPointerCapture(e.pointerId);
        drag = {id: e.pointerId, x: e.clientX, y: e.clientY, box: pop.getBoundingClientRect()};
      };
      grip.onpointermove = e => {
        if (drag?.id !== e.pointerId) return;
        const {box, x, y} = drag;
        const dx = e.clientX - x, dy = e.clientY - y;
        // Pin the opposite edge, including when the menu opens above its anchor.
        const left = edge.includes('w') ? clamp(box.left + dx, 8, box.right - 340) : box.left;
        const right = edge.includes('e') ? clamp(box.right + dx, box.left + Math.min(340, box.width), innerWidth - 8) : box.right;
        const top = edge.includes('n') ? clamp(box.top + dy, 8, box.bottom - 240) : box.top;
        const bottom = edge.includes('s') ? clamp(box.bottom + dy, box.top + Math.min(240, box.height), innerHeight - 8) : box.bottom;
        Object.assign(pop.style, {
          left: `${left}px`, top: `${top}px`, width: `${right - left}px`, height: `${bottom - top}px`,
        });
        pickerSize = {width: right - left, height: bottom - top};
      };
      grip.onlostpointercapture = e => { if (drag?.id === e.pointerId) drag = null; };
      grip.ondblclick = () => { pickerSize = null; position(); };
      pop.append(grip);
    }
    let currentRoutes = [...routes];
    let currentProviderMap = providerMap ? new Map(providerMap) : null;
    let groupErrors = new Map();
    let refreshing = false;
    let items = [];
    function rebuildItems() {
      items = currentRoutes.map(route => ({route, ...classifyRoute(route, currentProviderMap, tempUnmask)}));
    }
    rebuildItems();

    async function doRefresh() {
      if (refreshing) return;
      const now = Date.now();
      if (now - lastRefreshAt < 5000) return;
      lastRefreshAt = now;
      refreshing = true;
      refreshBtn.disabled = true;
      spinIcon.classList.add('is-spinning');
      groupErrors = new Map();
      const scrollTop = list.scrollTop;
      const updatedSet = new Set();
      let latestProviders = [];
      try {
        try {
          const mg = await json('/api/magpie');
          if (Array.isArray(mg?.models)) {
            for (const m of mg.models) updatedSet.add(m);
            if (typeof applyCatalog === 'function') applyCatalog(mg.models, {resetStable: true});
            else if (typeof models !== 'undefined') models = mg.models;
          }
          if (mg?.gateway?.catalogStatus && mg.gateway.catalogStatus !== 'ready' && mg.gateway.catalogStatus !== 'offline') {
            groupErrors.set('magpie', mg.gateway.catalogStatus);
          }
        } catch (err) {
          groupErrors.set('magpie', err?.message || t('刷新失败', 'Refresh failed'));
        }

        try {
          const provRes = await json('/api/providers');
          latestProviders = Array.isArray(provRes?.providers) ? provRes.providers : [];
          currentProviderMap = new Map(latestProviders.map(r => [r.id, r]));
          for (const row of latestProviders) {
            if (!row.enabled) continue;
            for (const m of row.models || []) updatedSet.add(`direct/${row.id}/${m}`);
            if (row.has_key) {
              try {
                const disc = await json(`/api/providers/${encodeURIComponent(row.id)}/discover`, {});
                if (Array.isArray(disc?.models)) {
                  for (const m of disc.models) updatedSet.add(`direct/${row.id}/${m}`);
                }
              } catch (err) {
                groupErrors.set(`provider:${row.id}`, err?.message || t('刷新失败', 'Refresh failed'));
              }
            }
          }
        } catch (err) {
          groupErrors.set('providers', err?.message || t('刷新失败', 'Refresh failed'));
        }

        const hasChatGPT = currentRoutes.some(r => r.startsWith('direct/chatgpt/')) || Boolean(window.chatgptPlan?.currentLabel?.());
        if (hasChatGPT) {
          try {
            const cg = await json('/api/chatgpt/models', {});
            if (cg?.error) {
              groupErrors.set('chatgpt', cg.error);
            } else if (Array.isArray(cg?.models)) {
              const pid = cg.active || 'default';
              for (const m of cg.models) updatedSet.add(`direct/chatgpt/${pid}/${m}`);
            }
          } catch (err) {
            groupErrors.set('chatgpt', err?.message || t('刷新失败', 'Refresh failed'));
          }
        }

        if (updatedSet.size) {
          currentRoutes = [...updatedSet];
        }
        rebuildItems();
        render();
        list.scrollTop = scrollTop;
      } finally {
        refreshing = false;
        refreshBtn.disabled = false;
        spinIcon.classList.remove('is-spinning');
      }
    }

    function doEditModels() {
      const focused = visibleItems[focusIndex];
      const route = (focused && !focused.isFooter && focused.route) ? focused.route : (selected || '');
      close();
      if (typeof prefsDialog !== 'undefined' && !prefsDialog.open && typeof prefsDialog.showModal === 'function') {
        prefsDialog.showModal();
      }
      if (typeof showCategory === 'function') showCategory('providers');
      if (route.startsWith('direct/chatgpt/')) {
        window.providerSettings?.openChatGPT?.();
      } else if (route.startsWith('direct/')) {
        const provId = route.split('/')[1];
        const rows = window.providerSettings?.getSavedRows?.() || [];
        const match = rows.find(r => r.id === provId) || currentProviderMap?.get(provId);
        if (match) window.providerSettings?.openEditor?.(match);
      } else if (route) {
        window.providerSettings?.openMagpie?.();
      }
    }

    refreshBtn.onclick = () => { void doRefresh(); };
    editBtn.onclick = () => { doEditModels(); };
    const currentSel = multi ? new Set(selectedSet || []) : new Set(selected ? [selected] : []);
    let activeGroup = 'all';
    let focusIndex = 0;
    let visibleItems = [];

    function buildGroups() {
      const favs = getFavorites();
      const map = new Map();
      for (const item of items) {
        if (!map.has(item.groupId)) map.set(item.groupId, {id: item.groupId, name: item.groupName, count: 0});
        map.get(item.groupId).count++;
      }
      const tabs = [
        {id: 'all', name: t('全部', 'All'), count: items.length},
        {id: 'favorites', name: t('收藏', 'Favorites'), count: items.filter(i => favs.has(i.route)).length},
        ...map.values(),
      ];
      nav.replaceChildren(...tabs.map(g => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'mp-nav-btn';
        btn.dataset.group = g.id;
        btn.setAttribute('aria-selected', String(activeGroup === g.id));
        btn.textContent = g.name;
        btn.onclick = () => { activeGroup = g.id; focusIndex = 0; render(); search.focus(); };
        return btn;
      }));
    }

    function render() {
      buildGroups();
      list.replaceChildren();
      if (error) {
        const errBox = document.createElement('div');
        errBox.className = 'mp-empty';
        const p = document.createElement('p');
        p.textContent = error;
        errBox.append(p);
        if (onRetry) {
          const retry = document.createElement('button');
          retry.type = 'button';
          retry.className = 'mp-retry';
          retry.textContent = t('重试', 'Retry');
          retry.onclick = () => { close(); onRetry(); };
          errBox.append(retry);
        }
        list.append(errBox);
        visibleItems = [];
        return;
      }

      const q = search.value.trim().toLowerCase();
      const favs = getFavorites();
      const filtered = items.filter(item => {
        if (activeGroup === 'favorites' && !favs.has(item.route)) return false;
        if (activeGroup !== 'all' && activeGroup !== 'favorites' && item.groupId !== activeGroup) return false;
        if (!q) return true;
        return `${item.name} ${item.route} ${item.groupName} ${item.badge}`.toLowerCase().includes(q);
      });

      visibleItems = [];
      if (allowEmpty && !multi && !q && activeGroup === 'all') {
        const emptyRow = document.createElement('div');
        emptyRow.className = 'mp-item';
        emptyRow.setAttribute('role', 'option');
        emptyRow.dataset.route = '';
        emptyRow.setAttribute('aria-selected', String(currentSel.size === 0));
        const label = document.createElement('span');
        label.className = 'mp-item-name';
        label.textContent = t('不启用此席位', 'Skip this seat');
        const check = document.createElement('span');
        check.className = 'mp-check';
        check.textContent = '✓';
        emptyRow.append(label, check);
        emptyRow.onclick = () => { onSelect?.(''); close(); anchor?.focus(); };
        list.append(emptyRow);
        visibleItems.push({route: '', el: emptyRow});
      }

      if (!filtered.length) {
        const empty = document.createElement('p');
        empty.className = 'mp-empty';
        empty.textContent = activeGroup === 'favorites'
          ? t('还没有收藏的模型。点击星标即可收藏。', 'No favorite models yet. Click a star to favorite.')
          : t('没有匹配的模型。', 'No matching models.');
        list.append(empty);
        visibleItems.push({route: '', el: refreshBtn, isFooter: true}, {route: '', el: editBtn, isFooter: true});
        if (focusIndex >= visibleItems.length) focusIndex = Math.max(0, visibleItems.length - 1);
        syncFocus();
        return;
      }

      const byGroup = new Map();
      for (const item of filtered) {
        if (!byGroup.has(item.groupId)) byGroup.set(item.groupId, {name: item.groupName, items: []});
        byGroup.get(item.groupId).items.push(item);
      }
      for (const [gId, {name: gName, items: groupItems}] of byGroup) {
        const header = document.createElement('div');
        header.className = 'mp-group-title';
        header.dataset.groupId = gId;
        const brandIcon = window.weaverBrands?.brandAvatar?.(gName, '', '', true);
        if (brandIcon) {
          header.append(brandIcon, document.createTextNode(gName));
        } else {
          header.textContent = gName;
        }
        const gErr = groupErrors.get(gId);
        if (gErr) {
          const errTag = document.createElement('span');
          errTag.className = 'mp-group-err';
          errTag.textContent = `${t('刷新失败', 'Refresh failed')}：${gErr}`;
          header.append(errTag);
        }
        list.append(header);
        for (const item of groupItems) {
          const row = document.createElement('div');
          row.className = 'mp-item';
          row.setAttribute('role', 'option');
          row.dataset.route = item.route;
          const isSel = currentSel.has(item.route);
          row.setAttribute('aria-selected', String(isSel));

          const av = window.weaverAvatars
            ? window.weaverAvatars.createAvatarElement(document, {
              model: item.route,
              label: item.name,
              style: (typeof preferences !== 'undefined' && preferences.avatarStyle === 'minimal') ? 'minimal' : 'ai-girls',
              sizePx: 28,
            })
            : document.createElement('span');

          const main = document.createElement('div');
          main.className = 'mp-item-main';
          const top = document.createElement('div');
          top.className = 'mp-item-top';
          const nameEl = document.createElement('span');
          nameEl.className = 'mp-item-name';
          nameEl.textContent = item.name;
          nameEl.title = item.name;
          top.append(nameEl);
          if (item.badge) {
            const badge = document.createElement('span');
            badge.className = 'mp-badge';
            badge.textContent = item.badge;
            top.append(badge);
          }
          const sub = document.createElement('small');
          sub.className = 'mp-item-sub';
          sub.textContent = item.sub;
          main.append(top, sub);

          const check = document.createElement('span');
          check.className = 'mp-check';
          check.textContent = '✓';

          const star = document.createElement('button');
          star.type = 'button';
          star.className = 'mp-star';
          const isFav = favs.has(item.route);
          star.setAttribute('aria-pressed', String(isFav));
          star.setAttribute('aria-label', isFav ? t('取消收藏', 'Unfavorite') : t('收藏模型', 'Favorite model'));
          star.textContent = isFav ? '★' : '☆';
          star.onclick = ev => {
            ev.stopPropagation();
            toggleFavorite(item.route);
            render();
            search.focus();
          };

          row.append(av, main, check, star);
          row.onclick = () => {
            if (multi) {
              if (currentSel.has(item.route)) currentSel.delete(item.route);
              else currentSel.add(item.route);
              onSelect?.([...currentSel], item.route);
              render();
              search.focus();
            } else {
              onSelect?.(item.route);
              close();
              anchor?.focus();
            }
          };
          list.append(row);
          visibleItems.push({route: item.route, el: row});
        }
      }
      visibleItems.push({route: '', el: refreshBtn, isFooter: true}, {route: '', el: editBtn, isFooter: true});
      if (focusIndex >= visibleItems.length) focusIndex = Math.max(0, visibleItems.length - 1);
      syncFocus();
    }

    function syncFocus() {
      visibleItems.forEach((entry, idx) => {
        entry.el.classList.toggle('is-focused', idx === focusIndex);
        if (idx === focusIndex) entry.el.scrollIntoView?.({block: 'nearest'});
      });
    }

    search.oninput = () => { focusIndex = 0; render(); };
    search.onkeydown = event => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        if (visibleItems.length) { focusIndex = (focusIndex + 1) % visibleItems.length; syncFocus(); }
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        if (visibleItems.length) { focusIndex = (focusIndex - 1 + visibleItems.length) % visibleItems.length; syncFocus(); }
      } else if (event.key === 'Enter') {
        event.preventDefault();
        if (visibleItems[focusIndex]) visibleItems[focusIndex].el.click();
      } else if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close();
        anchor?.focus();
      }
    };

    const onOutside = ev => {
      if (!pop.contains(ev.target) && ev.target !== anchor && !anchor?.contains(ev.target)) close();
    };
    const onResize = () => position();
    document.addEventListener('pointerdown', onOutside, true);
    window.addEventListener('resize', onResize);
    activeCleanup = () => {
      document.removeEventListener('pointerdown', onOutside, true);
      window.removeEventListener('resize', onResize);
    };

    render();
    search.focus();
    return {close};
  }

  window.weaverModelPicker = {open, close, classifyRoute, getFavorites, toggleFavorite};
})();
