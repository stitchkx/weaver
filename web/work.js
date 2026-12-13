'use strict';
(() => {
  const work = (path, body) => json(`/api/work/${path}`, body);
  const uiText = window.weaverI18n.t;
  window.weaverI18n.addMessages({en:{
    '我的群组': 'My groups',
    '暂无已保存的群组。': 'No saved groups yet.',
    '保存当前选择为群组': 'Save current selection as a group',
    '新建群组': 'New group',
    '编辑群组': 'Edit group',
    '群组名称': 'Group name',
    '添加成员': 'Add member',
    '保存群组': 'Save group',
    '应用 {name}': 'Apply {name}',
    '编辑': 'Edit',
    '{count} 位成员': 'Members: {count}',
    '成员 {number}': 'Member {number}',
    '模型': 'Model',
    '模型不可用：{model}': 'Model unavailable: {model}',
    '上移': 'Move up',
    '下移': 'Move down',
    '移除成员': 'Remove member',
    '设置角色': 'Set role',
    '设置 {model} 的角色': 'Set role for {model}',
    '角色标签': 'Role label',
    '角色提示词': 'Role prompt',
    '角色提示词最多 2000 个字符，且不能含空字符。': 'Role prompts can contain up to 2,000 characters and cannot contain null characters.',
    '群组名称须为 1–80 个字符，且不能含换行或空字符。': 'Enter a group name of 1–80 characters without line breaks or null characters.',
    '角色标签最多 40 个字符，提示词最多 2000 个字符，两者均不能含空字符。': 'Role labels can contain up to 40 characters and prompts up to 2,000. Neither can contain null characters.',
    '无法加载群组。': 'Could not load groups.',
    '无法保存群组。': 'Could not save the group.',
    '无法删除群组。': 'Could not delete the group.',
    '删除群组「{name}」？': 'Delete group “{name}”?',
    '群组中模型 {models} 有多个不同角色，本次只能使用首个角色。': 'These models have conflicting group roles. Only the first role for each will be used: {models}.',
    '已跳过不可用的模型：{models}。': 'Skipped unavailable models: {models}.',
    '可附 {count} 个相对路径': '{count} relative paths available to share',
    '可附 {count} 个相对路径，共 {total} 个（清单已截断）': '{count} of {total} relative paths available to share (list truncated)',
    '目录清单不可用': 'File listing unavailable',
    '长任务或较大的参考文件可能减少可发送的路径数量。': 'Long tasks or large reference files can reduce the number of paths included.',
    '无法保存工作草稿。': 'Could not save the work draft.',
    '无法恢复工作草稿。': 'Could not restore the work draft.',
    '排队中': 'Queued',
    '进行中': 'In progress',
    '已完成': 'Completed',
    '部分完成': 'Partially completed',
    '失败': 'Failed',
    '正在取消': 'Cancelling',
    '已取消': 'Cancelled',
    '上次退出时中断': 'Interrupted when the app last closed',
    '提案': 'Proposal',
    '互审': 'Peer review',
    '成员讨论': 'Discussion',
    '共同结论': 'Shared conclusion',
    '任务结果': 'Task result',
    '取消置顶': 'Unpin conversation',
    '置顶对话': 'Pin conversation',
    '置顶': 'Pin',
    '归档': 'Archive',
    '取消归档': 'Unarchive',
    '删除': 'Delete',
    '更多操作：{title}': 'More actions: {title}',
    '删除本机工作对话「{title}」？此操作无法撤销，但不会删除项目目录中的任何文件（包括已写入的交付文件）。': 'Delete local work conversation “{title}”? This cannot be undone, and will not delete any files in your project folder (including applied deliverables).',
    '已归档「{title}」。': 'Archived “{title}”.',
    '已取消归档「{title}」。': 'Unarchived “{title}”.',
    '已删除「{title}」。': 'Deleted “{title}”.',
    '{action}：{title}': '{action}: {title}',
    '选择参与模型': 'Choose participating models',
    '只读 · 有待确认改动': 'Read only · Changes pending approval',
    '描述你想完成的工作。': 'Describe what you want to accomplish.',
    '选择参与成员后，即可发送第一条消息。': 'Choose participating models to send your first message.',
    '回答最多 2000 字。': 'Answers can be up to 2,000 characters.',
    '回答会接着当前任务处理。讨论轮数和预计调用次数见上方。': 'Your answer continues this task. See the discussion rounds and estimated model calls above.',
    '文件已移动或暂时无法读取。': 'The file moved or is temporarily unavailable.',
    '预览': 'Preview',
    '预览 {path}': 'Preview {path}',
    '未信任，无法浏览文件': 'Untrusted — cannot browse files',
    '信任此文件夹': 'Trust this folder',
    '项目：{project}': 'Project: {project}',
    '目录中没有支持的文件。': 'This folder has no supported files.',
    '先选择工作目录。': 'Choose a working folder first.',
    '当前项目：{project}。点击切换。': 'Current project: {project}. Select to switch.',
    '选择本机目录': 'Choose a local folder',
    '上次工作记录无法读取。': 'The previous work conversation could not be loaded.',
    '改动范围较大，请展开完整文件对照。': 'These changes are large. Expand the full file comparison.',
    '新建空文件。': 'Create an empty file.',
    '没有逐行改动。': 'No line changes.',
    '逐行差异': 'Line-by-line differences',
    '新增第 {line} 行': 'Added line {line}',
    '删除第 {line} 行': 'Removed line {line}',
    '无末尾换行': 'No trailing newline',
    '只显示前 240 条逐行改动，完整内容见下方。': 'Showing the first 240 line changes. See the full files below.',
    '完整原文与提案': 'Original and proposed files',
    '原文': 'Original',
    '（新建文件）': '(New file)',
    '等待成员提交改动。': 'Waiting for the models to propose changes.',
    '没有待写入的改动。': 'No changes to apply.',
    '已写入': 'Applied',
    '已写入 {project} / {path}': 'Applied to {project} / {path}',
    '内容冲突，请核对差异并选择一个版本。': 'These versions conflict. Review the differences and choose one version.',
    '查看文件改动': 'View file changes',
    '第 {round} 轮': 'Round {round}',
    '输入 {input} · 输出 {output} tokens': 'Input {input} · Output {output} tokens',
    '（估算）': ' (estimated)',
    '用户': 'You',
    '回答并继续': 'Answered and continued',
    '再讨论 {rounds} 轮': 'Discuss for {rounds} more round(s)',
    '现在汇总': 'Summarize now',
    '之前的轮次': 'Earlier turn',
    '已选其他版本': 'Another version applied',
    '未写入': 'Unapplied',
    '写入此版本': 'Apply this version',
    '已恢复对话': 'Restored conversation',
    '仅本次可用': 'Available for this session only',
    '以后进入工作模式时会打开此项目。': 'Work will open this project by default.',
    '已取消默认项目。': 'Default project cleared.',
    '将把各成员的提案交给原参与模型互审。这会再次调用模型并消耗额度。继续？': 'Send each proposal to the participating models for peer review? This makes additional model calls and consumes usage.',
    '确认将 {count} 项改动写入「{project}」？': 'Apply {count} change(s) to “{project}”?',
    '已将 {count} 项改动写入 {project}。': 'Applied {count} change(s) to {project}.',
    '写入成功 {applied} 项，失败 {failed} 项。': 'Applied: {applied}. Failed: {failed}.',
    '已写入：{path}。': 'Applied: {path}.',
    '写入失败：{path}。{reason}': 'Failed: {path}. {reason}',
    '文件已在预览后修改': 'File changed since preview',
    '未能核实写入结果，请刷新后查看。': 'Could not verify the writes. Refresh to check their status.',
    '服务端未确认写入。': 'The server did not confirm the write.',
    '未能刷新文件列表。': 'Could not refresh the file list.',
    '模型返回的变更格式无效。': 'The model returned changes in an invalid format.',
    '模型调用失败。': 'The model call failed.',
    '{service}请求失败（HTTP {status}）。': '{service} request failed (HTTP {status}).',
    'Magpie 本机网关': 'Magpie gateway',
    '直连服务商': 'Direct provider',
    '请检查模型与服务商的协议设置。': 'Check the model and provider protocol settings.',
    '请在服务设置中检查登录状态或 API 凭证。': 'Check your sign-in status or API credentials in provider settings.',
    '请检查账户用量或余额。': 'Check your account usage or balance.',
    '请检查账户使用此模型的权限。': 'Check whether your account has access to this model.',
    '请检查所选模型和服务地址是否仍可用。': 'Check whether the selected model and provider URL are still available.',
    '服务响应超时，请稍后重试。': 'The provider timed out. Try again later.',
    '请求受限，请检查账户用量，稍后重试。': 'Rate limited. Check your account usage and try again later.',
    '服务暂不可用，请稍后重试。': 'The provider is temporarily unavailable. Try again later.',
    '请检查服务设置后重试。': 'Check your provider settings and try again.',
    '建议等待 {seconds} 秒。': 'Wait {seconds} seconds before retrying.',
    'Magpie 本机网关响应超出接收上限，请缩短请求后重试。': 'The Magpie gateway response exceeded the size limit. Shorten the request and try again.',
    '等待 Magpie 本机网关响应超时，请检查网关状态后重试。': 'The Magpie gateway timed out. Check the gateway and try again.',
    '无法连接 Magpie 本机网关，请检查 Magpie 是否运行。': 'Could not connect to the Magpie gateway. Check whether Magpie is running.',
    'Magpie 本机网关响应中断，请检查网关状态后重试。': 'The Magpie gateway response was interrupted. Check the gateway and try again.',
    'Magpie 本机网关返回无效数据，请检查网关和模型设置。': 'The Magpie gateway returned invalid data. Check the gateway and model settings.',
    'Magpie 本机网关未返回纯文本回复，请检查所选模型。': 'The Magpie gateway did not return a text reply. Check the selected model.',
    'Magpie 本机网关返回的文本无效，请稍后重试。': 'The Magpie gateway returned invalid text. Try again later.',
    '本机网关请求失败。': 'The Magpie gateway request failed.',
    '本机网关响应过大。': 'The Magpie gateway response exceeded the size limit.',
    '本机网关响应格式无效。': 'The Magpie gateway returned an invalid response format.',
    '本机网关响应无效。': 'The Magpie gateway returned an invalid response.',
    '本机网关不可用或响应无效。': 'The Magpie gateway is unavailable or returned an invalid response.',
    '本机网关未返回纯文本回复。': 'The Magpie gateway did not return a text reply.',
    '本机网关返回的文本无效。': 'The Magpie gateway returned invalid text.',
    '请选择目录中已开放的纯聊天路由。': 'Choose an available chat model from the catalog.',
    '等待直连服务商响应超时，请稍后重试。': 'The direct provider timed out. Try again later.',
    '无法连接直连服务商，请检查网络或服务地址后重试。': 'Could not connect to the direct provider. Check your network or provider URL and try again.',
    '直连服务商返回无效数据，请检查服务地址和协议设置。': 'The direct provider returned invalid data. Check the provider URL and protocol settings.',
    '直连服务商未返回有效的纯文本回复，请检查模型和协议设置。': 'The direct provider did not return a valid text reply. Check the model and protocol settings.',
    '直连服务不可用或未返回有效数据。': 'The direct provider is unavailable or returned invalid data.',
    '直连服务不可用或未返回有效的纯文本回复。': 'The direct provider is unavailable or did not return a valid text reply.',
    '直连模型已停用或移除。': 'The direct model was disabled or removed.',
    '请先设置此服务商的密钥。': 'Set an API key for this provider first.',
    '服务商不存在。': 'The provider could not be found.',
    '无法读取密钥，请重新输入。': 'Could not read the API key. Enter it again.',
    '请重新选择已授权的 ChatGPT 席位。': 'Select an authorized ChatGPT seat again.',
    '请重新选择已授权的 ChatGPT 模型。': 'Select an authorized ChatGPT model again.',
    '该席位绑定的 ChatGPT 账户已切换，请切回原账户或新建对话。': 'The ChatGPT account linked to this seat changed. Switch back to the original account or start a new conversation.',
    '请登录 ChatGPT 并允许使用套餐。': 'Sign in to ChatGPT and authorize subscription use.',
    'ChatGPT 凭证尚不能续期，请稍后重试。': 'ChatGPT credentials cannot be renewed yet. Try again later.',
    '请重新登录 ChatGPT。': 'Sign in to ChatGPT again.',
    'ChatGPT 套餐暂时达到用量限制。': 'The ChatGPT subscription has reached its current usage limit.',
    'ChatGPT 连接中断或返回的数据格式无效。': 'The ChatGPT connection was interrupted or returned invalid data.',
    'ChatGPT 回复超过本地接收上限。': 'The ChatGPT reply exceeded the local size limit.',
    '等待 ChatGPT 套餐回复超时。': 'The ChatGPT subscription request timed out.',
    'ChatGPT 套餐请求未完成，请检查账户用量后重试。': 'The ChatGPT subscription request did not complete. Check your account usage and try again.',
    'ChatGPT 回复流提前结束。': 'The ChatGPT response stream ended early.',
    '讨论上下文过长。请在下一条消息中缩小任务范围。': 'The discussion context is too long. Narrow the task in your next message.',
    '工作任务仍在进行。': 'The work task is still running.',
    '请重新确认当前工作区。': 'Confirm the current workspace again.',
    '任务已失效。': 'This task is no longer available.',
    '请选择或重新设置默认项目。': 'Choose a project or set a new default.',
    '未找到此工作项目。': 'This work project could not be found.',
    '未找到此工作对话。': 'This work conversation could not be found.',
    '工作目录已变更或无法访问。请重新选择目录。': 'The working folder changed or is unavailable. Select it again.',
    '浏览器预览版的工作目录为只读。': 'The working folder is read only in the browser preview.',
    '任务、模型或文件选择无效。': 'The task, models, or selected files are invalid.',
    '此对话已达长度上限。请新建工作对话，原对话可从历史中查看。': 'This conversation reached its length limit. Start a new work chat. The original chat remains in your history.',
    '请选择当前已开放的模型路由。': 'Choose available models.',
    '任务上下文过长，请减少文件或缩短任务。': 'The task context is too long. Attach fewer files or shorten the task.',
    '此提交标识已使用。': 'This submission has already been used.',
    '只能重试当前任务中仍可重试的失败提案。': 'The failed proposal can no longer be retried.',
    '任务已结束。': 'This task has ended.',
    '讨论已经开始，请在当前讨论中继续。': 'The discussion has already started. Continue in the current discussion.',
    '复核需要至少两份成功提案，且尚未应用变更。': 'Peer review requires at least two successful proposals and no applied changes.',
    '只读轮次不能写入文件。': 'This turn has read-only access.',
    '未找到变更。': 'This change could not be found.',
    '此文件已有变更被应用。': 'Changes have already been applied to this file.',
    '本机记录暂时无法读写。': 'Local records are temporarily unavailable.',
    '工作服务正在关闭。': 'Work service is shutting down.',
    '仍有多个已取消的模型请求在后台收尾，请稍后再试。': 'Several cancelled model requests are still finishing in the background. Try again shortly.',
    '重试提案': 'Retry proposal',
    '重试 {model} 的提案': 'Retry proposal from {model}',
    '使用原始任务及当时共享的文件和路径再次调用此模型。': 'Call this model again with the original task and any files and paths shared with it.',
  }});
  const labels = {queued:'排队中', running:'进行中', completed:'已完成', partial:'部分完成', failed:'失败', cancelling:'正在取消', cancelled:'已取消', interrupted:'上次退出时中断'};
  const providerErrorDetails = {
    invalid_request:'请检查模型与服务商的协议设置。',
    auth_failure:'请在服务设置中检查登录状态或 API 凭证。',
    quota_exceeded:'请检查账户用量或余额。',
    permission_denied:'请检查账户使用此模型的权限。',
    model_unavailable:'请检查所选模型和服务地址是否仍可用。',
    timeout:'服务响应超时，请稍后重试。',
    rate_limited:'请求受限，请检查账户用量，稍后重试。',
    upstream_unavailable:'服务暂不可用，请稍后重试。',
  };
  const READ_ONLY = 'read_only', CONFIRM_WRITE = 'confirm_write', AUTO_NEW = 'auto_new', AUTO_ALL = 'auto_all';
  const PERMISSION_LABELS = {
    [READ_ONLY]: '只读',
    [CONFIRM_WRITE]: '逐项确认',
    [AUTO_NEW]: '新文件自动',
    [AUTO_ALL]: '全部自动',
  };
  let previewedTreePath = '';
  let workspace = null, job = null, routes = [], catalogUnavailable = false;
  let permission = CONFIRM_WRITE, defaultProjectId = null, browserPreview = false;
  let busy = false, timer, pollVersion = 0, previewVersion = 0;
  let lastSubmission = null;
  const files = new Set(), participants = new Set(), picks = new Map();
  const participantRoles = new Map();
  const workGroups = new Map();
  let groupEditor = null, groupRequest = null, groupSaving = false, groupLoadFailed = false;
  let groupStatus = [];
  let filePaths = null, draftScope = null;
  const pendingDrafts = new Map(), draftWrites = new Map();
  const declinedProjects = new Set();
  const narrowTree = matchMedia('(max-width:960px)');
  const isTrusted = projectId => Boolean(projectId && preferences.trustedWorkProjects?.[projectId] === true);
  let autoSummaryPrefsLoaded = false;
  function getAutoSummaryPref() { return preferences.workAutoSummary !== false; }
  function getAutoRoundsPref() {
    const n = Number(preferences.workAutoRounds);
    return Number.isInteger(n) && n >= 0 && n <= 3 ? n : 0;
  }
  function saveWorkAutoPrefs(patch) {
    Object.assign(preferences, patch);
    lastSavedPreferences = structuredClone(preferences);
    void json('/api/preferences', patch, 'PATCH').catch(() => {});
  }
  function syncAutoSummaryControls() {
    const autoBox = $('work-auto-summary');
    const modelSel = $('work-summary-model');
    const roundsSel = $('work-auto-rounds');
    if (!autoBox || !modelSel || !roundsSel) return;
    const autoOn = getAutoSummaryPref();
    autoBox.checked = autoOn;
    autoBox.disabled = busy;
    const selected = [...participants];
    const currentVal = selected.includes(preferences.workSummaryModel) ? preferences.workSummaryModel : (selected[0] || '');
    const key = selected.join('\n') + '|' + window.weaverI18n.language;
    if (modelSel.dataset.key !== key) {
      modelSel.dataset.key = key;
      modelSel.replaceChildren(...selected.map(route => {
        const opt = element('option', routeLabel(route));
        opt.value = route;
        return opt;
      }));
    }
    if (currentVal) modelSel.value = currentVal;
    modelSel.disabled = busy || !autoOn || !selected.length;
    roundsSel.value = String(getAutoRoundsPref());
    roundsSel.disabled = busy || !autoOn || selected.length < 2;
  }
  async function ensurePreferencesLoaded() {
    if (!prefsReady) {
      try { loadPreferences(await json('/api/preferences')); }
      catch { /* keep current preferences */ }
    }
    if (!autoSummaryPrefsLoaded) {
      autoSummaryPrefsLoaded = true;
      syncAutoSummaryControls();
    }
  }
  let trustPromise = null;
  function askTrust(projectId, projectName) {
    if (trustPromise) return trustPromise;
    const dialog = $('work-trust-dialog');
    $('work-trust-project').textContent = projectName ? uiText('项目：{project}',{project:projectName}) : '';
    trustPromise = new Promise(resolve => {
      let settled = false;
      const done = value => {
        if (settled) return;
        settled = true;
        cleanup();
        if (dialog.open) dialog.close();
        trustPromise = null;
        resolve(value);
      };
      const onCancel = () => done(false);
      const onConfirm = async () => {
        $('work-trust-confirm').disabled = true;
        try {
          await ensurePreferencesLoaded();
          preferences.trustedWorkProjects = {...(preferences.trustedWorkProjects || {}), [projectId]: true};
          lastSavedPreferences = structuredClone(preferences);
          await json('/api/preferences',{trustedWorkProjects:{[projectId]:true}},'PATCH');
          done(true);
        } catch (error) {
          message(uiText(error.message));
          done(false);
        } finally {
          $('work-trust-confirm').disabled = false;
        }
      };
      const cleanup = () => {
        $('work-trust-cancel').removeEventListener('click',onCancel);
        $('work-trust-confirm').removeEventListener('click',onConfirm);
        dialog.removeEventListener('close',onCancel);
      };
      $('work-trust-cancel').addEventListener('click',onCancel);
      $('work-trust-confirm').addEventListener('click',onConfirm);
      dialog.addEventListener('close',onCancel);
      dialog.showModal();
      $('work-trust-confirm').focus();
    });
    return trustPromise;
  }
  async function ensureProjectTrust(projectId, {forcePrompt = false} = {}) {
    if (!projectId) return false;
    await ensurePreferencesLoaded();
    if (isTrusted(projectId)) return true;
    if (!forcePrompt && declinedProjects.has(projectId)) return false;
    const ok = await askTrust(projectId, workspace?.name || '');
    if (ok) { declinedProjects.delete(projectId); return true; }
    declinedProjects.add(projectId);
    return false;
  }
  const visible = () => !$('work-view').hidden;
  const active = () => ['running','cancelling'].includes(job?.status);
  const questionPending = () => Boolean(job?.decision?.questions.length) && !active();
  const savedDefault = () => defaultProjectId && (!workspace || workspace.project_id === defaultProjectId);
  const message = text => { $('work-message').textContent = text; };
  const modifierShortcut = () => preferences.sendShortcut === 'modifier';
  const defaultContextHint = () => uiText(modifierShortcut() ? 'app.shortcut.modifier' : 'app.shortcut.enter');
  const phaseLabel = phase => uiText(({proposal:'提案', review:'互审', discussion:'成员讨论', synthesis:'共同结论'})[phase] || phase);
  const statusLabel = status => uiText(labels[status] || status);
  const narrow = matchMedia('(max-width:720px)');
  const threadId = record => record?.thread_id || record?.id;
  const pathKey = path => path.toLowerCase();
  const pendingChangeSelector = '#work-changes [data-pending-write], #work-turns [data-prior-write]';
  let projects = [], composing = false;
  const workWebEnabled = new Map();
  function workWebKey() { return threadId(job) || workspace?.project_id || 'default'; }
  function isWorkWebOn() { return workWebEnabled.get(workWebKey()) === true; }
  function syncWorkWebToggle() {
    const btn = $('work-web-search');
    const hint = $('work-web-hint');
    const on = isWorkWebOn();
    if (btn) btn.setAttribute('aria-pressed', String(on));
    if (hint) hint.hidden = !on;
    const card = $('work-web-card');
    if (card) card.hidden = !(on && !window.weaverHasWebSearchProvider);
  }
  $('work-web-search')?.addEventListener('click', () => {
    workWebEnabled.set(workWebKey(), !isWorkWebOn());
    syncWorkWebToggle();
  });
  function showWebResearch(record) {
    const box = $('work-web-research');
    if (!box) return;
    const wr = record?.web_research;
    if (!wr || (!wr.queries?.length && !wr.sources?.length && !wr.notice)) {
      box.hidden = true;
      box.replaceChildren();
      return;
    }
    const qCnt = (wr.queries || []).length;
    const sCnt = (wr.sources || []).length;
    const summaryPrefix = wr.summary_label ? `${wr.summary_label} · ` : '';
    const label = qCnt || sCnt
      ? `${summaryPrefix}已联网查询：搜索词 ×${qCnt}、网页 ×${sCnt}${wr.notice ? `（${wr.notice}）` : ''}`
      : wr.notice;
    const list = element('ul');
    for (const q of wr.queries || []) list.append(element('li', `搜索词：${q}`));
    for (const s of wr.sources || []) {
      const li = element('li');
      const a = element('a', s.title || s.url);
      a.href = s.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
      li.append(a);
      list.append(li);
    }
    box.replaceChildren(element('summary', label), list);
    box.hidden = false;
  }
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
  const draftKey = (project, record) => project ? `work:${project.project_id}:${threadId(record) || 'new'}` : null;
  function saveDraft(key) {
    const pending = pendingDrafts.get(key);
    if (!pending || pending.writing) return;
    clearTimeout(pending.timer);
    pending.writing = true;
    const writing = (draftWrites.get(key) || Promise.resolve()).then(async () => {
      try {
        const response = await fetch('/api/drafts', {
          method:'text' in pending.body && 'files' in pending.body ? 'PUT' : 'PATCH',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify(pending.body), keepalive:true,
        });
        if (!response.ok) throw Error(response.status);
        if (pendingDrafts.get(key) === pending) pendingDrafts.delete(key);
      } catch {
        if (draftScope?.key === key && pendingDrafts.get(key) === pending) message(uiText('无法保存工作草稿。'));
      } finally {
        pending.writing = false;
        if (draftWrites.get(key) === writing) draftWrites.delete(key);
      }
    });
    draftWrites.set(key,writing);
  }
  function queueDraft(key, changes) {
    if (!key) return;
    const previous = pendingDrafts.get(key);
    clearTimeout(previous?.timer);
    const timer = setTimeout(() => saveDraft(key),250);
    pendingDrafts.set(key,{body:{key,...previous?.body,...changes},timer});
  }
  function draftChanged(field) {
    if (!draftScope) return;
    const text = $('work-task').value;
    if (draftScope.loaded) queueDraft(draftScope.key,{text,files:[...files]});
    else {
      draftScope[field] = true;
      queueDraft(draftScope.key,field === 'text' ? {text} : {files:[...files]});
    }
  }
  function flushDraft() {
    saveDraft(draftScope?.key);
  }
  function selectDraft(key) {
    if ((draftScope?.key || null) === key) return;
    flushDraft();
    draftScope = key ? {key,loaded:false} : null;
    $('work-task').value = ''; files.clear(); sizeDraft();
    for (const input of $('work-files').querySelectorAll('input')) input.checked = false;
  }
  async function restoreDraft() {
    const scope = draftScope;
    if (!scope || scope.loaded) return;
    const {key} = scope;
    try {
      const pending = pendingDrafts.get(key)?.body || {};
      const saved = 'text' in pending && 'files' in pending ? pending : {
        ...await json(`/api/drafts?${new URLSearchParams({key})}`), ...pending,
      };
      if (scope !== draftScope) return;
      if (!scope.text) $('work-task').value = saved.text;
      sizeDraft();
      if (!scope.files) {
        if (!filePaths && saved.files.length) return;
        files.clear();
        for (const path of saved.files) if (filePaths?.has(path)) files.add(path);
        for (const input of $('work-files').querySelectorAll('input')) input.checked = files.has(input.value);
      }
      scope.loaded = true;
      if (!scope.files && files.size !== saved.files.length) draftChanged('files');
      controls();
    } catch {
      if (scope === draftScope) {
        message(uiText('无法恢复工作草稿。'));
        $('work-refresh').hidden = false;
      }
    }
  }
  function completeDraft(next, submitted) {
    const key = draftKey(workspace,next), previous = draftScope?.key;
    if ($('work-task').value === submitted) $('work-task').value = '';
    if (previous !== key) {
      const cleared = draftScope?.loaded || draftScope?.files ? {text:'',files:[]} : {text:''};
      queueDraft(previous,cleared); saveDraft(previous);
      draftScope = {key,loaded:true};
    }
    draftChanged('text'); saveDraft(key);
    sizeDraft();
  }
  const threadMenu = element('div',undefined,'work-thread-menu');
  threadMenu.id = 'work-thread-menu'; threadMenu.popover = 'auto'; $('work-view').append(threadMenu);
  let threadMenuTrigger;
  threadMenu.addEventListener('toggle',() => threadMenuTrigger?.setAttribute('aria-expanded',String(threadMenu.matches(':popover-open'))));
  threadMenu.addEventListener('keydown',event => {
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); threadMenu.hidePopover(); threadMenuTrigger?.focus(); }
  });
  async function ensureProject(project) {
    if (project.id !== workspace?.project_id) {
      showWorkspace(await work('project',{project_id:project.id}));
    }
  }
  function threadRow(project, thread, pinnedSection = false) {
    const row = element('div',undefined,'work-thread-row');
    const currentProject = project.id === workspace?.project_id;
    const title = element('button',thread.title,'work-thread-title');
    title.type = 'button'; title.title = pinnedSection ? `${project.name} · ${thread.title}` : thread.title;
    if (currentProject && thread.id === threadId(job)) title.setAttribute('aria-current','page');
    title.onclick = () => openProject(project,thread);
    row.append(title);
    const more = element('button','⋯','work-thread-more');
    more.type = 'button';
    more.setAttribute('aria-label',uiText('更多操作：{title}',{title:thread.title}));
    more.setAttribute('aria-expanded','false'); more.setAttribute('aria-controls',threadMenu.id);
    more.onclick = () => {
      if (threadMenu.matches(':popover-open')) { threadMenu.hidePopover(); if (threadMenuTrigger === more) return; }
      threadMenuTrigger?.setAttribute('aria-expanded','false'); threadMenuTrigger = more;
      const makeItem = (label, handler) => {
        const item = element('button',label);
        item.type = 'button';
        item.onclick = () => { threadMenu.hidePopover(); void handler(); };
        return item;
      };
      const items = [];
      if (!thread.archived) {
        items.push(makeItem(uiText(thread.pinned ? '取消置顶' : '置顶'),() => action(async () => {
          await ensureProject(project);
          await work('pin',{workspace_id:workspace.id,thread_id:thread.id,pinned:!thread.pinned});
          await refreshProjects();
        })));
      }
      items.push(makeItem(uiText(thread.archived ? '取消归档' : '归档'),() => action(async () => {
        await ensureProject(project);
        const status = await work('archive',{workspace_id:workspace.id,thread_id:thread.id,archived:!thread.archived});
        showWorkspace(status);
        await Promise.all([restoreDraft(),refreshProjects()]);
        message(uiText(thread.archived ? '已取消归档「{title}」。' : '已归档「{title}」。',{title:thread.title}));
      })));
      items.push(makeItem(uiText('删除'),() => {
        if (!confirm(uiText('删除本机工作对话「{title}」？此操作无法撤销，但不会删除项目目录中的任何文件（包括已写入的交付文件）。',{title:thread.title}))) return;
        return action(async () => {
          await ensureProject(project);
          const status = await work('delete',{workspace_id:workspace.id,thread_id:thread.id});
          showWorkspace(status);
          await Promise.all([restoreDraft(),refreshProjects()]);
          message(uiText('已删除「{title}」。',{title:thread.title}));
        });
      }));
      threadMenu.replaceChildren(...items); threadMenu.showPopover();
      const rect = more.getBoundingClientRect();
      threadMenu.style.left = `${Math.max(4,rect.right - threadMenu.offsetWidth)}px`;
      threadMenu.style.top = `${Math.min(rect.bottom + 3,innerHeight - threadMenu.offsetHeight - 4)}px`;
      items[0].focus();
    };
    row.append(more);
    return row;
  }
  function openProjectMenu(project, anchorRect, fallbackX, fallbackY) {
    closeWorkMenus();
    const items = [];
    const addBtn = (label, fn, cls) => {
      const btn = element('button', label, cls);
      btn.type = 'button';
      btn.onclick = () => { threadMenu.hidePopover(); void fn(); };
      items.push(btn);
    };
    addBtn(uiText('重命名'), () => action(async () => {
      const next = window.prompt(uiText('输入新的项目显示名称（不修改文件夹名）：'), project.name);
      if (next == null) return;
      const clean = next.trim();
      if (!clean || clean === project.name) return;
      const res = await work('project/rename', {project_id: project.id, name: clean});
      projects = res.projects; defaultProjectId = res.default_project_id ?? null;
      if (workspace && workspace.project_id === project.id) {
        workspace.name = clean;
        showFolder();
      }
      showProjects();
      message(uiText('已重命名项目。'));
    }));
    if (!browserPreview) {
      addBtn(uiText('在文件资源管理器中显示'), () => action(async () => {
        await work('reveal', {action: 'reveal_project', project_id: project.id});
      }));
    }
    addBtn(uiText(project.archived ? '恢复项目' : '归档项目'), () => action(async () => {
      const nextArchived = !project.archived;
      const res = await work('project/archive', {project_id: project.id, archived: nextArchived});
      projects = res.projects; defaultProjectId = res.default_project_id ?? null;
      if (workspace && workspace.project_id === project.id) {
        workspace.archived = nextArchived;
      }
      showProjects(); controls();
      message(uiText(nextArchived ? '已归档项目。' : '已恢复项目。'));
    }));
    addBtn(uiText('移除项目'), () => action(async () => {
      const count = (project.threads || []).length;
      const promptText = `将删除织雀中此项目的 ${count} 条工作对话记录和信任状态。不会删除文件夹里的任何文件。`;
      if (!window.confirm(promptText)) return;
      const wasCurrent = workspace?.project_id === project.id;
      const res = await work('project/remove', {project_id: project.id});
      projects = res.projects; defaultProjectId = res.default_project_id ?? null;
      if (typeof preferences !== 'undefined') {
        for (const k of ['trustedWorkProjects', 'workExpandedDirs', 'workPermissions']) {
          if (preferences[k] && typeof preferences[k] === 'object') delete preferences[k][project.id];
          if (typeof lastSavedPreferences !== 'undefined' && lastSavedPreferences[k] && typeof lastSavedPreferences[k] === 'object') {
            delete lastSavedPreferences[k][project.id];
          }
        }
      }
      if (wasCurrent) {
        const nextActive = projects.find(p => !p.archived);
        if (nextActive) {
          await openProject(nextActive);
        } else {
          showWorkspace(res.status);
        }
      }
      showProjects(); controls();
      message(uiText('已从织雀移除项目（文件夹未被改动）。'));
    }), 'work-danger');
    threadMenu.replaceChildren(...items);
    threadMenu.showPopover();
    if (anchorRect) {
      threadMenu.style.left = `${Math.max(4, anchorRect.right - threadMenu.offsetWidth)}px`;
      threadMenu.style.top = `${Math.min(anchorRect.bottom + 3, innerHeight - threadMenu.offsetHeight - 4)}px`;
    } else {
      threadMenu.style.left = `${Math.max(4, Math.min(fallbackX, innerWidth - threadMenu.offsetWidth - 4))}px`;
      threadMenu.style.top = `${Math.max(4, Math.min(fallbackY, innerHeight - threadMenu.offsetHeight - 4))}px`;
    }
    items[0].focus();
  }
  function showProjects() {
    const pins = [];
    const archived = [];
    const options = [];
    const activeGroups = [];
    const archivedGroups = [];
    for (const project of projects) {
      const current = project.id === workspace?.project_id;
      const expanded = !collapsedProjects.has(project.id);
      const group = element('section',undefined,'work-project-group');
      group.dataset.projectId = project.id;
      const head = element('div',undefined,'work-project-head');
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
      const more = element('button','…','work-project-more');
      more.type = 'button';
      more.setAttribute('aria-label', `${project.name} ${uiText('项目操作')}`);
      more.onclick = event => {
        event.stopPropagation();
        openProjectMenu(project, more.getBoundingClientRect());
      };
      head.oncontextmenu = event => {
        event.preventDefault();
        openProjectMenu(project, null, event.clientX, event.clientY);
      };
      head.append(button, more);
      const list = element('div',undefined,'work-project-threads');
      if (current) list.id = 'work-threads';
      list.hidden = !expanded;
      const activeThreads = project.threads.filter(thread => !thread.archived);
      for (const thread of activeThreads) {
        list.append(threadRow(project,thread));
        if (thread.pinned && !project.archived) pins.push(threadRow(project,thread,true));
      }
      for (const thread of project.threads) {
        if (thread.archived) archived.push(threadRow(project,thread,true));
      }
      if (!activeThreads.length) list.append(element('p',uiText('暂无工作对话'),'work-empty-threads'));
      group.append(head,list);
      if (project.archived) {
        archivedGroups.push(group);
      } else {
        activeGroups.push(group);
        const option = element('button',project.id === defaultProjectId ? `${project.name} · ${uiText('默认')}` : project.name,'work-project-option');
        option.type = 'button'; option.onclick = () => openProject(project);
        if (current) option.setAttribute('aria-current','true');
        options.push(option);
      }
    }
    $('work-projects').replaceChildren(...activeGroups);
    if (!activeGroups.length) $('work-projects').append(element('p',uiText('还没有项目。点击 ＋ 添加目录。'),'work-no-projects'));
    $('work-archived-projects')?.replaceChildren(...archivedGroups);
    const archProjSec = $('work-archived-projects-section');
    if (archProjSec) archProjSec.hidden = !archivedGroups.length;
    $('work-pinned').replaceChildren(...pins); $('work-pinned-section').hidden = !pins.length;
    $('work-archived').replaceChildren(...archived); $('work-archived-section').hidden = !archived.length;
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
    declinedProjects.delete(project.id);
    void action(async () => {
      const changed = project.id !== workspace?.project_id;
      if (changed) showWorkspace(await work('project',{project_id:project.id}));
      if (thread && thread.id !== threadId(job)) {
        switchThread(await work('open',{workspace_id:workspace.id,thread_id:thread.id}));
      }
      await Promise.all([refreshProjects(),refreshComposer()]);
      sidebar(false,$('work-task'));
    });
  }
  function switchThread(status) {
    lastSubmission = null; ++previewVersion;
    $('work-preview').hidden = true;
    showWorkspace(status); sidebar(false,$('work-task')); sizeDraft();
  }
  let commandPanel = null;
  const commandErrors = {
    '命令工作目录必须是项目内的相对路径。':'work.commands.invalidDirectory',
    '命令工作目录已更改。':'work.commands.invalidDirectory',
    '命令标签无效（1–80 字符）。':'work.commands.invalidLabel',
    '命令须为包含 1–20 个非空字符串的参数列表，每个参数最多 200 字符。':'work.commands.invalidArgs',
    '请先选择要管理命令的项目。':'请先选择要管理命令的项目。',
    '请先信任此项目。':'请先信任此项目。',
    '未找到此命令。':'未找到此命令。',
  };
  const commandProject = () => !browserPreview && isTrusted(workspace?.project_id) ? workspace : null;
  const commandPanelCurrent = panel => panel && panel === commandPanel && $('work-command-dialog').open && commandProject()?.project_id === panel.projectId;
  const commandPath = (panel, id) => `${id ? `commands/${encodeURIComponent(id)}` : 'commands'}?${new URLSearchParams({project_id:panel.projectId})}`;

  function showCommands(panel) {
    if (!commandPanelCurrent(panel)) return;
    const {commands, loading, saving, editor, notice} = panel;
    const locked = loading || saving;
    const list = $('work-command-list');
    list.replaceChildren(...(commands || []).map(record => {
      const {label, command, cwd} = record;
      const row = element('div',undefined,'work-command-row');
      const preview = element('div',undefined,'work-command-preview');
      preview.append(element('strong',label),element('code',JSON.stringify(command)));
      if (cwd) preview.append(element('small',uiText('work.commands.cwdPreview',{path:cwd})));
      const edit = groupButton('编辑',() => editCommand(panel,record),uiText('work.commands.editNamed',{label}));
      const remove = groupButton('删除',() => {
        if (commandPanelCurrent(panel) && !panel.saving && window.confirm(uiText('work.commands.confirmDelete',{label}))) {
          void changeCommand(panel,commandPath(panel,record.id),{},'DELETE','work.commands.deleteError');
        }
      },uiText('work.commands.deleteNamed',{label}));
      edit.disabled = remove.disabled = locked || Boolean(editor);
      row.append(preview,edit,remove);
      return row;
    }));
    if (commands?.length === 0) list.append(element('p',uiText('work.commands.empty')));
    $('work-command-status').textContent = loading ? uiText('work.commands.loading') : notice ? uiText(notice) : '';
    $('work-command-retry').hidden = loading || commands !== null;
    $('work-command-close').disabled = saving;
    $('work-command-add').disabled = locked || commands === null || Boolean(editor);
    $('work-command-editor').hidden = !editor;
    $('work-command-fields').disabled = locked;
    $('work-command-editor-title').textContent = uiText(editor?.id ? 'work.commands.edit' : 'work.commands.add');
  }
  async function loadCommands(panel) {
    panel.loading = true;
    panel.commands = null;
    panel.notice = '';
    showCommands(panel);
    try {
      const {commands} = await work(commandPath(panel));
      panel.commands = commands;
    } catch (error) {
      panel.notice = Object.hasOwn(commandErrors,error.message) ? commandErrors[error.message] : 'work.commands.loadError';
    } finally {
      panel.loading = false;
      showCommands(panel);
    }
  }
  function editCommand(panel, record = {}) {
    if (!commandPanelCurrent(panel)) return;
    $('work-command-label').value = record.label ?? '';
    $('work-command-args').value = record.command?.join('\n') ?? '';
    $('work-command-cwd').value = record.cwd ?? '';
    panel.editor = {id:record.id, command:record.command, displayedArgs:$('work-command-args').value};
    panel.notice = '';
    showCommands(panel);
    $('work-command-label').focus();
  }
  async function changeCommand(panel, path, body, method, errorNotice) {
    if (!commandPanelCurrent(panel) || panel.saving) return;
    panel.saving = true;
    panel.notice = '';
    showCommands(panel);
    try {
      await json(`/api/work/${path}`,body,method);
      panel.editor = null;
      if (commandPanelCurrent(panel)) await loadCommands(panel);
    } catch (error) {
      panel.notice = Object.hasOwn(commandErrors,error.message) ? commandErrors[error.message] : errorNotice;
    } finally {
      panel.saving = false;
      showCommands(panel);
      if (commandPanelCurrent(panel)) {
        const target = panel.editor ? 'work-command-submit' : panel.commands ? 'work-command-add' : 'work-command-retry';
        $(target).focus();
      }
    }
  }
  function controls() {
    $('work-pick').disabled = browserPreview || busy || active();
    $('work-weather-open').hidden = browserPreview;
    $('work-new').disabled = busy || active() || !workspace || Boolean(workspace.archived);
    const defaultButton = $('work-default-project');
    if (defaultButton) {
      defaultButton.hidden = browserPreview || !workspace && !defaultProjectId;
      defaultButton.disabled = busy || active();
      defaultButton.textContent = uiText(savedDefault() ? '取消默认项目' : '设为默认项目');
    }
    $('work-command-open').hidden = !commandProject();
    $('work-command-open').disabled = busy || active();
    if ($('work-command-dialog').open && !commandPanelCurrent(commandPanel)) $('work-command-dialog').close();
    for (const button of $('work-view').querySelectorAll('#work-projects button, #work-archived-projects button, #work-project-options button, #work-pinned button, #work-archived button, #work-folder, #work-browse')) button.disabled = busy || active();
    $('work-run').hidden = active();
    $('work-attach').textContent = files.size ? `${uiText('＋ 参考文件')} · ${files.size}` : uiText('＋ 参考文件');
    const selected = [...participants];
    const members = $('work-members');
    members.textContent = selected.map(route => route.split('/').at(-1)).join(' · ') || uiText('选择模型');
    members.title = selected.length ? selected.map(routeLabel).join('\n') : uiText('选择参与模型');
    $('work-browse').disabled ||= browserPreview;
    const staged = document.querySelector(pendingChangeSelector);
    const permissionLocked = active() || questionPending();
    const currentPermission = browserPreview ? READ_ONLY : permissionLocked ? job.permission ?? CONFIRM_WRITE : permission;
    const approval = $('work-approval');
    approval.textContent = uiText(currentPermission === CONFIRM_WRITE && staged ? '待确认写入' : (PERMISSION_LABELS[currentPermission] || '逐项确认'));
    approval.title = currentPermission === READ_ONLY && staged ? uiText('只读 · 有待确认改动') : approval.textContent;
    for (const [id, choice] of [
      ['work-permission-read-only', READ_ONLY],
      ['work-permission-confirm', CONFIRM_WRITE],
      ['work-permission-auto-new', AUTO_NEW],
      ['work-permission-auto-all', AUTO_ALL],
    ]) {
      const button = $(id);
      if (button) {
        button.disabled = busy || permissionLocked || (browserPreview && choice !== READ_ONLY);
        button.setAttribute('aria-pressed', String(choice === currentPermission));
      }
    }
    $('work-see-changes').hidden = !staged;
    $('work-empty-title').textContent = workspace ? uiText('在「{project}」中开始工作',{project:workspace.name}) : uiText('选择项目，开始工作');
    $('work-get-started').textContent = uiText(workspace ? '选择成员' : '选择工作目录');
    $('work-get-started').hidden = browserPreview && !workspace || !!workspace && participants.size > 0;
    $('work-get-started').disabled = busy;
    $('work-empty-hint').textContent = uiText(workspace ? (participants.size ? '描述你想完成的工作。' : '选择参与成员后，即可发送第一条消息。') :
      browserPreview ? '使用 --workspace 启动织雀以选择一个只读目录。' : '选择工作目录，和成员一起处理文件。');
    const answering = questionPending();
    const composer = $('work-task'), send = $('work-run');
    const sendLabel = uiText(answering ? '发送回答并继续任务' : '发送工作消息');
    const answer = composer.value.trim();
    composer.placeholder = uiText(answering ? '回答成员的问题…' : '描述任务，或继续追问…');
    send.title = sendLabel; send.setAttribute('aria-label',sendLabel);
    send.setAttribute('aria-keyshortcuts',modifierShortcut() ? 'Control+Enter Meta+Enter' : 'Enter');
    send.disabled = busy || active() || !workspace || !answer || (answering ? answer.length > 2000 : !participants.size);
    const answerHint = uiText(answer.length > 2000 ? '回答最多 2000 字。' : '回答会接着当前任务处理。讨论轮数和预计调用次数见上方。');
    $('work-context-hint').textContent = answering ? `${answerHint} ${defaultContextHint()}` : defaultContextHint();
    for (const id of ['work-discuss-go','work-discuss-stop']) {
      const button = $(id);
      if (button) button.disabled = busy || active();
    }
    $('work-stop').hidden = !active();
    $('work-stop').disabled = busy || job?.status === 'cancelling';
    if ($('work-fork')) $('work-fork').disabled = busy || active();
    $('work-review').hidden = !job || job.restored || job.directions?.length || job.conclusion ||
      !['completed','partial'].includes(job.status) || job.reviewed || job.changes.some(c => c.applied) ||
      job.calls.filter(c => c.phase === 'proposal' && c.status === 'completed').length < 2;
    $('work-review').disabled = busy;
    $('work-apply').hidden = job?.permission === READ_ONLY || !job?.changes.length;
    $('work-apply').disabled = busy || active() || !picks.size;
    for (const button of $('work-changes').querySelectorAll('.work-undo-btn')) button.disabled = busy || active();
    for (const button of $('work-results').querySelectorAll('[data-prior-write], [data-work-retry]')) {
      button.disabled = busy || active();
    }
    for (const [id,set,max] of [['work-files',files,12],['work-tree',files,12],['work-routes',participants,5]]) {
      for (const input of $(id).querySelectorAll('input[type="checkbox"]')) {
        if (set === files) input.checked = set.has(input.value);
        input.disabled = busy || (!input.checked && set.size >= max);
      }
    }
    syncGroupControls();
    for (const row of $('work-routes').querySelectorAll('[data-work-route]')) {
      const roleButton = row.querySelector('[data-work-role-edit]');
      roleButton.hidden = !participants.has(row.dataset.workRoute);
      roleButton.disabled = busy;
      for (const input of row.querySelectorAll('[data-work-role-field]')) input.disabled = busy;
    }
    syncAutoSummaryControls();
    document.dispatchEvent(new CustomEvent('work:file-selection',{detail:{selected:new Set(files), busy}}));
  }
  function checkbox(text, checked, change) {
    const label = element('label', undefined, 'work-choice');
    const input = element('input'); input.type = 'checkbox'; input.value = text; input.checked = checked;
    input.onchange = () => change(input.checked);
    label.append(input,element('span',text)); return label;
  }
  function emptyMember(model) {
    return {model,role_label:'',role_prompt:''};
  }
  function groupButton(label, handler, accessibleName) {
    const button = element('button',uiText(label));
    button.type = 'button';
    button.onclick = handler;
    if (accessibleName) button.setAttribute('aria-label',accessibleName);
    return button;
  }
  function memberField(label, input) {
    const field = element('label',undefined,'work-member-field');
    field.append(element('span',uiText(label)),input);
    return field;
  }
  function roleFields(member, onChange) {
    return [['role_label','角色标签','input'],['role_prompt','角色提示词','textarea']].map(([key,label,tag]) => {
      const input = element(tag);
      if (tag === 'textarea') input.rows = 3;
      input.value = member[key];
      input.dataset.workRoleField = key;
      input.oninput = () => {
        member[key] = input.value;
        onChange?.();
      };
      return memberField(label,input);
    });
  }
  function validRoleText(value, limit) {
    return !value.includes('\0') && [...value].length <= limit;
  }
  function showGroupStatus() {
    const notices = groupLoadFailed ? [['无法加载群组。'],...groupStatus] : groupStatus;
    $('work-group-status').textContent = notices.map(([key,values]) => uiText(key,values)).join(' ');
  }
  function setGroupStatus(...notices) {
    groupStatus = notices;
    showGroupStatus();
  }
  function syncGroupControls() {
    const locked = busy || groupSaving;
    $('work-group-save').disabled = locked || !participants.size;
    $('work-group-fields').disabled = locked;
    $('work-group-add').disabled = !routes.length || (groupEditor?.members.length ?? 0) >= 5;
    for (const button of $('work-group-list').querySelectorAll('button')) button.disabled = locked;
  }
  function showGroups() {
    const list = $('work-group-list');
    list.replaceChildren(...Array.from(workGroups,([id,group]) => {
      const row = element('div',undefined,'work-group-row');
      row.dataset.workGroupId = id;
      row.setAttribute('role','group');
      row.setAttribute('aria-label',group.name);
      const preview = group.members.map(member => member.role_label || routeLabel(member.model)).join(' · ');
      const apply = groupButton('',() => applyGroup(group),uiText('应用 {name}',{name:group.name}));
      apply.className = 'work-group-apply';
      apply.append(element('strong',group.name),' ',element('small',`${uiText('{count} 位成员',{count:group.members.length})} · ${preview}`));
      const edit = groupButton('编辑',() => openGroupEditor(id));
      const remove = groupButton('删除',() => void removeGroup(id,group.name));
      apply.dataset.workGroupAction = 'apply';
      edit.dataset.workGroupAction = 'edit';
      remove.dataset.workGroupAction = 'remove';
      row.append(apply,edit,remove);
      return row;
    }));
    if (!workGroups.size && !groupLoadFailed) list.append(element('p',uiText('暂无已保存的群组。')));
    syncGroupControls();
  }
  function refreshGroups() {
    if (groupSaving || groupRequest) return groupRequest;
    groupRequest = work('groups').then(({groups}) => {
      workGroups.clear();
      for (const [id,group] of Object.entries(groups)) workGroups.set(id,group);
      groupLoadFailed = false;
    }).catch(() => {
      groupLoadFailed = true;
    }).finally(() => {
      groupRequest = null;
      showGroups();
      showGroupStatus();
    });
    return groupRequest;
  }
  function applyGroup(group) {
    const unavailable = new Set(), conflicts = new Set();
    participants.clear();
    participantRoles.clear();
    for (const member of group.members) {
      const {model,role_label,role_prompt} = member;
      if (!routes.includes(model)) {
        unavailable.add(model);
        continue;
      }
      const first = participantRoles.get(model);
      if (first) {
        if (role_label !== first.role_label || role_prompt !== first.role_prompt) conflicts.add(model);
        continue;
      }
      participants.add(model);
      participantRoles.set(model,{...member});
    }
    const notices = [];
    if (conflicts.size) notices.push(['群组中模型 {models} 有多个不同角色，本次只能使用首个角色。',{models:[...conflicts].join(', ')}]);
    if (unavailable.size) notices.push(['已跳过不可用的模型：{models}。',{models:[...unavailable].join(', ')}]);
    setGroupStatus(...notices);
    showRoutes();
    controls();
    if (notices.length) $('work-group-status').scrollIntoView({block:'nearest'});
  }
  function showGroupEditor() {
    $('work-group-editor').hidden = !groupEditor;
    const container = $('work-group-members');
    container.replaceChildren();
    if (!groupEditor) return;
    const {id,members} = groupEditor;
    $('work-group-editor-title').textContent = uiText(id ? '编辑群组' : '新建群组');
    container.append(...members.map((member,index) => {
      const row = element('fieldset',undefined,'work-group-member');
      row.dataset.workGroupMember = String(index);
      const model = element('select');
      model.dataset.workGroupModel = '';
      for (const route of routes) model.add(new Option(routeLabel(route),route));
      if (!routes.includes(member.model)) model.add(new Option(uiText('模型不可用：{model}',{model:member.model}),member.model));
      model.value = member.model;
      model.onchange = () => { member.model = model.value; };
      const move = (offset,action) => {
        const neighbor = index + offset;
        [members[index],members[neighbor]] = [members[neighbor],members[index]];
        showGroupEditor();
        const row = container.children[neighbor];
        (row.querySelector(`[data-work-group-member-action="${action}"]:not(:disabled)`) || row.querySelector('select')).focus();
      };
      const actions = element('div',undefined,'work-group-actions');
      const up = groupButton('上移',() => move(-1,'up'));
      const down = groupButton('下移',() => move(1,'down'));
      const remove = groupButton('移除成员',() => {
        members.splice(index,1);
        showGroupEditor();
        container.children[Math.min(index,members.length - 1)].querySelector('select').focus();
      });
      up.dataset.workGroupMemberAction = 'up';
      down.dataset.workGroupMemberAction = 'down';
      remove.dataset.workGroupMemberAction = 'remove';
      up.disabled = index === 0;
      down.disabled = index === members.length - 1;
      remove.disabled = members.length === 1;
      actions.append(up,down,remove);
      row.append(element('legend',uiText('成员 {number}',{number:index + 1})),memberField('模型',model),...roleFields(member),actions);
      return row;
    }));
    syncGroupControls();
  }
  function openGroupEditor(id = null) {
    const group = id ? workGroups.get(id) : null;
    const members = group?.members ?? Array.from(participants,model => participantRoles.get(model) ?? emptyMember(model));
    groupEditor = {id,members:members.map(member => ({...member}))};
    $('work-group-name').value = group?.name ?? '';
    showGroupEditor();
    $('work-group-name').focus();
  }
  function closeGroupEditor(id = groupEditor?.id, action = 'edit') {
    groupEditor = null;
    showGroupEditor();
    const button = id && $('work-group-list').querySelector(`[data-work-group-id="${CSS.escape(id)}"] [data-work-group-action="${action}"]`);
    (button || $('work-group-save')).focus();
  }
  async function saveGroup(event) {
    event.preventDefault();
    if (!groupEditor || busy || groupSaving) return;
    const name = $('work-group-name').value;
    const {id,members} = groupEditor;
    if (!name.trim() || /[\r\n\0]/.test(name) || [...name.trim()].length > 80) {
      setGroupStatus(['群组名称须为 1–80 个字符，且不能含换行或空字符。']);
      $('work-group-name').focus();
      return;
    }
    const invalid = members.findIndex(member => !validRoleText(member.role_label,40) || !validRoleText(member.role_prompt,2000));
    if (invalid !== -1) {
      setGroupStatus(['角色标签最多 40 个字符，提示词最多 2000 个字符，两者均不能含空字符。']);
      const field = validRoleText(members[invalid].role_label,40) ? 'role_prompt' : 'role_label';
      $('work-group-members').children[invalid].querySelector(`[data-work-role-field="${field}"]`).focus();
      return;
    }
    groupSaving = true;
    syncGroupControls();
    let savedId;
    try {
      await groupRequest;
      const result = await (id ? work('group/update',{group_id:id,name,members}) : work('group/create',{name,members}));
      savedId = result.group_id;
      workGroups.set(savedId,result.group);
      setGroupStatus();
    } catch {
      setGroupStatus(['无法保存群组。']);
    } finally {
      groupSaving = false;
      showGroups();
    }
    if (savedId) closeGroupEditor(savedId,'apply');
  }
  async function removeGroup(id, name) {
    if (!confirm(uiText('删除群组「{name}」？',{name}))) return;
    groupSaving = true;
    syncGroupControls();
    let removed = false;
    try {
      await groupRequest;
      await work('group/remove',{group_id:id});
      workGroups.delete(id);
      removed = true;
      setGroupStatus();
    } catch {
      setGroupStatus(['无法删除群组。']);
    } finally {
      groupSaving = false;
      showGroups();
    }
    if (removed && groupEditor?.id === id) closeGroupEditor();
    if ($('work-members-panel').matches(':popover-open')) {
      ($('work-group-list').querySelector('button') || $('work-model-picker-btn')).focus();
    }
  }
  function toggleSet(set,key,checked) {
    if (checked) set.add(key); else set.delete(key);
    if (set === files) draftChanged('files');
    if (set === participants && !checked) {
      participantRoles.delete(key);
      const row = $('work-routes').querySelector(`[data-work-route="${CSS.escape(key)}"]`);
      if (row) {
        row.querySelector('[data-work-role-edit]').setAttribute('aria-expanded','false');
        const fields = row.querySelector('.work-route-role');
        fields.replaceChildren();
        fields.hidden = true;
        row.querySelector('.work-route-role-label').textContent = '';
      }
    }
    controls();
  }
  function workAvatar(model, sizePx, badgeInfo = null) {
    if (!window.weaverAvatars) return null;
    const style = (typeof preferences !== 'undefined' && preferences.avatarStyle === 'minimal') ? 'minimal' : 'ai-girls';
    const seatMatch = (typeof preferences !== 'undefined' && preferences.seats)
      ? Object.values(preferences.seats).find(s => s && s.model === model && s.image)
      : null;
    const seatImage = seatMatch && window.roundtableAvatar?.isImage?.(seatMatch.image) ? seatMatch.image : '';
    return window.weaverAvatars.createAvatarElement(document, {
      model: model || '',
      label: routeLabel(model || ''),
      seatImage,
      familyImages: typeof preferences !== 'undefined' ? preferences.familyAvatars : null,
      style,
      sizePx,
      badgeText: seatImage ? '' : (badgeInfo?.badgeText || ''),
      badgeColor: badgeInfo?.badgeColor || '',
    });
  }
  function jobFamilyBadges(record) {
    if (!window.weaverAvatars?.computeFamilyBadges) return new Map();
    const list = [];
    const seen = new Set();
    for (const c of record?.calls || []) {
      if (c.phase === 'proposal' && !seen.has(c.seat || c.model)) {
        seen.add(c.seat || c.model);
        const seatMatch = (typeof preferences !== 'undefined' && preferences.seats)
          ? Object.values(preferences.seats).find(s => s && s.model === c.model && s.image)
          : null;
        list.push({id: c.seat || c.model, model: c.model, hasSeatImage: Boolean(seatMatch)});
      }
    }
    return window.weaverAvatars.computeFamilyBadges(list);
  }
  function showRoutes() {
    const selectedArr = [...participants];
    const badges = window.weaverAvatars?.computeFamilyBadges
      ? window.weaverAvatars.computeFamilyBadges(selectedArr.map((m, i) => ({id: m, model: m, idx: i})))
      : new Map();
    $('work-routes').replaceChildren(...routes.map((route,index) => {
      const label = checkbox(routeLabel(route), participants.has(route), on => toggleSet(participants,route,on));
      label.querySelector('input').value = route;
      const av = workAvatar(route, 40, participants.has(route) ? badges.get(route) : null);
      if (av) label.insertBefore(av, label.querySelector('span'));
      const row = element('div');
      row.dataset.workRoute = route;
      const choice = element('div',undefined,'work-route-choice');
      const roleLabel = element('small',participantRoles.get(route)?.role_label,'work-route-role-label');
      roleLabel.id = `work-route-role-label-${index}`;
      const routeInput = label.querySelector('input');
      routeInput.setAttribute('aria-label',routeLabel(route));
      routeInput.setAttribute('aria-describedby',roleLabel.id);
      label.querySelector('span').append(roleLabel);
      const fields = element('div',undefined,'work-route-role');
      fields.id = `work-route-role-${index}`;
      fields.hidden = true;
      const edit = groupButton('设置角色',() => {
        fields.hidden = !fields.hidden;
        edit.setAttribute('aria-expanded',String(!fields.hidden));
        if (fields.hidden) return;
        if (!fields.childElementCount) {
          const member = participantRoles.get(route) || emptyMember(route);
          fields.append(...roleFields(member,() => {
            participantRoles.set(route,member);
            roleLabel.textContent = member.role_label;
          }));
        }
        fields.querySelector('input').focus();
      });
      edit.dataset.workRoleEdit = '';
      edit.hidden = !participants.has(route);
      edit.disabled = busy;
      edit.setAttribute('aria-label',uiText('设置 {model} 的角色',{model:routeLabel(route)}));
      edit.setAttribute('aria-controls',fields.id);
      edit.setAttribute('aria-expanded','false');
      choice.append(label,edit);
      row.append(choice,fields);
      return row;
    }));
    if (!routes.length) {
      const settings = element('button',uiText('配置模型供应商')); settings.type = 'button';
      settings.onclick = () => openSettings('providers');
      $('work-routes').append(uiText(catalogUnavailable ? '模型列表暂时无法加载。' : '暂无可用模型。'),settings);
      if (catalogUnavailable) {
        const retry = element('button',uiText('重试加载模型')); retry.type = 'button';
        retry.onclick = () => action(sync);
        $('work-routes').append(retry);
      }
    }
  }
  async function preview(path, line, target = 'popover') {
    if (!workspace) return;
    const version = ++previewVersion;
    try {
      const params = new URLSearchParams({path, workspace_id:workspace.id});
      const value = await work(`read?${params}`);
      if (version !== previewVersion) return;
      const box = $(target === 'tree' ? 'work-tree-preview' : 'work-preview');
      const titleEl = $(target === 'tree' ? 'work-tree-preview-title' : 'work-preview-title');
      const text = $(target === 'tree' ? 'work-tree-preview-text' : 'work-preview-text');
      titleEl.textContent = path;
      text.textContent = value.text;
      currentPreviewPath = path;
      if (target === 'tree') {
        previewedTreePath = path;
        syncTreePinButton();
      }
      box.hidden = false; box.open = true;
      text.scrollTop = 0;
      if (line) {
        const chunks = value.text.split(/(\r\n|[\n\r\u000b\u000c\u001c-\u001e\u0085\u2028\u2029])/);
        const index = (line - 1) * 2;
        if (chunks[index]?.length) {
          const mark = element('mark',chunks[index]);
          text.replaceChildren(chunks.slice(0,index).join(''),mark,chunks.slice(index+1).join(''));
          mark.scrollIntoView({block:'nearest'});
        }
        titleEl.focus({preventScroll:true});
      }
    } catch (error) { if (version === previewVersion) message(uiText(error.message)); }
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
        if (!refreshed) throw Error(uiText('文件已移动或暂时无法读取。'));
        if (files.size < 12) {
          refreshed.checked = true;
          toggleSet(files,detail.path,true);
        }
      });
    }
  });
  const dirCache = new Map();
  let activeCtxMenu = null;
  const DEFAULT_APP_OPEN_EXTS = new Set(['.docx', '.xlsx', '.pptx', '.pdf', '.png', '.jpg', '.jpeg', '.gif', '.webp']);
  const TEXT_OPEN_EXTS = new Set([
    '.txt', '.md', '.markdown', '.csv', '.tsv', '.json', '.jsonl', '.yaml', '.yml', '.toml', '.ini',
    '.xml', '.html', '.css', '.js', '.mjs', '.cjs', '.jsx', '.ts', '.tsx', '.py', '.go', '.rs', '.java',
    '.c', '.cpp', '.h', '.hpp', '.cs', '.rb', '.php', '.sql', '.sh', '.ps1', '.swift', '.kt', '.r',
    '.vue', '.svelte',
  ]);
  function closeCtxMenu() {
    if (activeCtxMenu) { activeCtxMenu.remove(); activeCtxMenu = null; }
  }
  function expandedDirsFor(projectId) {
    if (!projectId || typeof preferences === 'undefined') return new Set();
    const map = preferences.workExpandedDirs;
    const arr = (map && typeof map === 'object' && Array.isArray(map[projectId])) ? map[projectId] : [];
    return new Set(arr.filter(p => typeof p === 'string' && p));
  }
  function setDirExpanded(projectId, dirPath, isOpen) {
    if (!projectId || !dirPath || typeof preferences === 'undefined') return;
    const set = expandedDirsFor(projectId);
    if (isOpen) set.add(dirPath); else set.delete(dirPath);
    const trimmed = [...set].slice(0, 200);
    const next = Object.assign({}, (preferences.workExpandedDirs && typeof preferences.workExpandedDirs === 'object') ? preferences.workExpandedDirs : {});
    next[projectId] = trimmed;
    preferences.workExpandedDirs = next;
    if (typeof changed === 'function') changed();
    if (typeof savePreferences === 'function') void savePreferences();
  }
  async function loadDir(relPath = '', {force = false} = {}) {
    if (!workspace || !isTrusted(workspace.project_id)) return null;
    if (!force && dirCache.has(relPath)) return dirCache.get(relPath);
    const params = new URLSearchParams({workspace_id: workspace.id, path: relPath});
    const data = await work(`dir?${params}`);
    dirCache.set(relPath, data);
    if (!filePaths) filePaths = new Set();
    for (const entry of data.entries || []) {
      if (!entry.is_dir) filePaths.add(entry.path);
    }
    return data;
  }
  async function listFiles() {
    closeCtxMenu();
    if (!workspace || !isTrusted(workspace.project_id)) {
      dirCache.clear();
      filePaths = null;
      showFiles();
      return;
    }
    dirCache.clear();
    filePaths = new Set();
    await loadDir('', {force: true});
    const treeDetails = $('work-tree-details');
    if (treeDetails) treeDetails.open = true;
    const savedOpen = expandedDirsFor(workspace.project_id);
    for (const dirPath of savedOpen) {
      await loadDir(dirPath).catch(() => {});
    }
    showFiles();
  }
  function openTreeContextMenu(entry, x, y, triggerEl) {
    closeCtxMenu();
    const menu = document.createElement('div');
    menu.className = 'work-ctx-menu';
    menu.setAttribute('role', 'menu');
    const items = [];
    const addItem = (label, fn) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'work-ctx-item';
      btn.setAttribute('role', 'menuitem');
      btn.textContent = label;
      btn.onclick = () => { closeCtxMenu(); void fn(); triggerEl?.focus?.(); };
      menu.append(btn);
      items.push(btn);
    };
    if (!entry.is_dir) {
      addItem(uiText('预览'), () => preview(entry.path, undefined, 'tree'));
      const isPinned = files.has(entry.path);
      addItem(isPinned ? uiText('取消必须参考') : uiText('📌 设为必须参考'), () => {
        if (isPinned) {
          files.delete(entry.path);
          draftChanged('files');
          controls();
          showFiles();
        } else if (files.size < 12) {
          files.add(entry.path);
          draftChanged('files');
          controls();
          showFiles();
        } else {
          message(uiText('最多选择 12 个参考文件。'));
        }
      });
    }
    addItem(uiText('复制相对路径'), async () => {
      try { await navigator.clipboard.writeText(entry.path); message(uiText('已复制相对路径。')); }
      catch { message(entry.path); }
    });
    if (!browserPreview) {
      if (workspace?.root) {
        addItem(uiText('复制路径'), async () => {
          const full = `${workspace.root.replace(/[\\/]+$/, '')}\\${entry.path.replaceAll('/', '\\')}`;
          try { await navigator.clipboard.writeText(full); message(uiText('已复制完整路径。')); }
          catch { message(full); }
        });
      }
      addItem(uiText('在文件资源管理器中显示'), () => action(async () => {
        await work('reveal', {workspace_id: workspace.id, path: entry.path, action: 'reveal'});
      }));
      if (!entry.is_dir) {
        const dot = entry.name.lastIndexOf('.');
        const ext = dot >= 0 ? entry.name.slice(dot).toLowerCase() : '';
        if (DEFAULT_APP_OPEN_EXTS.has(ext)) {
          addItem(uiText('用默认程序打开'), () => action(async () => {
            await work('reveal', {workspace_id: workspace.id, path: entry.path, action: 'open'});
          }));
        } else if (TEXT_OPEN_EXTS.has(ext)) {
          addItem(uiText('用记事本打开'), () => action(async () => {
            await work('reveal', {workspace_id: workspace.id, path: entry.path, action: 'open'});
          }));
        }
      }
    }
    const parentDir = entry.is_dir ? entry.path : (entry.path.includes('/') ? entry.path.slice(0, entry.path.lastIndexOf('/')) : '');
    addItem(uiText('刷新此目录'), () => runExplorerTask(async () => {
      await loadDir(parentDir, {force: true});
      showFiles();
    }));

    document.body.append(menu);
    activeCtxMenu = menu;
    const rect = menu.getBoundingClientRect();
    const left = Math.max(8, Math.min(x, window.innerWidth - rect.width - 8));
    const top = Math.max(8, Math.min(y, window.innerHeight - rect.height - 8));
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;
    let idx = 0;
    items[0]?.focus();
    const onKey = ev => {
      if (ev.key === 'Escape') { ev.preventDefault(); closeCtxMenu(); triggerEl?.focus?.(); cleanup(); }
      else if (ev.key === 'ArrowDown') { ev.preventDefault(); idx = (idx + 1) % items.length; items[idx]?.focus(); }
      else if (ev.key === 'ArrowUp') { ev.preventDefault(); idx = (idx - 1 + items.length) % items.length; items[idx]?.focus(); }
    };
    const onDown = ev => { if (!menu.contains(ev.target)) { closeCtxMenu(); cleanup(); } };
    const cleanup = () => {
      document.removeEventListener('keydown', onKey, true);
      document.removeEventListener('pointerdown', onDown, true);
    };
    document.addEventListener('keydown', onKey, true);
    document.addEventListener('pointerdown', onDown, true);
  }
  function attachContextTriggers(el, entry) {
    el.addEventListener('contextmenu', ev => {
      ev.preventDefault();
      openTreeContextMenu(entry, ev.clientX, ev.clientY, el);
    });
    el.addEventListener('keydown', ev => {
      if (ev.key === 'ContextMenu' || (ev.shiftKey && ev.key === 'F10')) {
        ev.preventDefault();
        const r = el.getBoundingClientRect();
        openTreeContextMenu(entry, r.left + 12, r.bottom + 4, el);
      }
    });
    let pressTimer = null;
    el.addEventListener('touchstart', ev => {
      const touch = ev.touches?.[0];
      if (!touch) return;
      pressTimer = setTimeout(() => {
        openTreeContextMenu(entry, touch.clientX, touch.clientY, el);
      }, 500);
    }, {passive: true});
    const cancelPress = () => { if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; } };
    el.addEventListener('touchend', cancelPress);
    el.addEventListener('touchmove', cancelPress);
  }
  function buildLazyDirNodes(dirPath) {
    const data = dirCache.get(dirPath);
    if (!data) return [];
    const savedOpen = expandedDirsFor(workspace?.project_id);
    const items = [];
    for (const entry of data.entries || []) {
      if (entry.is_dir) {
        const details = element('details', undefined, 'work-tree-folder');
        details.dataset.dirPath = entry.path;
        if (savedOpen.has(entry.path)) {
          details.dataset.programmaticToggle = '1';
          details.open = true;
        }
        const summary = element('summary', entry.name);
        summary.title = entry.path;
        attachContextTriggers(summary, entry);
        const children = element('div', undefined, 'work-tree-children');
        if (details.open && dirCache.has(entry.path)) {
          children.append(...buildLazyDirNodes(entry.path));
        }
        details.addEventListener('toggle', () => {
          if (details.dataset.programmaticToggle === '1') {
            delete details.dataset.programmaticToggle;
            return;
          }
          if (!details.isConnected) return;
          setDirExpanded(workspace?.project_id, entry.path, details.open);
          if (details.open) {
            if (!dirCache.has(entry.path)) {
              children.replaceChildren(element('p', uiText('加载中…'), 'work-dir-truncated'));
              void loadDir(entry.path).then(() => {
                children.replaceChildren(...buildLazyDirNodes(entry.path));
              }).catch(err => {
                children.replaceChildren(element('p', err.message, 'work-dir-truncated'));
              });
            } else if (!children.childElementCount) {
              children.replaceChildren(...buildLazyDirNodes(entry.path));
            }
          }
        });
        details.append(summary, children);
        items.push(details);
      } else {
        const row = element('div', undefined, 'work-tree-file');
        const pinned = files.has(entry.path);
        const nameBtn = element('button', pinned ? `📌 ${entry.name}` : entry.name, 'work-tree-name');
        nameBtn.type = 'button'; nameBtn.title = entry.path;
        nameBtn.dataset.path = entry.path;
        if (pinned) nameBtn.dataset.pinned = 'true';
        nameBtn.onclick = () => preview(entry.path, undefined, 'tree');
        attachContextTriggers(nameBtn, entry);
        row.append(nameBtn);
        items.push(row);
      }
    }
    if (data.truncated) {
      items.push(element('p', uiText('此目录条目过多，只显示前 2000 项'), 'work-dir-truncated'));
    }
    return items;
  }
  let currentPreviewPath = '';
  let narrowExplorerOpen = false;
  const EXPLORER_MIN = 220, EXPLORER_MAX = 560, EXPLORER_DEFAULT = 300;
  function isNarrowExplorer() { return window.innerWidth < 900; }
  function explorerOpenPref() {
    return typeof preferences === 'undefined' || preferences.workExplorerOpen !== false;
  }
  function explorerCurrentlyOpen() {
    return Boolean(workspace) && (isNarrowExplorer() ? narrowExplorerOpen : explorerOpenPref());
  }
  function explorerWidthPref() {
    const raw = typeof preferences !== 'undefined' ? Number(preferences.workExplorerWidth) : NaN;
    return Number.isFinite(raw) ? Math.round(Math.max(EXPLORER_MIN, Math.min(EXPLORER_MAX, raw))) : EXPLORER_DEFAULT;
  }
  function syncExplorerState() {
    const projEl = $('work-explorer-project');
    if (projEl) projEl.textContent = workspace?.name || '';
    const open = explorerCurrentlyOpen();
    $('work-tree-pane').hidden = !open;
    $('work-view')?.classList.toggle('explorer-closed', !open);
    const toggleBtn = $('work-explorer-toggle');
    if (toggleBtn) {
      toggleBtn.hidden = !workspace;
      toggleBtn.setAttribute('aria-pressed', String(open));
    }
    const backdrop = $('work-explorer-backdrop');
    if (backdrop) backdrop.hidden = !(open && isNarrowExplorer());
    const w = explorerWidthPref();
    $('work-view')?.style.setProperty('--work-explorer-width', `${w}px`);
    $('work-explorer-resizer')?.setAttribute('aria-valuenow', String(w));
  }
  function setExplorerOpen(next, persist = true) {
    if (isNarrowExplorer()) {
      narrowExplorerOpen = Boolean(next);
      syncExplorerState();
      return;
    }
    if (typeof preferences !== 'undefined') preferences.workExplorerOpen = Boolean(next);
    syncExplorerState();
    if (persist) saveWorkAutoPrefs({workExplorerOpen: Boolean(next)});
  }
  function setExplorerWidth(w, persist = true) {
    const clamped = Math.round(Math.max(EXPLORER_MIN, Math.min(EXPLORER_MAX, w)));
    if (typeof preferences !== 'undefined') preferences.workExplorerWidth = clamped;
    syncExplorerState();
    if (persist) saveWorkAutoPrefs({workExplorerWidth: clamped});
  }
  async function runExplorerTask(fn) {
    try {
      await fn();
    } catch (error) {
      message(uiText(error?.message || String(error)));
    }
  }
  async function locateCurrentFile() {
    if (!workspace || !currentPreviewPath) return;
    if (!explorerOpenPref()) setExplorerOpen(true);
    const parts = currentPreviewPath.split('/');
    let acc = '';
    for (let i = 0; i < parts.length - 1; i++) {
      acc = acc ? `${acc}/${parts[i]}` : parts[i];
      await loadDir(acc);
      setDirExpanded(workspace.project_id, acc, true);
    }
    showFiles();
    for (const el of $('work-tree').querySelectorAll('.work-tree-name.is-located')) el.classList.remove('is-located');
    const target = $('work-tree').querySelector(`.work-tree-name[data-path="${CSS.escape(currentPreviewPath)}"]`);
    if (target) {
      target.classList.add('is-located');
      target.scrollIntoView({block: 'nearest'});
      target.focus();
    }
  }
  $('work-explorer-toggle')?.addEventListener('click', () => setExplorerOpen(!explorerCurrentlyOpen()));
  $('work-explorer-close')?.addEventListener('click', () => setExplorerOpen(false));
  $('work-explorer-backdrop')?.addEventListener('click', () => setExplorerOpen(false));
  $('work-explorer-refresh')?.addEventListener('click', () => void runExplorerTask(async () => { await listFiles(); }));
  $('work-explorer-collapse')?.addEventListener('click', () => {
    if (!workspace) return;
    for (const d of $('work-tree').querySelectorAll('details.work-tree-folder')) {
      if (d.open) {
        d.dataset.programmaticToggle = '1';
        d.open = false;
      }
    }
    if (typeof preferences !== 'undefined' && workspace.project_id) {
      const next = Object.assign({}, (preferences.workExpandedDirs && typeof preferences.workExpandedDirs === 'object') ? preferences.workExpandedDirs : {});
      next[workspace.project_id] = [];
      preferences.workExpandedDirs = next;
      saveWorkAutoPrefs({workExpandedDirs: next});
    }
  });
  $('work-explorer-locate')?.addEventListener('click', () => void runExplorerTask(locateCurrentFile));
  const explorerResizer = $('work-explorer-resizer');
  if (explorerResizer) {
    let dragging = false;
    explorerResizer.addEventListener('pointerdown', event => {
      dragging = true;
      explorerResizer.classList.add('dragging');
      explorerResizer.setPointerCapture?.(event.pointerId);
      event.preventDefault();
    });
    explorerResizer.addEventListener('pointermove', event => {
      if (!dragging) return;
      setExplorerWidth(window.innerWidth - event.clientX, false);
    });
    const finishDrag = event => {
      if (!dragging) return;
      dragging = false;
      explorerResizer.classList.remove('dragging');
      explorerResizer.releasePointerCapture?.(event.pointerId);
      setExplorerWidth(explorerWidthPref(), true);
    };
    explorerResizer.addEventListener('pointerup', finishDrag);
    explorerResizer.addEventListener('pointercancel', finishDrag);
    explorerResizer.addEventListener('dblclick', () => setExplorerWidth(EXPLORER_DEFAULT, true));
    explorerResizer.addEventListener('keydown', event => {
      const cur = explorerWidthPref();
      if (event.key === 'ArrowLeft') { event.preventDefault(); setExplorerWidth(cur + 20, true); }
      else if (event.key === 'ArrowRight') { event.preventDefault(); setExplorerWidth(cur - 20, true); }
      else if (event.key === 'Home') { event.preventDefault(); setExplorerWidth(EXPLORER_MIN, true); }
      else if (event.key === 'End') { event.preventDefault(); setExplorerWidth(EXPLORER_MAX, true); }
    });
  }
  window.addEventListener('resize', syncExplorerState);
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.shiftKey && !event.altKey && event.key.toLowerCase() === 'e') {
      if (!$('work-view')?.hidden && workspace) {
        event.preventDefault();
        setExplorerOpen(!explorerCurrentlyOpen());
      }
    }
  });
  function showFiles() {
    const trusted = workspace && isTrusted(workspace.project_id);
    syncExplorerState();
    if (!workspace) {
      $('work-files').textContent = uiText('先选择工作目录。');
      $('work-tree').replaceChildren();
      return;
    }
    if (!trusted) {
      $('work-files').textContent = uiText('未信任，无法浏览文件');
      const box = element('div',undefined,'work-tree-untrusted');
      const retry = element('button',uiText('信任此文件夹'));
      retry.id = 'work-trust-retry'; retry.type = 'button';
      retry.onclick = () => action(async () => {
        if (await ensureProjectTrust(workspace.project_id,{forcePrompt:true})) await listFiles();
      });
      box.append(element('p',uiText('未信任，无法浏览文件')),retry);
      $('work-tree').replaceChildren(box);
      return;
    }
    $('work-files').replaceChildren(...Array.from(filePaths || [], path => {
      const row = element('div',undefined,'work-file-row');
      const button = element('button',uiText('预览')); button.type = 'button';
      button.setAttribute('aria-label',uiText('预览 {path}',{path}));
      button.onclick = () => preview(path);
      row.append(checkbox(path,files.has(path),on => toggleSet(files,path,on)),button); return row;
    }));
    const rootData = dirCache.get('');
    if (!rootData?.entries?.length) {
      $('work-files').textContent = uiText('目录中没有支持的文件。');
      $('work-tree').replaceChildren(element('p',uiText('目录中没有支持的文件。'),'work-tree-untrusted'));
    } else {
      $('work-tree').replaceChildren(...buildLazyDirNodes(''));
    }
  }
  async function refreshComposer({promptTrust = true} = {}) {
    try {
      if (workspace && promptTrust) await ensureProjectTrust(workspace.project_id);
      await listFiles();
    } finally {
      await restoreDraft();
    }
  }
  function showJobModels(record) {
    participants.clear();
    participantRoles.clear();
    for (const call of record.calls) if (call.phase === 'proposal' && routes.includes(call.model)) participants.add(call.model);
    showRoutes();
  }
  function showFolder() {
    $('work-folder').textContent = workspace?.name || uiText('选择目录…');
    $('work-folder').title = workspace ? uiText('当前项目：{project}。点击切换。',{project:workspace.name}) : uiText('选择本机目录');
  }
  function showWorkspace(status) {
    const previousWorkspace = workspace;
    const changed = status.workspace?.id !== workspace?.id;
    workspace = status.workspace;
    selectDraft(draftKey(workspace,status.job));
    browserPreview = status.browser_preview === true;
    if (browserPreview) permission = READ_ONLY;
    showFolder();
    $('work-local-search').hidden = !workspace;
    if (changed) {
      filePaths = null;
      picks.clear(); lastSubmission = null; ++previewVersion;
      $('work-files').replaceChildren(); $('work-preview').hidden = true; $('work-preview-text').textContent = '';
      $('work-tree').replaceChildren(); $('work-tree-preview').hidden = true; $('work-tree-preview-text').textContent = '';
      $('work-tree-pane').hidden = !workspace;
      document.dispatchEvent(new Event('work:workspace-change'));
    }
    if (status.job && (changed || threadId(status.job) !== threadId(job))) showJobModels(status.job);
    showJob(status.job);
    if (workspace?.warning) message(uiText(workspace.warning));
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
      host.append(element('p',uiText('改动范围较大，请展开完整文件对照。')));
      return;
    }
    if (!rows.length) {
      host.append(element('p',uiText(change.original === null ? '新建空文件。' : '没有逐行改动。')));
      return;
    }
    const list = element('ul',undefined,'work-line-diff');
    list.setAttribute('aria-label',uiText('逐行差异'));
    for (const {kind,number,text} of rows.slice(0,240)) {
      const added = kind === 'added';
      const row = element('li',undefined,`work-line-${kind}`);
      const label = element('span',`${added ? '+' : '−'} ${number}`,'work-line-number');
      label.setAttribute('aria-label',uiText(added ? '新增第 {line} 行' : '删除第 {line} 行',{line:number}));
      const ending = text.endsWith('\r\n') ? 'CRLF' : text.endsWith('\n') ? 'LF' : text.endsWith('\r') ? 'CR' : uiText('无末尾换行');
      row.append(label,element('code',text.replace(/(?:\r\n|\r|\n)$/,'')),element('small',ending)); list.append(row);
    }
    host.append(list);
    if (rows.length > 240) host.append(element('p',uiText('只显示前 240 条逐行改动，完整内容见下方。')));
  }
  function appendDiff(parent, change) {
    const summary = element('div');
    const full = element('details'); full.append(element('summary',uiText('完整原文与提案')));
    const diff = element('div',undefined,'work-diff');
    const proposed = change.delete ? uiText('work.delete.preview') : change.text;
    for (const [title,text] of [['原文',change.original ?? uiText('（新建文件）')],['提案',proposed]]) {
      const side = element('div'); side.append(element('strong',uiText(title)),element('pre',text)); diff.append(side);
    }
    full.append(diff); parent.append(summary,full);
    function show() {
      if (!parent.open) return;
      parent.removeEventListener('toggle',show);
      renderChangedLines(summary,change);
    }
    parent.addEventListener('toggle',show);
  }
  function canApplyChange(change, latest) {
    return !change.applied && (!latest || (latest.intermediate && latest.applied_sha256 === change.expected_sha256));
  }
  function changesView() {
    const groups = new Map();
    for (const c of job.permission === READ_ONLY ? [] : job.changes) {
      const key = pathKey(c.path);
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(c);
    }
    const host = $('work-changes');
    const opened = new Map(Array.from(host.querySelectorAll('[data-change-id][open]'), panel =>
      [panel.dataset.changeId,panel.querySelector('details').open]));
    host.replaceChildren();
    if (!groups.size && job.permission !== READ_ONLY) host.textContent = uiText(active() ? '等待成员提交改动。' : '没有待写入的改动。');
    for (const choices of groups.values()) {
      const path = choices[0].path;
      const group = element('section',undefined,'work-change'); group.append(element('h3',path));
      const written = choices.findLast(c => c.applied);
      const pending = choices.filter(c => canApplyChange(c,written));
      group.toggleAttribute('data-pending-write',Boolean(pending.length));
      if (!pending.some(c => c.id === picks.get(path))) picks.delete(path);
      if (written) {
        const status = written.delete ? 'work.delete.applied' : written.auto_applied ? '已自动写入 {project} / {path}' : '已写入 {project} / {path}';
        const note = element('p',uiText(status,{project:workspace.name,path}));
        group.append(note);
        if (!browserPreview && !written.undone) {
          const undoBtn = element('button', uiText('撤销'), 'work-undo-btn');
          undoBtn.type = 'button';
          undoBtn.disabled = active() || busy;
          undoBtn.onclick = () => void action(async () => {
            const next = await work('undo', {workspace_id: workspace.id, job_id: job.id, change_id: written.id});
            showJob(next);
            if (written.delete) await listFiles();
            message(uiText(written.delete ? 'work.delete.restored' : '已撤销「{path}」的写入。',{path}));
          });
          group.append(undoBtn);
        }
      }
      if (pending.some(c => c.auto_blocked_reason || c.needs_manual_review)) {
        const reason = uiText(pending.find(c => c.auto_blocked_reason)?.auto_blocked_reason || '包含需要人工检查的内容，已退回逐项确认。');
        group.append(element('p', `${uiText('需人工检查')}：${reason}`, 'work-fallback-note'));
      } else if (pending.some(c => c.conflict)) group.append(element('p',uiText('内容冲突，请核对差异并选择一个版本。')));
      const options = [];
      const changeBadges = jobFamilyBadges(job);
      for (const c of choices) {
        const operation = c.delete ? [uiText(c.applied ? 'work.delete.done' : 'work.delete.proposed')] : c.applied ? [uiText('已写入')] : [];
        const label = checkbox([phaseLabel(c.phase),routeLabel(c.model),...operation].join(' · '),picks.get(path) === c.id,on => {
          if (on) picks.set(path,c.id); else picks.delete(path);
          for (const [input,id] of options) input.checked = picks.get(path) === id;
          controls();
        });
        const av = workAvatar(c.model, 28, changeBadges.get(c.seat) || changeBadges.get(c.model));
        if (av) label.insertBefore(av, label.querySelector('span'));
        const input = label.querySelector('input'); input.value = c.id;
        input.toggleAttribute('data-pending-change',pending.includes(c));
        input.disabled = !input.hasAttribute('data-pending-change') || active() || busy;
        options.push([input,c.id]);
        const details = element('details'); details.append(element('summary',uiText('查看文件改动')));
        details.dataset.changeId = c.id;
        appendDiff(details,c);
        if (opened.has(c.id)) { details.open = true; details.querySelector('details').open = opened.get(c.id); }
        group.append(label,details);
      }
      host.append(group);
    }
  }
  function retryProposal(seat) {
    if (!job?.retryable_seats?.includes(seat)) return;
    void action(async () => {
      const path = `jobs/${encodeURIComponent(job.id)}`;
      const clientId = crypto.randomUUID().replaceAll('-','');
      let next;
      try {
        next = await work(`${path}/retry`,{seat_ids:[seat],client_id:clientId});
      } catch (error) {
        // The server may have started this retry before its response was lost.
        const current = await work(path).catch(() => null);
        if (current) showJob(current);
        throw error;
      }
      showJob(next);
    });
  }
  function callError(call) {
    if (window.weaverI18n.language !== 'en') return uiText(call.error);
    if (!call.error_status) {
      const legacy = /^(ChatGPT |服务商)请求失败（HTTP (\d{3})）。$/.exec(call.error);
      if (!legacy) return uiText(call.error);
      const service = legacy[1] === 'ChatGPT ' ? 'ChatGPT' : uiText('直连服务商');
      return uiText('{service}请求失败（HTTP {status}）。',{service,status:legacy[2]});
    }
    const service = uiText(call.model.startsWith('direct/') ? '直连服务商' : 'Magpie 本机网关');
    const parts = [uiText('{service}请求失败（HTTP {status}）。',{service,status:call.error_status}),
                   uiText(providerErrorDetails[call.error_code] || '请检查服务设置后重试。')];
    if (call.retry_after_s > 0) parts.push(uiText('建议等待 {seconds} 秒。',{seconds:call.retry_after_s}));
    return parts.join(' ');
  }
  function appendWorkMessageActions(host, {speaker, text: bodyText, pinKey, threadId: tid, title}) {
    if (!host || !bodyText) return;
    const bar = element('div', undefined, 'message-actions');
    const copyBtn = element('button', uiText('复制'));
    copyBtn.type = 'button';
    copyBtn.onclick = async () => {
      try { await navigator.clipboard.writeText(bodyText); message(uiText('已复制')); }
      catch { message(uiText('复制失败')); }
    };
    const quoteBtn = element('button', uiText('引用'));
    quoteBtn.type = 'button';
    quoteBtn.onclick = () => {
      const box = $('work-task');
      if (!box) return;
      const quoted = bodyText.split('\n').map(line => `> ${line}`).join('\n');
      const prefix = box.value.trim() ? `${box.value}\n\n` : '';
      box.value = `${prefix}> ${speaker}\n${quoted}\n\n`;
      box.dispatchEvent(new Event('input'));
      box.focus();
    };
    const saveBtn = element('button', uiText('保存为作品'));
    saveBtn.type = 'button';
    saveBtn.onclick = () => {
      if (!tid || !window.roundtableArtifacts?.saveWork) return;
      void window.roundtableArtifacts.saveWork({threadId: tid, title: title || speaker, text: bodyText});
    };
    const pinnedSet = new Set(job?.pinned_messages || []);
    const isPinned = pinKey ? pinnedSet.has(pinKey) : false;
    const pinBtn = element('button', uiText(isPinned ? '取消置顶' : '置顶'));
    pinBtn.type = 'button';
    pinBtn.dataset.workPin = pinKey || '';
    pinBtn.setAttribute('aria-pressed', String(isPinned));
    pinBtn.onclick = () => {
      if (!workspace || !pinKey) return;
      void action(async () => {
        const next = await work('pin-message', {workspace_id: workspace.id, key: pinKey, pinned: !isPinned});
        showJob(next, true);
      });
    };
    bar.append(copyBtn, quoteBtn, saveBtn, pinBtn);
    host.append(bar);
  }
  window.weaverWorkActions = {append: appendWorkMessageActions};
  function agentReply(call, retryable = false, badgeInfo = null, turnMeta = null) {
    const reply = element('article',undefined,'work-call');
    const author = element('div',undefined,'work-byline');
    const phase = [phaseLabel(call.phase)];
    if (call.phase === 'discussion' && call.round) phase.push(uiText('第 {round} 轮',{round:call.round}));
    phase.push(statusLabel(call.status));
    const av = workAvatar(call.model, 32, badgeInfo);
    if (av) author.append(av);
    author.append(element('strong',routeLabel(call.model)),element('span',phase.join(' · '),'work-meta'));
    if (call.phase === 'review' && (call.vote?.stance === 'approve' || call.vote?.stance === 'revise')) {
      const target = turnMeta?.calls.find(candidate => candidate.phase === 'proposal' && candidate.seat === call.vote.seat);
      if (target) {
        const vote = uiText(`work.reviewVote.${call.vote.stance}`, {model:routeLabel(target.model)});
        author.append(element('span',vote,'work-meta work-review-vote'));
      }
    }
    if (call.phase === 'proposal' && call.status === 'completed' && Object.keys(turnMeta?.vote_summary || {}).length) {
      const {approve = 0, revise = 0} = turnMeta.vote_summary[call.seat] || {};
      author.append(element('span',uiText('work.voteSummary',{approve,revise}),'work-meta work-vote-summary'));
    }
    reply.append(author);
    if (call.thinking) {
      const tb = window.weaverStepTimeline?.createThinkingBlock(call.thinking, {open: call.status === 'running'});
      if (tb) reply.append(tb);
    }
    if (call.status === 'running' && call.stream_reset) {
      reply.append(element('p', `${call.stream_reset}…`, 'work-stream-status'));
    } else if (call.status === 'running' && (call.stream_chars || call.stream_summary)) {
      const chars = Number(call.stream_chars) || 0;
      const charText = chars >= 1000 ? `${(chars / 1000).toFixed(1)}k 字` : `${chars} 字`;
      reply.append(element('p', `正在撰写方案…已生成 ${charText}`, 'work-stream-status'));
      if (call.stream_summary) {
        reply.append(element('p', call.stream_summary, 'work-stream-summary'));
      }
    }
    const hl = typeof preferences === 'undefined' || preferences.chatHighlights !== false;
    if (call.error || call.summary) {
      const answer = element('div',undefined,'work-answer');
      answer.append(call.error ? callError(call) : window.roundtableMarkdown.render(call.summary, {highlights: hl}));
      reply.append(answer);
    }
    if (call.usage) {
      const usage = uiText('输入 {input} · 输出 {output} tokens',call.usage);
      reply.append(element('small',usage + (call.usage.estimated ? uiText('（估算）') : ''),'work-meta'));
    }
    if (call.summary && call.status === 'completed') {
      const pinKey = `${turnMeta?.id || job?.id || 't'}:${call.seat || call.model}:${call.phase || ''}:${call.round || 0}`;
      appendWorkMessageActions(reply, {
        speaker: routeLabel(call.model),
        text: call.summary,
        pinKey,
        threadId: threadId(job) || turnMeta?.id || '',
        title: turnMeta?.task || job?.task || routeLabel(call.model),
      });
    }
    if (retryable) {
      const retry = element('button',uiText('重试提案'));
      retry.type = 'button'; retry.dataset.workRetry = '';
      retry.title = uiText('使用原始任务及当时共享的文件和路径再次调用此模型。');
      retry.setAttribute('aria-label',uiText('重试 {model} 的提案',{model:routeLabel(call.model)}));
      retry.onclick = () => retryProposal(call.seat);
      reply.append(retry);
    }
    return reply;
  }
  function appendExchanges(round, turn, retryableSeats = []) {
    const directions = [...(turn.directions || [])];
    const single = turn.calls.filter(call => call.phase === 'proposal' && call.status === 'completed').length === 1;
    const directionBubble = decision => {
      const direction = uiText(single ? '回答并继续' : decision.rounds ? '再讨论 {rounds} 轮' : '现在汇总',decision);
      return element('p',`${uiText('用户')} · ${direction}${decision.text ? `\n${decision.text}` : ''}`,'work-user');
    };
    const badges = jobFamilyBadges(turn);
    let previousRound;
    for (const call of turn.calls || []) {
      const next = directions[0];
      const beginsRound = call.phase === 'discussion' && previousRound !== call.round;
      if (next && ((beginsRound && call.round > next.after_round) || call.phase === 'synthesis')) round.append(directionBubble(directions.shift()));
      if (call.phase === 'discussion') previousRound = call.round;
      if (call.phase !== 'synthesis' || call.status !== 'completed' || !turn.conclusion) {
        const badgeInfo = badges.get(call.seat) || badges.get(call.model) || null;
        round.append(agentReply(call,call.phase === 'proposal' && call.status === 'failed' && retryableSeats.includes(call.seat), badgeInfo, turn));
      }
      if (call.question && !turn.decision?.questions.some(q => q.model === call.model && q.text === call.question)) {
        round.append(element('p',call.question,'work-answer'));
      }
    }
    for (const decision of directions) round.append(directionBubble(decision));
  }
  function priorTurn(turn) {
    const round = element('article'); round.setAttribute('aria-label',uiText('之前的轮次'));
    const prompt = element('p',turn.task,'work-user'); prompt.setAttribute('aria-label',uiText('用户消息'));
    round.append(prompt); appendExchanges(round, turn);
    if (turn.conclusion) {
      const single = turn.calls.filter(call => call.phase === 'proposal' && call.status === 'completed').length === 1;
      round.append(agentReply({model:turn.conclusion.model,phase:single ? '任务结果' : 'synthesis',status:'completed',summary:turn.conclusion.text}, false, null, turn));
    }
    const latestByPath = new Map((turn.changes || []).filter(change => change.applied).map(change => [pathKey(change.path),change]));
    for (const change of turn.changes || []) {
      const details = element('details',undefined,'work-change');
      details.dataset.priorChange = change.id;
      const pending = canApplyChange(change,latestByPath.get(pathKey(change.path)));
      const status = change.delete ? (change.applied ? 'work.delete.done' : 'work.delete.proposed') : change.applied ? '已写入' : pending ? '未写入' : '已选其他版本';
      details.append(element('summary',`${change.path} · ${phaseLabel(change.phase)} · ${routeLabel(change.model)} · ${uiText(status)}`));
      appendDiff(details,change);
      if (pending && turn.permission !== READ_ONLY) {
        const button = element('button',uiText(change.delete ? 'work.delete.apply' : '写入此版本'),'work-primary'); button.type = 'button';
        button.dataset.priorWrite = '';
        button.onclick = () => applySelected(turn.id,[change.id]);
        details.append(button);
      }
      round.append(details);
    }
    return round;
  }
  function showThreadUsage(record) {
    const el = $('work-thread-usage');
    if (!el) return;
    const u = record?.thread_usage;
    if (!record || !u || !u.calls) {
      el.hidden = true;
      el.textContent = '';
      return;
    }
    const est = u.estimated ? uiText('（估算）') : '';
    el.textContent = `本对话：输入 ${u.input.toLocaleString()} · 输出 ${u.output.toLocaleString()} tokens · ${u.calls} 次调用${est}`;
    el.hidden = false;
  }
  const workStepsCtrl = window.weaverStepTimeline?.createController($('work-step-timeline'));
  const preparationCtrl = window.weaverStepTimeline?.createController($('work-prep-timeline'));
  function localizeToolStep(step) {
    const command = /^运行命令：(.*)$/.exec(step.text);
    if (command) {
      if (step.state === 'running') {
        return uiText('work.commandStep.running',{label:command[1].slice(0,-1)});
      }
      const result = /^(.*) · (.*)$/.exec(command[1]);
      if (result) {
        const exit = /^退出码 (-?\d+)$/.exec(result[2]);
        return uiText('work.commandStep.result',{
          label:result[2] === '未找到此命令' && result[1] === '未知命令' ? uiText(result[1]) : result[1],
          result:exit ? uiText('work.commandStep.exit',{code:exit[1]}) : uiText(result[2]),
        });
      }
    }
    const write = /^提交文件改动：(.*)$/.exec(step.text);
    if (write) {
      if (step.state === 'running') return uiText('work.writeStep.running',{paths:write[1].slice(0,-1)});
      const result = /^(.*?) · (.*)$/.exec(write[1]);
      if (result) {
        const details = result[2].split('；').map(detail => {
          if (detail.startsWith('已写入 ')) return uiText('work.writeStep.written',{path:detail.slice('已写入 '.length)});
          const pending = /^(.*) 已记录为待确认，尚未写入磁盘(?:（(.*)）)?$/.exec(detail);
          if (!pending) return uiText(detail);
          const text = uiText('work.writeStep.pending',{path:pending[1]});
          return pending[2] ? `${text} (${uiText(pending[2])})` : text;
        });
        return uiText('work.writeStep.result',{paths:result[1],result:details.join('; ')});
      }
    }
    return step.text;
  }
  function localizeWorkStep(step) {
    if (step.id?.startsWith('tool-') && window.weaverI18n.language === 'en') {
      return {...step,text:localizeToolStep(step)};
    }
    if (step.id !== 'split-task') return step;
    const generated = /^已为 (\d+) 位成员规划分工(?:，其中 (\d+) 位因上下文超限未应用分工)?$/.exec(step.text);
    if (generated) {
      const [,count,skipped] = generated;
      return {...step,text:uiText(skipped ? 'work.splitStep.limit' : 'work.splitStep.generated',{count,skipped})};
    }
    if (step.text === '正在规划分工…') return {...step,text:uiText('work.splitStep.running')};
    if (step.text === '未生成分工，按原任务进行') return {...step,text:uiText('work.splitStep.skipped')};
    return step;
  }
  function showJob(next, localize = false) {
    const prior = job, changed = prior?.id !== next?.id;
    const scroll = $('work-scroll');
    const follow = changed || scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 48;
    if (changed) picks.clear();
    job = next; $('work-results').hidden = !job; $('work-empty').hidden = !!job;
    $('work-title').textContent = job?.turns?.[0]?.task || job?.task || uiText('新工作对话');
    if ($('work-export')) $('work-export').hidden = !job;
    if ($('work-fork')) {
      $('work-fork').hidden = !job;
      $('work-fork').disabled = busy || active();
    }
    showThreadUsage(job);
    if (job) {
      workStepsCtrl?.render((job.steps || []).map(localizeWorkStep), {active: active()});
      if (changed || localize || JSON.stringify(prior?.turns) !== JSON.stringify(job.turns)) {
        const opened = new Set(Array.from($('work-turns').querySelectorAll('[data-prior-change][open]'), panel => panel.dataset.priorChange));
        $('work-turns').replaceChildren(...(job.turns || []).map(priorTurn));
        for (const panel of $('work-turns').querySelectorAll('[data-prior-change]')) panel.open = opened.has(panel.dataset.priorChange);
      }
      $('work-job-task').textContent = job.task;
      const autoNote = job.auto_selected_files?.length ? `本次参考：${job.auto_selected_files.join('、')}（自动选择）` : '';
      const progress = [phaseLabel(job.phase),statusLabel(job.status)];
      if (autoNote) progress.push(autoNote);
      if (job.restored) progress.unshift(uiText('已恢复对话'));
      showWebResearch(job);
      syncWorkWebToggle();
      if (job.persisted === false) progress.push(uiText('仅本次可用'));
      if (job.context_truncated) progress.push(uiText('参考资料已截断'));
      $('work-progress').textContent = progress.join(' · ');
      if (changed || localize || prior?.decision?.id !== job.decision?.id || Boolean(prior?.conclusion) !== Boolean(job.conclusion) ||
          JSON.stringify(prior?.calls) !== JSON.stringify(job.calls) || JSON.stringify(prior?.retryable_seats) !== JSON.stringify(job.retryable_seats) ||
          JSON.stringify(prior?.pinned_messages) !== JSON.stringify(job.pinned_messages) ||
          JSON.stringify(prior?.vote_summary) !== JSON.stringify(job.vote_summary)) {
        $('work-agents').replaceChildren(); appendExchanges($('work-agents'),job,job.retryable_seats);
      }
      if (changed || localize || prior?.status !== job.status || JSON.stringify(prior?.changes) !== JSON.stringify(job.changes)) changesView();
    } else {
      workStepsCtrl?.clear();
      showWebResearch(null);
      syncWorkWebToggle();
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
      if (draft !== undefined) completeDraft(next,draft);
      showJob(next);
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
      } catch (error) { if (version === pollVersion) { message(uiText(error.message)); $('work-refresh').hidden = false; return; } }
      if (version === pollVersion) poll();
    },700);
  }
  async function action(fn) {
    if (busy) return;
    busy = true; stopPoll(); controls(); message(''); $('work-refresh').hidden = true;
    try { await fn(); }
    catch (error) { message(uiText(error.message)); $('work-refresh').hidden = false; }
    finally {
      busy = false;
      for (const input of $('work-changes').querySelectorAll('input')) {
        input.disabled = active() || !input.hasAttribute('data-pending-change');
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
      await refreshComposer();
    };
    const [navigation, catalog] = await Promise.allSettled([local(),json('/api/models')]);
    const wasUnavailable = catalogUnavailable;
    catalogUnavailable = catalog.status === 'rejected';
    routes = catalogUnavailable ? [] : catalog.value.models;
    for (const route of participants) {
      if (!routes.includes(route)) {
        participants.delete(route);
        participantRoles.delete(route);
      }
    }
    if (job && (wasUnavailable || workspace?.id !== previousWorkspace || threadId(job) !== previousThread)) showJobModels(job);
    else showRoutes();
    if (groupEditor) showGroupEditor();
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
    if (on) { drawer(false); sidebar(false); sizeDraft(); void action(sync); }
    else { flushDraft(); stopPoll(); }
  }
  document.addEventListener('visibilitychange',() => { if (document.hidden) flushDraft(); });
  window.addEventListener('pagehide',flushDraft);
  $('mode-chat').onclick = () => mode(false); $('mode-work').onclick = () => mode(true);
  $('work-sidebar-toggle').onclick = () => sidebar(true,$('work-close-sidebar'));
  $('work-close-sidebar').onclick = () => sidebar(false,$('work-sidebar-toggle'));
  for (const id of ['work-settings','work-heading-settings']) {
    $(id).onclick = () => { closeWorkMenus(); sidebar(false); openSettings('providers',true); };
  }
  narrow.addEventListener('change',() => { placeModeSwitch(); sidebar(false); });
  const syncTreeCollapse = () => { $('work-tree-details').open = !narrowTree.matches; };
  syncTreeCollapse();
  narrowTree.addEventListener('change',syncTreeCollapse);
  $('work-view').addEventListener('keydown',event => {
    if (event.key === 'Escape' && $('work-view').classList.contains('work-sidebar-open')) sidebar(false,$('work-sidebar-toggle'));
  });
  document.addEventListener('work:replacement-status', ({detail:state}) => {
    if (!busy && workspace && job && state.workspace?.id === workspace.id && threadId(state.job) === threadId(job)) {
      showJob(state.job);
      poll();
    }
  });
  $('work-refresh').onclick = () => action(sync);
  $('preferences').addEventListener('close',() => { if (visible()) void action(sync); });
  $('work-pick').onclick = () => action(async () => {
    closeWorkMenus();
    const next = await work('pick',{});
    if (next.workspace?.project_id) declinedProjects.delete(next.workspace.project_id);
    showWorkspace(next); await Promise.all([refreshComposer(),refreshProjects()]);
    sidebar(false,$('work-task'));
  });
  $('work-browse').onclick = () => $('work-pick').click();
  const commandDialog = $('work-command-dialog');
  $('work-command-open').onclick = () => {
    const project = commandProject();
    if (!project || busy || active() || commandDialog.open) return;
    closeWorkMenus();
    commandPanel = {projectId:project.project_id,commands:null,editor:null};
    $('work-command-project').textContent = project.name;
    commandDialog.showModal();
    void loadCommands(commandPanel);
  };
  $('work-command-close').onclick = () => commandDialog.close();
  commandDialog.addEventListener('cancel',event => {
    if (commandPanel?.saving) event.preventDefault();
  });
  commandDialog.addEventListener('close',() => {
    if (commandDialog.open) return;
    commandPanel = null;
    if (visible()) $('work-folder').focus();
  });
  $('work-command-retry').onclick = () => {
    if (commandPanelCurrent(commandPanel) && !commandPanel.loading) void loadCommands(commandPanel);
  };
  $('work-command-add').onclick = () => editCommand(commandPanel);
  $('work-command-cancel').onclick = () => {
    commandPanel.editor = null;
    commandPanel.notice = '';
    showCommands(commandPanel);
    $('work-command-add').focus();
  };
  $('work-command-editor').onsubmit = event => {
    event.preventDefault();
    const panel = commandPanel;
    if (!commandPanelCurrent(panel) || !panel.editor || panel.saving) return;
    const labelInput = $('work-command-label');
    const argsInput = $('work-command-args');
    const label = labelInput.value.trim();
    const {id,command:original,displayedArgs} = panel.editor;
    const command = original && argsInput.value === displayedArgs ? original : argsInput.value.split('\n');
    let invalid;
    if (!label || !validRoleText(label,80)) {
      panel.notice = 'work.commands.invalidLabel';
      invalid = labelInput;
    } else if (command.length > 20 || command.some(arg => !arg || !validRoleText(arg,200))) {
      panel.notice = 'work.commands.invalidArgs';
      invalid = argsInput;
    }
    if (invalid) {
      showCommands(panel);
      invalid.focus();
      return;
    }
    const body = {project_id:panel.projectId,label,command,cwd:$('work-command-cwd').value};
    const path = id ? `commands/${encodeURIComponent(id)}` : 'commands';
    void changeCommand(panel,path,body,id ? 'PATCH' : 'POST','work.commands.saveError');
  };
  $('work-default-project')?.addEventListener('click',() => action(async () => {
    const projectId = savedDefault() ? null : workspace.project_id;
    const result = await work('default-project',{project_id:projectId});
    defaultProjectId = result.default_project_id;
    showProjects();
    message(uiText(projectId ? '以后进入工作模式时会打开此项目。' : '已取消默认项目。'));
  }));
  $('work-new').onclick = () => action(async () => {
    switchThread(await work('new',{workspace_id:workspace.id}));
    await Promise.all([restoreDraft(),refreshProjects()]);
  });
  $('work-members-panel').addEventListener('toggle',event => {
    if (event.newState === 'open') {
      void ensurePreferencesLoaded().then(syncAutoSummaryControls);
      void refreshGroups();
      $('work-groups-title').focus({preventScroll:true});
    }
  });
  $('work-group-save').onclick = () => openGroupEditor();
  $('work-group-editor').onsubmit = saveGroup;
  $('work-group-cancel').onclick = () => closeGroupEditor();
  $('work-group-add').onclick = () => {
    const model = routes.find(route => !groupEditor.members.some(member => member.model === route)) ?? routes[0];
    groupEditor.members.push(emptyMember(model));
    showGroupEditor();
    $('work-group-members').lastElementChild.querySelector('select').focus();
  };
  $('work-model-picker-btn')?.addEventListener('click', () => {
    if (!window.weaverModelPicker) return;
    window.weaverModelPicker.open({
      anchor: $('work-model-picker-btn'),
      routes,
      selectedSet: participants,
      multi: true,
      error: catalogUnavailable ? uiText('模型列表暂时无法加载。') : '',
      onRetry: () => action(sync),
      onSelect: (_all, toggled) => {
        if (!toggled) return;
        const on = !participants.has(toggled);
        if (on && participants.size >= 5) return;
        toggleSet(participants, toggled, on);
        showRoutes();
      },
    });
  });
  $('work-auto-summary')?.addEventListener('change',event => {
    saveWorkAutoPrefs({workAutoSummary: event.target.checked});
    syncAutoSummaryControls();
  });
  $('work-summary-model')?.addEventListener('change',event => {
    saveWorkAutoPrefs({workSummaryModel: event.target.value});
  });
  $('work-auto-rounds')?.addEventListener('change',event => {
    const rounds = Math.max(0, Math.min(3, Number(event.target.value) || 0));
    saveWorkAutoPrefs({workAutoRounds: rounds});
  });
  function syncTreePinButton() {
    const btn = $('work-tree-pin');
    if (!btn) return;
    if (!previewedTreePath) { btn.hidden = true; return; }
    const pinned = files.has(previewedTreePath);
    btn.hidden = false;
    btn.textContent = pinned ? uiText('📌 已设为必须参考') : uiText('📌 必须参考');
    btn.setAttribute('aria-pressed', String(pinned));
    btn.disabled = busy || (!pinned && files.size >= 12);
  }
  $('work-tree-pin')?.addEventListener('click', () => {
    if (!previewedTreePath) return;
    const next = !files.has(previewedTreePath);
    if (next && files.size >= 12) return;
    toggleSet(files, previewedTreePath, next);
    showFiles();
    syncTreePinButton();
  });
  function getAutoFilesPref() {
    return typeof preferences !== 'undefined' && typeof preferences.workAutoFiles === 'boolean' ? preferences.workAutoFiles : true;
  }
  $('work-auto-files')?.addEventListener('change', event => {
    saveWorkAutoPrefs({workAutoFiles: event.target.checked});
  });
  for (const [id, choice] of [
    ['work-permission-read-only', READ_ONLY],
    ['work-permission-confirm', CONFIRM_WRITE],
    ['work-permission-auto-new', AUTO_NEW],
    ['work-permission-auto-all', AUTO_ALL],
  ]) {
    $(id)?.addEventListener('click', () => {
      if (choice === AUTO_ALL && permission !== AUTO_ALL) {
        if (!confirm(uiText('work.commands.autoAllConfirmation'))) return;
      }
      permission = choice;
      if (workspace?.project_id) {
        const map = (typeof preferences !== 'undefined' && preferences.workPermissions) ? {...preferences.workPermissions} : {};
        map[workspace.project_id] = choice;
        saveWorkAutoPrefs({workPermissions: map});
      }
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
  window.addEventListener('weaver:send-shortcut-change',controls);
  window.addEventListener('weaver:languagechange',() => {
    showProjects(); showRoutes(); showFiles(); showFolder(); showJob(job,true);
    showCommands(commandPanel);
    if (!groupRequest) showGroups();
    showGroupEditor();
    showGroupStatus();
  });
  $('work-task').oninput = () => { draftChanged('text'); sizeDraft(); controls(); };
  $('work-task').addEventListener('compositionstart',() => { composing = true; });
  $('work-task').addEventListener('compositionend',() => { composing = false; });
  $('work-task').onkeydown = event => {
    if (composing || !sendsWithShortcut(event)) return;
    event.preventDefault();
    if (!event.repeat && !$('work-run').disabled) $('work-form').requestSubmit();
  };
  let forceReselectFiles = false;
  $('work-reselect-files')?.addEventListener('click', () => {
    forceReselectFiles = true;
    closeWorkMenus();
    message(uiText('下次发送时将重新选择参考文件。'));
  });
  $('work-form').onsubmit = event => {
    event.preventDefault(); if ($('work-run').disabled) return;
    const draft = $('work-task').value;
    if (questionPending()) {
      submitDiscussion(draft,draft);
      return;
    }
    const models = [...participants];
    const autoSplit = $('work-auto-split').checked;
    const roles = Object.fromEntries(models.flatMap(model => {
      const prompt = participantRoles.get(model)?.role_prompt;
      return prompt ? [[model,prompt]] : [];
    }));
    const roleLabels = autoSplit ? Object.fromEntries(models.flatMap(model => {
      const label = participantRoles.get(model)?.role_label;
      return label ? [[model,label]] : [];
    })) : {};
    const invalidRoleLabels = Object.values(roleLabels).some(label => !validRoleText(label,40));
    if (invalidRoleLabels || Object.values(roles).some(prompt => !validRoleText(prompt,2000))) {
      const reason = invalidRoleLabels
        ? '角色标签最多 40 个字符，提示词最多 2000 个字符，两者均不能含空字符。'
        : '角色提示词最多 2000 个字符，且不能含空字符。';
      setGroupStatus([reason]);
      message(uiText(reason));
      $('work-members-panel').showPopover();
      return;
    }
    void action(async () => {
      await ensurePreferencesLoaded();
      const autoSummary = getAutoSummaryPref();
      const autoRounds = getAutoRoundsPref();
      const chosenSummary = $('work-summary-model')?.value;
      const summaryModel = models.includes(chosenSummary) ? chosenSummary : models[0];
      const autoFiles = getAutoFilesPref();
      const body = {workspace_id:workspace.id,task:draft.trim(),models,files:[...files],
                    include_file_list:false,permission,auto_summary:autoSummary,auto_rounds:autoRounds,
                    auto_files:autoFiles,auto_split:autoSplit,
                    web_search:isWorkWebOn(),
                    ...(Object.keys(roles).length ? {roles} : {}),
                    ...(Object.keys(roleLabels).length ? {role_labels:roleLabels} : {}),
                    ...(forceReselectFiles ? {reselect_files:true} : {}),
                    ...(summaryModel ? {summary_model:summaryModel} : {})};
      forceReselectFiles = false;
      const signature = JSON.stringify(body);
      if (lastSubmission?.signature !== signature) lastSubmission = {signature,id:crypto.randomUUID()};
      const clientId = lastSubmission.id;
      let preparationTimer, waiting = autoSplit && models.length >= 2;
      const checkPreparation = async () => {
        try {
          const {preparation} = await work(`status?preparing=${encodeURIComponent(clientId)}`);
          if (waiting && preparation) {
            preparationCtrl?.render([localizeWorkStep(preparation)], {active:true});
          }
        } catch {
          // A transient status failure does not affect the submission.
        }
        if (waiting) preparationTimer = setTimeout(checkPreparation,350);
      };
      if (waiting) preparationTimer = setTimeout(checkPreparation,150);
      let next;
      try {
        next = await work('run',{...body,client_id:clientId});
      } finally {
        waiting = false;
        clearTimeout(preparationTimer);
        preparationCtrl?.clear();
      }
      lastSubmission = null;
      completeDraft(next,draft);
      showJob(next); $('work-task').focus(); await refreshProjects();
    });
  };
  $('work-stop').onclick = () => action(async () => showJob(await work(`jobs/${encodeURIComponent(job.id)}/cancel`,{})));
  $('work-review').onclick = () => {
    if (confirm(uiText('将把各成员的提案交给原参与模型互审。这会再次调用模型并消耗额度。继续？')))
      void action(async () => showJob(await work(`jobs/${encodeURIComponent(job.id)}/review`,{})));
  };
  function writeFailure(error) {
    if (error?.message === 'File changed since preview') return uiText('文件已在预览后修改');
    const reason = error?.message || '服务端未确认写入。';
    const translated = uiText(reason);
    if (!error || window.weaverI18n.language !== 'en' || translated !== reason) return translated;
    return error.status ? `Write failed (HTTP ${error.status}).` : 'Write failed.';
  }
  function applySelected(jobId, selected) {
    const turn = job?.id === jobId ? job : job?.turns?.find(item => item.id === jobId);
    if (busy || active() || !turn || turn.permission === READ_ONLY || !selected.length) return;
    const changes = new Map(turn.changes.map(change => [change.id,change]));
    const deletions = selected.filter(id => changes.get(id)?.delete).length;
    const values = {count:selected.length,project:workspace.name,deletions};
    if (!confirm(uiText(deletions ? 'work.delete.confirm' : '确认将 {count} 项改动写入「{project}」？',values))) return;
    void action(async () => {
      const errors = new Map();
      let current;
      for (const id of selected) {
        try {
          current = await work('apply',{workspace_id:workspace.id,job_id:jobId,change_id:id});
        } catch (error) {
          if (selected.length === 1) throw new Error(writeFailure(error));
          errors.set(id, error);
        }
      }
      if (selected.length > 1) {
        try {
          const state = await work('status');
          if (state.workspace?.id !== workspace.id || threadId(state.job) !== threadId(job)) throw new Error();
          current = state.job;
        } catch {
          if (current) showJob(current);
          throw new Error('未能核实写入结果，请刷新后查看。');
        }
      }
      const saved = current.id === jobId ? current : current.turns?.find(item => item.id === jobId);
      if (!saved) throw new Error('未能核实写入结果，请刷新后查看。');
      showJob(current);
      const results = selected.map(id => ({path:changes.get(id)?.path,deleted:changes.get(id)?.delete,
        applied:saved.changes.some(change => change.id === id && change.applied),
        reason:writeFailure(errors.get(id)),
      }));
      ++previewVersion; $('work-preview').hidden = true;
      const applied = results.filter(result => result.applied).length;
      const failed = results.length - applied;
      const summary = selected.length === 1 ? uiText(deletions ? 'work.delete.applied' : '已将 {count} 项改动写入 {project}。',{...values,path:results[0].path}) : [
        uiText('写入成功 {applied} 项，失败 {failed} 项。',{applied,failed}),
        ...results.map(result => uiText(result.applied ? (result.deleted ? 'work.delete.donePath' : '已写入：{path}。') : '写入失败：{path}。{reason}',result)),
      ].join(' ');
      try { await listFiles(); }
      catch {
        message(`${summary} ${uiText('未能刷新文件列表。')}`);
        $('work-refresh').hidden = false;
        return;
      }
      message(summary);
      if (failed) $('work-refresh').hidden = false;
    });
  }
  $('work-apply').onclick = () => applySelected(job.id,[...picks.values()]);
  $('work-export')?.addEventListener('click', async () => {
    if (!workspace || !job) return;
    try {
      const resp = await request(`/api/work/export?${new URLSearchParams({workspace_id: workspace.id})}`);
      const md = await resp.text();
      const url = URL.createObjectURL(new Blob([md], {type: 'text/markdown;charset=utf-8'}));
      const a = element('a');
      a.href = url;
      const safeName = (job.turns?.[0]?.task || job.task || 'weaver-work').replace(/[^\p{L}\p{N}_-]+/gu, '_').slice(0, 48) || 'weaver-work';
      a.download = `${safeName}.md`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      message(uiText('已导出 Markdown'));
    } catch (err) {
      message(uiText(err.message));
    }
  });
  $('work-fork')?.addEventListener('click', () => {
    if (!workspace || !job || active() || busy) return;
    window.roundtableLibrary?.openForkModal?.({
      initialModels: [...participants],
      max: 5,
      onConfirm: async chosen => {
        const next = await work('fork', {workspace_id: workspace.id, models: chosen, client_id: crypto.randomUUID()});
        participants.clear();
        participantRoles.clear();
        for (const m of chosen) participants.add(m);
        showRoutes();
        files.clear();
        for (const f of next.fork_files || []) files.add(f);
        showFiles();
        showJob(next, true);
        await refreshProjects();
        message(uiText('已换模型继续，可直接输入下一步任务。'));
      },
    });
  });
  let histSearchTimer = 0;
  let histSearchSeq = 0;
  $('work-history-search')?.addEventListener('input', event => {
    const q = event.target.value.trim();
    const box = $('work-history-results');
    if (!box) return;
    clearTimeout(histSearchTimer);
    if (!q || !workspace) {
      box.hidden = true;
      box.replaceChildren();
      return;
    }
    const seq = ++histSearchSeq;
    histSearchTimer = setTimeout(async () => {
      try {
        const data = await work(`history/search?${new URLSearchParams({workspace_id: workspace.id, q})}`);
        if (seq !== histSearchSeq) return;
        const matches = data.matches || [];
        box.replaceChildren();
        if (!matches.length) {
          box.append(element('p', uiText('没有匹配的历史工作对话'), 'work-meta'));
        } else {
          for (const hit of matches) {
            const btn = element('button', undefined, 'work-history-hit');
            btn.type = 'button';
            btn.append(element('strong', hit.title), element('small', hit.snippet));
            btn.onclick = () => {
              box.hidden = true;
              $('work-history-search').value = '';
              void openThread(workspace.project_id, hit.id);
            };
            box.append(btn);
          }
        }
        box.hidden = false;
      } catch { /* ignore transient search errors */ }
    }, 180);
  });
  $('chat-highlights')?.addEventListener('change', () => {
    if (job) showJob(job, true);
  });
})();
