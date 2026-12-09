(() => {
  const panel = document.getElementById('chatgpt-plan');
  const status = panel.querySelector('[role=status]');
  const picker = document.getElementById('chatgpt-profile');
  const buttons = [...panel.querySelectorAll('[data-action]')];
  let busy = false;
  let lastData = null;
  function maskLabel(label, {unmask = false} = {}) {
    const mask = document.getElementById('provider-mask-accounts');
    if (unmask || (mask && !mask.checked)) return String(label || '');
    return String(label || '').replace(/([a-zA-Z0-9._%+-])([a-zA-Z0-9._%+-]*)@([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})/g, '$1***@$3');
  }
  function getAlias(profileId) {
    if (!profileId || typeof preferences === 'undefined') return '';
    const map = preferences.chatgptAliases;
    if (!map || typeof map !== 'object') return '';
    return String(map[profileId] || '').trim().slice(0, 20);
  }
  function setAlias(profileId, value) {
    if (!profileId || typeof preferences === 'undefined') return;
    const clean = String(value || '').trim().slice(0, 20);
    const next = Object.assign({}, (preferences.chatgptAliases && typeof preferences.chatgptAliases === 'object') ? preferences.chatgptAliases : {});
    if (clean) next[profileId] = clean;
    else delete next[profileId];
    preferences.chatgptAliases = next;
    if (typeof changed === 'function') changed();
    if (typeof savePreferences === 'function') void savePreferences();
    if (lastData) showProfiles(lastData);
    window.providerSettings?.refresh?.().catch(() => {});
  }
  function formatLabel(profileId, rawLabel, opts = {}) {
    const masked = maskLabel(rawLabel, opts);
    const alias = getAlias(profileId);
    if (alias && masked) return `${alias} · ${masked}`;
    return alias || masked;
  }
  function getProfile(profileId) {
    if (!lastData?.profiles) return null;
    if (profileId) {
      const exact = lastData.profiles.find(p => p.id === profileId);
      if (exact) return exact;
    }
    return lastData.profiles.find(p => p.id === lastData.active) || lastData.profiles[0] || null;
  }
  function formatRouteAccount(profileId, opts = {}) {
    const prof = getProfile(profileId);
    if (prof) return formatLabel(prof.id, prof.label, opts);
    const alias = getAlias(profileId);
    return alias || '';
  }
  function showProfiles(data) {
    lastData = data;
    picker.replaceChildren(...data.profiles.map(profile => {
      const option = new Option(formatLabel(profile.id, profile.label) + (profile.pending ? ' · 等待登录' : ''), profile.id);
      option.dataset.pending = String(profile.pending);
      return option;
    }));
    if (data.active) picker.value = data.active;
    const listEl = document.getElementById('chatgpt-account-list');
    if (listEl) {
      listEl.replaceChildren(...data.profiles.map(profile => {
        const row = document.createElement('div');
        row.className = 'chatgpt-account-row';
        row.dataset.profileId = profile.id;
        const main = document.createElement('div');
        main.className = 'chatgpt-account-main';
        const title = document.createElement('strong');
        title.textContent = formatLabel(profile.id, profile.label) + (profile.pending ? ' · 等待登录' : '');
        main.append(title);
        if (profile.plan) {
          const planBadge = document.createElement('span');
          planBadge.className = 'supplier-billing';
          planBadge.textContent = profile.plan;
          main.append(planBadge);
        }
        const aliasInput = document.createElement('input');
        aliasInput.type = 'text';
        aliasInput.className = 'chatgpt-alias-input';
        aliasInput.maxLength = 20;
        aliasInput.value = getAlias(profile.id);
        aliasInput.placeholder = '别名（如：工作号）';
        aliasInput.setAttribute('aria-label', `账户别名 ${profile.id}`);
        aliasInput.onchange = () => setAlias(profile.id, aliasInput.value);
        aliasInput.onkeydown = e => {
          if (e.key === 'Enter') { e.preventDefault(); setAlias(profile.id, aliasInput.value); }
        };
        main.append(aliasInput);
        const actions = document.createElement('div');
        actions.className = 'chatgpt-account-actions';
        if (profile.id === data.active) {
          const activeBadge = document.createElement('span');
          activeBadge.className = 'supplier-billing';
          activeBadge.textContent = '当前首选';
          actions.append(activeBadge);
        } else if (!profile.pending) {
          const preferBtn = document.createElement('button');
          preferBtn.type = 'button';
          preferBtn.textContent = '设为首选';
          preferBtn.onclick = () => { picker.value = profile.id; run('select'); };
          actions.append(preferBtn);
        }
        if (!profile.pending && data.status === 'connected') {
          const discBtn = document.createElement('button');
          discBtn.type = 'button';
          discBtn.textContent = '断开';
          discBtn.onclick = () => { picker.value = profile.id; run('disconnect'); };
          actions.append(discBtn);
        }
        row.append(main, actions);
        return row;
      }));
    }
    buttons.find(b => b.dataset.action === 'disconnect').hidden = data.status !== 'connected';
    buttons.find(b => b.dataset.action === 'models').hidden = !data.sharing;
  }
  document.getElementById('provider-mask-accounts')?.addEventListener('change', () => {
    if (lastData) showProfiles(lastData);
  });
  async function run(action) {
    if (busy) return;
    busy = true;
    picker.disabled = true;
    buttons.forEach(b => { b.disabled = true; });
    status.textContent = ['signin', 'add'].includes(action) ? '请在系统浏览器中完成授权。' : '正在读取连接状态…';
    try {
      const useSelection = ['signin', 'select'].includes(action) && picker.value;
      const data = await json('/api/chatgpt/' + action, useSelection ? {profile: picker.value} : {});
      showProfiles(data);
      status.textContent = data.error || (data.sharing ? `已连接，可用套餐模型 ${data.models.length} 个。` :
        data.status === 'connected' ? '已登录。请重新授权以允许使用套餐。' : '尚未连接。');
      if (action !== 'status') await providerSettings.refresh();
    } catch (error) {
      status.textContent = error.message;
      // Discovery may fail after consent succeeds. Allow recovery without another login.
      if (['signin', 'add', 'select', 'disconnect'].includes(action)) {
        try {
          const current = await json('/api/chatgpt/status', {});
          showProfiles(current);
          await providerSettings.refresh();
        } catch { /* Keep the original error visible. */ }
      }
    } finally { busy = false; picker.disabled = false; buttons.forEach(b => { b.disabled = false; }); }
  }
  buttons.forEach(b => { b.onclick = () => run(b.dataset.action); });
  picker.onchange = () => {
    if (picker.selectedOptions[0]?.dataset.pending === 'true') {
      status.textContent = '请点击 Continue with ChatGPT 完成此注册。';
      buttons.filter(b => ['disconnect', 'models'].includes(b.dataset.action)).forEach(b => { b.hidden = true; });
    } else run('select');
  };
  window.chatgptPlan = {
    load: () => run('status'),
    currentLabel: () => lastData?.profiles?.find(p => p.id === lastData.active)?.label || '',
    currentDisplayLabel: (opts = {}) => formatRouteAccount(lastData?.active, opts),
    formatRouteAccount,
    formatLabel,
    getAlias,
    setAlias,
  };
})();
