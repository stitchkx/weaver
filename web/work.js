'use strict';
(() => {
  const work = (path, body) => json(`/api/work/${path}`, body);
  const uiText = text => window.weaverI18n.t(text);
  const labels = {queued:'排队中', running:'进行中', completed:'已完成', partial:'部分完成', failed:'失败', cancelling:'正在取消', cancelled:'已取消', interrupted:'上次退出时中断'};
  const READ_ONLY = 'read_only', CONFIRM_WRITE = 'confirm_write';
  let workspace = null, job = null, routes = [], catalogUnavailable = false;
  let permission = CONFIRM_WRITE, defaultProjectId = null, browserPreview = false;
  let busy = false, timer, pollVersion = 0, previewVersion = 0;
  let lastSubmission = null;
  const files = new Set(), participants = new Set(), picks = new Map();
  const visible = () => !$('work-view').hidden;
  const active = () => ['running','cancelling'].includes(job?.status);
  const questionPending = () => Boolean(job?.decision?.questions.length) && !active();
  const savedDefault = () => defaultProjectId && (!workspace || workspace.project_id === defaultProjectId);
  const message = text => { $('work-message').textContent = text; };
  const defaultContextHint = () => uiText('Enter 发送 · Shift + Enter 换行');
  const phaseLabel = phase => ({proposal:'提案', review:'互审', discussion:'成员讨论', synthesis:'共同结论'})[phase] || phase;
  const narrow = matchMedia('(max-width:720px)');
  const threadId = record => record?.thread_id || record?.id;
  const pathKey = path => path.toLowerCase();
  const pendingChangeSelector = '#work-changes [data-pending-write], #work-turns [data-prior-write]';
  let projects = [], composing = false;
  const collapsedProjects = new Set();
  const modeSwitch = document.querySelector('.weaver-modes');
  const chatHeader = modeSwitch.parentElement;
  function sidebar(open, target) {
    const expanded = narrow.matches && open;
    $('work-view').classList.toggle('work-sidebar-open',expanded);
    $('work-sidebar-toggle').setAttribute('aria-expanded',String(!narrow.matches || expanded));
    if (target) {
      if (target.tagName === 'DETAILS') { target.open = true; target = target.querySelector('summary'); }
      target.focus();
    }
  }
  function sizeDraft() {
    const input = $('work-task');
    input.style.height = 'auto';
    input.style.height = `${input.scrollHeight + 2}px`;
  }
  function threadRow(project, thread, pinnedSection = false) {
    const row = element('div',undefined,'work-thread-row');
    const currentProject = project.id === workspace?.project_id;
    const title = element('button',thread.title,'work-thread-title');
    title.type = 'button'; title.title = pinnedSection ? `${project.name} · ${thread.title}` : thread.title;
    if (currentProject && thread.id === threadId(job)) title.setAttribute('aria-current','page');
    title.onclick = () => openProject(project,thread);
    row.append(title);
    if (currentProject) {
      const pin = element('button',thread.pinned ? '★' : '☆','work-pin');
      pin.type = 'button'; pin.title = thread.pinned ? '取消置顶' : '置顶对话';
      pin.setAttribute('aria-label',`${pin.title}：${thread.title}`);
      pin.onclick = () => action(async () => {
        await work('pin',{workspace_id:workspace.id,thread_id:thread.id,pinned:!thread.pinned});
        await refreshProjects();
      });
      row.append(pin);
    }
    return row;
  }
  function showProjects() {
    const pins = [];
    const options = [];
    const groups = projects.map(project => {
      const current = project.id === workspace?.project_id;
      const expanded = !collapsedProjects.has(project.id);
      const group = element('section',undefined,'work-project-group');
      const button = element('button',undefined,'work-project-item');
      button.append(element('span',expanded ? '▾' : '▸','work-project-arrow'),element('span',project.name,'work-project-name'));
      button.type = 'button'; button.title = project.name;
      button.setAttribute('aria-expanded',String(expanded));
      if (current) button.setAttribute('aria-current','true');
      button.onclick = () => {
        if (!current) { collapsedProjects.delete(project.id); openProject(project); }
        else {
          const open = list.hidden;
          if (open) collapsedProjects.delete(project.id); else collapsedProjects.add(project.id);
          list.hidden = !open; button.setAttribute('aria-expanded',String(open));
          button.firstElementChild.textContent = open ? '▾' : '▸';
        }
      };
      const list = element('div',undefined,'work-project-threads');
      if (current) list.id = 'work-threads';
      list.hidden = !expanded;
      for (const thread of project.threads) {
        list.append(threadRow(project,thread));
        if (thread.pinned) pins.push(threadRow(project,thread,true));
      }
      if (!project.threads.length) list.append(element('p',uiText('暂无工作对话')));
      group.append(button,list);
      const option = element('button',project.id === defaultProjectId ? `${project.name} · ${uiText('默认')}` : project.name,'work-project-option');
      option.type = 'button'; option.onclick = () => openProject(project);
      if (current) option.setAttribute('aria-current','true');
      options.push(option);
      return group;
    });
    $('work-projects').replaceChildren(...groups);
    if (!groups.length) $('work-projects').append(element('p',uiText('还没有项目。点击 ＋ 添加目录。'),'work-no-projects'));
    $('work-pinned').replaceChildren(...pins); $('work-pinned-section').hidden = !pins.length;
    $('work-project-options').replaceChildren(...options);
  }
  async function refreshProjects() {
    const result = await work('projects');
    projects = result.projects; defaultProjectId = result.default_project_id ?? null;
    showProjects(); controls();
  }
  function closeWorkMenus() {
    for (const menu of $('work-view').querySelectorAll('[popover]:popover-open')) menu.hidePopover();
  }
  function openProject(project, thread) {
    closeWorkMenus();
    void action(async () => {
      const changed = project.id !== workspace?.project_id;
      if (changed) showWorkspace(await work('project',{project_id:project.id}));
      if (thread && thread.id !== threadId(job)) {
        switchThread(await work('open',{workspace_id:workspace.id,thread_id:thread.id}));
      }
      await refreshProjects();
      sidebar(false,$('work-task'));
      if (changed) await listFiles();
    });
  }
  function switchThread(status) {
    $('work-task').value = ''; files.clear(); lastSubmission = null; ++previewVersion;
    $('work-preview').hidden = true;
    for (const input of $('work-files').querySelectorAll('input')) input.checked = false;
    showWorkspace(status); sidebar(false,$('work-task')); sizeDraft();
  }
  function controls() {
    $('work-pick').disabled = browserPreview || busy || active();
    $('work-weather-open').hidden = browserPreview;
    $('work-new').disabled = busy || active() || !workspace;
    const defaultButton = $('work-default-project');
    if (defaultButton) {
      defaultButton.hidden = browserPreview || !workspace && !defaultProjectId;
      defaultButton.disabled = busy || active();
      defaultButton.textContent = uiText(savedDefault() ? '取消默认项目' : '设为默认项目');
    }
    for (const button of $('work-view').querySelectorAll('#work-projects button, #work-project-options button, #work-pinned button, #work-folder, #work-browse')) button.disabled = busy || active();
    $('work-run').hidden = active();
    $('work-attach').textContent = files.size ? `${uiText('＋ 参考文件')} · ${files.size}` : uiText('＋ 参考文件');
    const selected = [...participants];
    const members = $('work-members');
    members.textContent = selected.map(route => route.split('/').at(-1)).join(' · ') || uiText('选择模型');
    members.title = selected.length ? selected.map(routeLabel).join('\n') : '选择参与模型';
    $('work-browse').disabled ||= browserPreview;
    const staged = document.querySelector(pendingChangeSelector);
    const permissionLocked = active() || questionPending();
    const currentPermission = browserPreview ? READ_ONLY : permissionLocked ? job.permission ?? CONFIRM_WRITE : permission;
    const approval = $('work-approval');
    approval.textContent = uiText(currentPermission === READ_ONLY ? '只读' : staged ? '待确认写入' : '确认写入');
    approval.title = currentPermission === READ_ONLY && staged ? '只读 · 有待确认改动' : approval.textContent;
    for (const [id, choice] of [['work-permission-read-only',READ_ONLY],['work-permission-confirm',CONFIRM_WRITE]]) {
      const button = $(id);
      if (button) {
        button.disabled = busy || permissionLocked || browserPreview && choice === CONFIRM_WRITE;
        button.setAttribute('aria-pressed',String(choice === currentPermission));
      }
    }
    $('work-see-changes').hidden = !staged;
    $('work-empty-title').textContent = workspace ? window.weaverI18n.t('在「{project}」中开始工作',{project:workspace.name}) : uiText('选择项目，开始工作');
    $('work-get-started').textContent = uiText(workspace ? '选择成员' : '选择工作目录');
    $('work-get-started').hidden = browserPreview && !workspace || !!workspace && participants.size > 0;
    $('work-get-started').disabled = busy;
    $('work-empty-hint').textContent = workspace ? (participants.size ? '描述你想完成的工作，按 Enter 发送。' : '选择参与成员后，即可发送第一条消息。') : uiText(browserPreview ? '使用 --workspace 启动织雀以选择一个只读目录。' : '选择工作目录，和成员一起处理文件。');
    const answering = questionPending();
    const composer = $('work-task'), send = $('work-run');
    const sendLabel = uiText(answering ? '发送回答并继续任务' : '发送工作消息');
    const answer = composer.value.trim();
    composer.placeholder = uiText(answering ? '回答成员的问题…' : '描述任务，或继续追问…');
    send.title = sendLabel; send.setAttribute('aria-label',sendLabel);
    send.disabled = busy || active() || !workspace || !answer || (answering ? answer.length > 2000 : !participants.size);
    $('work-file-list-option').hidden = !workspace || answering;
    const includeList = $('work-include-file-list');
    includeList.disabled = busy || active();
    $('work-context-hint').textContent = answering ? (answer.length > 2000 ? '回答最多 2000 字。' : '回答会接着当前任务处理。讨论轮数和预计调用次数见上方。') :
      (workspace && includeList.checked ? `${uiText('附目录清单')} · ${defaultContextHint()}` : defaultContextHint());
    for (const id of ['work-discuss-go','work-discuss-stop']) {
      const button = $(id);
      if (button) button.disabled = busy || active();
    }
    $('work-stop').hidden = !active();
    $('work-stop').disabled = busy || job?.status === 'cancelling';
    $('work-review').hidden = !job || job.restored || job.decision || job.directions?.length || !['completed','partial'].includes(job.status) || job.reviewed || job.changes.some(c => c.applied) || job.calls.filter(c => c.phase === 'proposal' && c.status === 'completed').length < 2;
    $('work-review').disabled = busy;
    $('work-apply').hidden = job?.permission === READ_ONLY || !job?.changes.length;
    $('work-apply').disabled = busy || active() || !picks.size;
    for (const button of $('work-turns').querySelectorAll('[data-prior-write]')) {
      button.disabled = busy || active();
    }
    for (const [id,set,max] of [['work-files',files,12],['work-routes',participants,3]]) {
      for (const input of $(id).querySelectorAll('input')) input.disabled = busy || (!input.checked && set.size >= max);
    }
    document.dispatchEvent(new CustomEvent('work:file-selection',{detail:{selected:new Set(files), busy}}));
  }
  function checkbox(text, checked, change) {
    const label = element('label', undefined, 'work-choice');
    const input = element('input'); input.type = 'checkbox'; input.value = text; input.checked = checked;
    input.onchange = () => change(input.checked);
    label.append(input,element('span',text)); return label;
  }
  function toggleSet(set,key,checked) { if (checked) set.add(key); else set.delete(key); controls(); }
  function showRoutes() {
    $('work-routes').replaceChildren(...routes.map(route => {
      const label = checkbox(routeLabel(route), participants.has(route), on => toggleSet(participants,route,on));
      label.querySelector('input').value = route;
      return label;
    }));
    if (!routes.length) {
      const settings = element('button','配置模型供应商'); settings.type = 'button';
      settings.onclick = () => openSettings('providers');
      $('work-routes').append(catalogUnavailable ? '模型列表暂时无法加载。' : '暂无可用模型。',settings);
      if (catalogUnavailable) {
        const retry = element('button','重试加载模型'); retry.type = 'button';
        retry.onclick = () => action(sync);
        $('work-routes').append(retry);
      }
    }
  }
  async function preview(path, line) {
    if (!workspace) return;
    const version = ++previewVersion;
    try {
      const params = new URLSearchParams({path, workspace_id:workspace.id});
      const value = await work(`read?${params}`);
      if (version !== previewVersion) return;
      $('work-preview-title').textContent = path;
      const text = $('work-preview-text');
      text.textContent = value.text;
      $('work-preview').hidden = false; $('work-preview').open = true;
      text.scrollTop = 0;
      if (line) {
        const chunks = value.text.split(/(\r\n|[\n\r\u000b\u000c\u001c-\u001e\u0085\u2028\u2029])/);
        const index = (line - 1) * 2;
        if (chunks[index]?.length) {
          const mark = element('mark',chunks[index]);
          text.replaceChildren(chunks.slice(0,index).join(''),mark,chunks.slice(index+1).join(''));
          mark.scrollIntoView({block:'nearest'});
        }
        $('work-preview-title').focus({preventScroll:true});
      }
    } catch (error) { if (version === previewVersion) message(error.message); }
  }
  document.addEventListener('work:search-file', ({detail}) => {
    if (detail.workspaceId !== workspace?.id || busy) return;
    if (detail.line) {
      void preview(detail.path, detail.line);
      return;
    }
    const find = () => Array.from($('work-files').querySelectorAll('input')).find(input => input.value === detail.path);
    const input = find();
    if (input) {
      if (!input.disabled) input.click();
    } else {
      void action(async () => {
        await listFiles();
        const refreshed = find();
        if (!refreshed) throw Error('文件已移动或暂时无法读取。');
        if (files.size < 12) {
          refreshed.checked = true;
          toggleSet(files,detail.path,true);
        }
      });
    }
  });
  async function listFiles() {
    const paths = workspace ? (await work('files')).files : [];
    for (const file of files) if (!paths.includes(file)) files.delete(file);
    $('work-files').replaceChildren(...paths.map(path => {
      const row = element('div',undefined,'work-file-row');
      const button = element('button','预览'); button.type = 'button'; button.setAttribute('aria-label',`预览 ${path}`);
      button.onclick = () => preview(path);
      row.append(checkbox(path,files.has(path),on => toggleSet(files,path,on)),button); return row;
    }));
    if (!paths.length) $('work-files').textContent = workspace ? '目录中没有支持的文件。' : '先选择工作目录。';
  }
  function showJobModels(record) {
    participants.clear();
    for (const call of record.calls) if (call.phase === 'proposal' && routes.includes(call.model)) participants.add(call.model);
    showRoutes();
  }
  function showWorkspace(status) {
    const previousWorkspace = workspace;
    const changed = status.workspace?.id !== workspace?.id;
    workspace = status.workspace;
    browserPreview = status.browser_preview === true;
    if (browserPreview) permission = READ_ONLY;
    $('work-folder').textContent = workspace?.name || uiText('选择目录…');
    $('work-folder').title = workspace ? `当前项目：${workspace.name}。点击切换。` : '选择本机目录';
    $('work-local-search').hidden = !workspace;
    if (changed) {
      files.clear(); picks.clear(); lastSubmission = null; ++previewVersion;
      if (previousWorkspace) $('work-task').value = '';
      sizeDraft(); $('work-files').replaceChildren(); $('work-preview').hidden = true; $('work-preview-text').textContent = '';
      document.dispatchEvent(new Event('work:workspace-change'));
    }
    if (status.job && (changed || threadId(status.job) !== threadId(job))) showJobModels(status.job);
    showJob(status.job);
    if (workspace?.warning) message(workspace.warning);
  }
  function changedLines(before, after) {
    const split = text => text?.match(/[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$/g) || [];
    const old = split(before), revised = split(after);
    let first = 0, endOld = old.length, endNew = revised.length;
    while (first < endOld && first < endNew && old[first] === revised[first]) first++;
    while (endOld > first && endNew > first && old[endOld-1] === revised[endNew-1]) { endOld--; endNew--; }
    const height = endOld - first + 1, width = endNew - first + 1;
    if (height * width > 250000) return null;

    // The longest common subsequence keeps matching lines aligned across insertions and deletions.
    const lengths = new Uint16Array(height * width);
    for (let i = height-2; i >= 0; i--) {
      for (let j = width-2; j >= 0; j--) {
        const at = i * width + j;
        lengths[at] = old[first+i] === revised[first+j] ? lengths[at+width+1] + 1 : Math.max(lengths[at+width],lengths[at+1]);
      }
    }
    const rows = [];
    let i = first, j = first;
    while (i < endOld || j < endNew) {
      const at = (i-first) * width + j-first;
      if (i < endOld && j < endNew && old[i] === revised[j]) { i++; j++; continue; }
      if (i < endOld && (j === endNew || lengths[at+width] >= lengths[at+1])) {
        rows.push({kind:'removed', number:i+1, text:old[i++]});
      } else {
        rows.push({kind:'added', number:j+1, text:revised[j++]});
      }
      if (rows.length > 240) break;
    }
    return rows;
  }
  function renderChangedLines(host, change) {
    const rows = changedLines(change.original,change.text);
    if (rows === null) {
      host.append(element('p','改动范围较大，请展开完整文件对照。'));
      return;
    }
    if (!rows.length) {
      host.append(element('p',change.original === null ? '新建空文件。' : '没有逐行改动。'));
      return;
    }
    const list = element('ul',undefined,'work-line-diff');
    list.setAttribute('aria-label','逐行差异');
    for (const {kind,number,text} of rows.slice(0,240)) {
      const added = kind === 'added';
      const row = element('li',undefined,`work-line-${kind}`);
      const label = element('span',`${added ? '+' : '−'} ${number}`,'work-line-number');
      label.setAttribute('aria-label',`${added ? '新增' : '删除'}第 ${number} 行`);
      const ending = text.endsWith('\r\n') ? 'CRLF' : text.endsWith('\n') ? 'LF' : text.endsWith('\r') ? 'CR' : '无末尾换行';
      row.append(label,element('code',text.replace(/(?:\r\n|\r|\n)$/,'')),element('small',ending)); list.append(row);
    }
    host.append(list);
    if (rows.length > 240) host.append(element('p','只显示前 240 条逐行改动，完整内容见下方。'));
  }
  function appendDiff(parent, change) {
    const summary = element('div');
    const full = element('details'); full.append(element('summary','完整原文与提案'));
    const diff = element('div',undefined,'work-diff');
    for (const [title,text] of [['原文',change.original ?? '（新建文件）'],['提案',change.text]]) {
      const side = element('div'); side.append(element('strong',title),element('pre',text)); diff.append(side);
    }
    full.append(diff); parent.append(summary,full);
    function show() {
      if (!parent.open) return;
      parent.removeEventListener('toggle',show);
      renderChangedLines(summary,change);
    }
    parent.addEventListener('toggle',show);
  }
  function changesView() {
    const groups = new Map();
    for (const c of job.permission === READ_ONLY ? [] : job.changes) {
      const key = pathKey(c.path);
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(c);
    }
    const host = $('work-changes'); host.replaceChildren();
    if (!groups.size && job.permission !== READ_ONLY) host.textContent = active() ? '等待成员提交改动。' : '没有待写入的改动。';
    for (const choices of groups.values()) {
      const path = choices[0].path;
      const group = element('section',undefined,'work-change'); group.append(element('h3',path));
      const written = choices.find(c => c.applied);
      group.toggleAttribute('data-pending-write',!written);
      if (written || !choices.some(c => c.id === picks.get(path))) picks.delete(path);
      if (written) group.append(element('p',`已写入 ${workspace.name} / ${path}`));
      else if (choices.some(c => c.conflict)) group.append(element('p','内容冲突，请核对差异并选择一个版本。'));
      const options = [];
      for (const c of choices) {
        const label = checkbox(`${phaseLabel(c.phase)} · ${routeLabel(c.model)}${c.applied ? ' · 已写入' : ''}`,picks.get(path) === c.id,on => {
          if (on) picks.set(path,c.id); else picks.delete(path);
          for (const [input,id] of options) input.checked = picks.get(path) === id;
          controls();
        });
        const input = label.querySelector('input'); input.value = c.id; input.disabled = !!written || active() || busy; options.push([input,c.id]);
        const details = element('details'); details.append(element('summary','查看文件改动'));
        appendDiff(details,c); group.append(label,details);
      }
      host.append(group);
    }
  }
  function agentReply(call) {
    const reply = element('article',undefined,'work-call');
    const author = element('div',undefined,'work-byline');
    const round = call.phase === 'discussion' && call.round ? ` · 第 ${call.round} 轮` : '';
    const status = labels[call.status] || call.status;
    author.append(element('strong',routeLabel(call.model)),element('span',`${phaseLabel(call.phase)}${round} · ${status}`,'work-meta'));
    reply.append(author);
    if (call.error || call.summary) {
      const answer = element('div',undefined,'work-answer');
      answer.append(call.error || window.roundtableMarkdown.render(call.summary)); reply.append(answer);
    }
    if (call.usage) reply.append(element('small',`输入 ${call.usage.input} · 输出 ${call.usage.output} tokens${call.usage.estimated ? '（估算）' : ''}`,'work-meta'));
    return reply;
  }
  function appendExchanges(round, turn) {
    const directions = [...(turn.directions || [])];
    const single = turn.calls.filter(call => call.phase === 'proposal' && call.status === 'completed').length === 1;
    const directionBubble = decision => element('p',`用户 · ${single ? '回答并继续' : decision.rounds ? `再讨论 ${decision.rounds} 轮` : '现在汇总'}${decision.text ? `\n${decision.text}` : ''}`,'work-user');
    let previousRound;
    for (const call of turn.calls || []) {
      const next = directions[0];
      const beginsRound = call.phase === 'discussion' && previousRound !== call.round;
      if (next && ((beginsRound && call.round > next.after_round) || call.phase === 'synthesis')) round.append(directionBubble(directions.shift()));
      if (call.phase === 'discussion') previousRound = call.round;
      if (call.phase !== 'synthesis' || call.status !== 'completed' || !turn.conclusion) round.append(agentReply(call));
      if (call.question && !turn.decision?.questions.some(q => q.model === call.model && q.text === call.question)) {
        round.append(element('p',call.question,'work-answer'));
      }
    }
    for (const decision of directions) round.append(directionBubble(decision));
  }
  function priorTurn(turn) {
    const round = element('article'); round.setAttribute('aria-label','之前的轮次');
    const prompt = element('p',turn.task,'work-user'); prompt.setAttribute('aria-label','用户消息');
    round.append(prompt); appendExchanges(round, turn);
    if (turn.conclusion) {
      const single = turn.calls.filter(call => call.phase === 'proposal' && call.status === 'completed').length === 1;
      round.append(agentReply({model:turn.conclusion.model,phase:single ? '任务结果' : 'synthesis',status:'completed',summary:turn.conclusion.text}));
    }
    const writtenPaths = new Set((turn.changes || []).filter(change => change.applied).map(change => pathKey(change.path)));
    for (const change of turn.changes || []) {
      const details = element('details',undefined,'work-change');
      details.dataset.priorChange = change.id;
      const written = writtenPaths.has(pathKey(change.path));
      const status = change.applied ? '已写入' : written ? '已选其他版本' : '未写入';
      details.append(element('summary',`${change.path} · ${phaseLabel(change.phase)} · ${routeLabel(change.model)} · ${status}`));
      appendDiff(details,change);
      if (!written && turn.permission !== READ_ONLY) {
        const button = element('button','写入此版本','work-primary'); button.type = 'button';
        button.dataset.priorWrite = '';
        button.onclick = () => applySelected(turn.id,[change.id]);
        details.append(button);
      }
      round.append(details);
    }
    return round;
  }
  function showJob(next) {
    const prior = job, changed = prior?.id !== next?.id;
    const scroll = $('work-scroll');
    const follow = changed || scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 48;
    if (changed) picks.clear();
    job = next; $('work-results').hidden = !job; $('work-empty').hidden = !!job;
    $('work-title').textContent = job?.turns?.[0]?.task || job?.task || uiText('新工作对话');
    if (job) {
      if (changed || JSON.stringify(prior?.turns) !== JSON.stringify(job.turns)) {
        const opened = new Set(Array.from($('work-turns').querySelectorAll('[data-prior-change][open]'), panel => panel.dataset.priorChange));
        $('work-turns').replaceChildren(...(job.turns || []).map(priorTurn));
        for (const panel of $('work-turns').querySelectorAll('[data-prior-change]')) panel.open = opened.has(panel.dataset.priorChange);
      }
      $('work-job-task').textContent = job.task;
      $('work-progress').textContent = `${job.restored ? '已恢复对话 · ' : ''}${phaseLabel(job.phase)} · ${labels[job.status] || job.status}${job.persisted === false ? ' · 仅本次可用' : ''}`;
      if (changed || prior?.decision?.id !== job.decision?.id || Boolean(prior?.conclusion) !== Boolean(job.conclusion) || JSON.stringify(prior?.calls) !== JSON.stringify(job.calls)) {
        $('work-agents').replaceChildren(); appendExchanges($('work-agents'), job);
      }
      if (changed || prior?.status !== job.status || JSON.stringify(prior?.changes) !== JSON.stringify(job.changes)) changesView();
    } else {
      for (const id of ['work-turns','work-agents','work-changes']) $(id).replaceChildren();
      $('work-progress').textContent = ''; $('work-job-task').textContent = '';
    }
    document.dispatchEvent(new CustomEvent('work:job',{detail:job}));
    controls();
    if (follow && job) scroll.scrollTop = scroll.scrollHeight;
  }
  function submitDiscussion(direction, draft) {
    const rounds = $('work-rounds');
    if (!job?.decision || !rounds) return;
    const body = {rounds:Number(rounds.value),direction:direction.trim(),decision_id:job.decision.id};
    void action(async () => {
      const next = await work(`jobs/${encodeURIComponent(job.id)}/discuss`,body);
      if (draft !== undefined && $('work-task').value === draft) $('work-task').value = '';
      sizeDraft(); showJob(next);
      if (draft !== undefined) $('work-task').focus();
    });
  }
  document.addEventListener('work:discussion-submit',event => submitDiscussion(event.detail));
  document.addEventListener('work:discussion-stop',() => {
    if (job?.decision) void action(async () => showJob(await work(`jobs/${encodeURIComponent(job.id)}/cancel`,{})));
  });
  function stopPoll() { ++pollVersion; clearTimeout(timer); }
  function poll() {
    stopPoll(); if (!visible() || !active() || busy) return;
    const version = pollVersion;
    timer = setTimeout(async () => {
      try {
        const next = await work(`jobs/${encodeURIComponent(job.id)}`);
        if (version === pollVersion) showJob(next);
      } catch (error) { if (version === pollVersion) { message(error.message); $('work-refresh').hidden = false; return; } }
      if (version === pollVersion) poll();
    },700);
  }
  async function action(fn) {
    if (busy) return;
    busy = true; stopPoll(); controls(); message(''); $('work-refresh').hidden = true;
    try { await fn(); }
    catch (error) { message(error.message); $('work-refresh').hidden = false; }
    finally {
      busy = false;
      for (const input of $('work-changes').querySelectorAll('input')) {
        input.disabled = active() || !input.closest('[data-pending-write]');
      }
      controls(); poll();
    }
  }
  async function sync() {
    const previousWorkspace = workspace?.id, previousThread = threadId(job);
    const local = async () => {
      showWorkspace(await work('status'));
      await refreshProjects();
      if (!workspace && defaultProjectId) {
        showWorkspace(await work('project',{project_id:defaultProjectId,restore:true}));
        showProjects();
      }
      await listFiles();
    };
    const [navigation, catalog] = await Promise.allSettled([local(),json('/api/models')]);
    const wasUnavailable = catalogUnavailable;
    catalogUnavailable = catalog.status === 'rejected';
    routes = catalogUnavailable ? [] : catalog.value.models;
    for (const route of participants) if (!routes.includes(route)) participants.delete(route);
    if (job && (wasUnavailable || workspace?.id !== previousWorkspace || threadId(job) !== previousThread)) showJobModels(job);
    else showRoutes();
    if (navigation.status === 'rejected') throw navigation.reason;
  }
  function placeModeSwitch() {
    if (visible() && !narrow.matches) $('work-mode-switch').append(modeSwitch);
    else chatHeader.prepend(modeSwitch);
  }
  function mode(on) {
    document.body.classList.toggle('work-mode',on); $('work-view').hidden = !on;
    placeModeSwitch(); closeWorkMenus();
    $('mode-chat').setAttribute('aria-pressed',String(!on)); $('mode-work').setAttribute('aria-pressed',String(on));
    if (on) { drawer(false); sidebar(false); sizeDraft(); void action(sync); } else stopPoll();
  }
  $('mode-chat').onclick = () => mode(false); $('mode-work').onclick = () => mode(true);
  $('work-sidebar-toggle').onclick = () => sidebar(true,$('work-close-sidebar'));
  $('work-close-sidebar').onclick = () => sidebar(false,$('work-sidebar-toggle'));
  narrow.addEventListener('change',() => { placeModeSwitch(); sidebar(false); });
  $('work-view').addEventListener('keydown',event => {
    if (event.key === 'Escape' && $('work-view').classList.contains('work-sidebar-open')) sidebar(false,$('work-sidebar-toggle'));
  });
  $('work-refresh').onclick = () => action(sync);
  $('preferences').addEventListener('close',() => { if (visible()) void action(sync); });
  $('work-pick').onclick = () => action(async () => {
    closeWorkMenus();
    showWorkspace(await work('pick',{})); await Promise.all([listFiles(),refreshProjects()]);
    sidebar(false,$('work-task'));
  });
  $('work-browse').onclick = () => $('work-pick').click();
  $('work-default-project')?.addEventListener('click',() => action(async () => {
    const projectId = savedDefault() ? null : workspace.project_id;
    const result = await work('default-project',{project_id:projectId});
    defaultProjectId = result.default_project_id;
    showProjects();
    message(projectId ? '以后进入工作模式时会打开此项目。' : '已取消默认项目。');
  }));
  $('work-new').onclick = () => action(async () => {
    switchThread(await work('new',{workspace_id:workspace.id})); await refreshProjects();
  });
  $('work-members-panel').addEventListener('toggle',event => {
    if (event.newState === 'open') $('work-routes').querySelector('input:not(:disabled),button')?.focus();
  });
  for (const [id, choice] of [['work-permission-read-only',READ_ONLY],['work-permission-confirm',CONFIRM_WRITE]]) {
    $(id)?.addEventListener('click',() => {
      permission = choice;
      closeWorkMenus(); controls(); $('work-approval').focus();
    });
  }
  $('work-see-changes').onclick = () => {
    closeWorkMenus();
    const current = $('work-changes').querySelector('[data-pending-write] :is(input:not(:disabled),summary)');
    const prior = [...$('work-turns').querySelectorAll('[data-prior-write]')].at(-1)?.closest('details')?.querySelector('summary');
    const target = current || prior;
    target?.scrollIntoView({block:'center'});
    target?.focus({preventScroll:true});
  };
  $('work-get-started').onclick = () => workspace ? $('work-members-panel').showPopover() : $('work-pick').click();
  $('work-include-file-list').onchange = controls;
  window.addEventListener('weaver:languagechange',() => {
    showProjects(); showRoutes(); controls();
    if (!workspace) $('work-folder').textContent = uiText('选择目录…');
    if (!job) $('work-title').textContent = uiText('新工作对话');
  });
  $('work-task').oninput = () => { sizeDraft(); controls(); };
  $('work-task').addEventListener('compositionstart',() => { composing = true; });
  $('work-task').addEventListener('compositionend',() => { composing = false; });
  $('work-task').onkeydown = event => {
    if (event.key !== 'Enter' || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey || event.isComposing || composing || event.keyCode === 229) return;
    event.preventDefault();
    if (!event.repeat && !$('work-run').disabled) $('work-form').requestSubmit();
  };
  $('work-form').onsubmit = event => {
    event.preventDefault(); if ($('work-run').disabled) return;
    const draft = $('work-task').value;
    if (questionPending()) {
      submitDiscussion(draft,draft);
      return;
    }
    void action(async () => {
      const body = {workspace_id:workspace.id,task:draft.trim(),models:[...participants],files:[...files],
                    include_file_list:$('work-include-file-list').checked,permission};
      const signature = JSON.stringify(body);
      if (lastSubmission?.signature !== signature) lastSubmission = {signature,id:crypto.randomUUID()};
      const next = await work('run',{...body,client_id:lastSubmission.id});
      lastSubmission = null;
      if ($('work-task').value === draft) $('work-task').value = '';
      sizeDraft(); showJob(next); $('work-task').focus(); await refreshProjects();
    });
  };
  $('work-stop').onclick = () => action(async () => showJob(await work(`jobs/${encodeURIComponent(job.id)}/cancel`,{})));
  $('work-review').onclick = () => {
    if (confirm('将把各成员的提案交给原参与模型互审。这会再次调用模型并消耗额度。继续？'))
      void action(async () => showJob(await work(`jobs/${encodeURIComponent(job.id)}/review`,{})));
  };
  function applySelected(jobId, selected) {
    const turn = job?.id === jobId ? job : job?.turns?.find(item => item.id === jobId);
    if (busy || active() || !turn || turn.permission === READ_ONLY || !selected.length) return;
    if (!confirm(`确认将 ${selected.length} 项改动写入「${workspace.name}」？`)) return;
    void action(async () => {
      for (const id of selected) showJob(await work('apply',{workspace_id:workspace.id,job_id:jobId,change_id:id}));
      ++previewVersion; $('work-preview').hidden = true;
      await listFiles(); message(`已将 ${selected.length} 项改动写入 ${workspace.name}。`);
    });
  }
  $('work-apply').onclick = () => applySelected(job.id,[...picks.values()]);
})();
