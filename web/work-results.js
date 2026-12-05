(() => {
  'use strict';
  const {t, addMessages} = window.weaverI18n;
  addMessages({en:{
    '无法获取这三天的天气。请稍后重试。': 'Could not get weather for these three days. Try again later.',
    '找不到已确认写入的文件。': 'The applied file could not be found.',
    '文件已移动或无法读取。': 'The file moved or could not be read.',
    '文件已被修改（可能是织雀的其他对话或外部程序）。': 'The file changed, possibly in another Weaver conversation or an external program.',
    '文件已被后续交付覆盖。': 'A later delivery replaced this file.',
    '无法预览文件。': 'The file could not be previewed.',
  }});
  const tr = (zh, en) => document.documentElement.lang === 'en' ? en : zh;
  const weather = $('work-weather-form');
  const weatherStatus = $('work-weather-status');
  const resultDialog = $('work-result-preview');
  let workJob = null, resultKey = '', workspaceVersion = 0, previewVersion = 0;
  document.addEventListener('work:workspace-change', () => {
    workspaceVersion++;
    weatherStatus.textContent = '';
    if (resultDialog.open) resultDialog.close();
  });
  $('work-weather-open').onclick = () => {
    $('work-files-panel').hidePopover();
    $('work-weather-dialog').showModal();
  };
  $('work-weather-cancel').onclick = () => $('work-weather-dialog').close();
  weather.onsubmit = async event => {
    event.preventDefault();
    const submit = $('work-weather-load');
    if (submit.disabled) return;
    const data = new FormData(weather);
    const version = workspaceVersion;
    submit.disabled = true;
    weatherStatus.textContent = tr('正在查询公开天气…', 'Fetching public weather…');
    try {
      const {workspace} = await json('/api/work/status');
      if (!workspace) throw Error(tr('请先选择本机项目。', 'Select a local project first.'));
      const result = await json('/api/work/weather', {
        workspace_id:workspace.id, location:data.get('location').trim(),
        latitude:Number(data.get('latitude')), longitude:Number(data.get('longitude'))
      });
      if (version !== workspaceVersion || !$('work-weather-dialog').open) return;
      const input = $('work-task');
      const instruction = tr(
        '请根据以下 Open-Meteo 历史天气 CSV 生成一个新的 weather-report.xlsx。把表头、数据和来源原样放进表格。缺失值保持空白，不要估算。',
        'Create a new weather-report.xlsx from the historical Open-Meteo CSV below. Preserve headers, values, sources, and empty cells.');
      input.value += (input.value.trim() ? '\n\n' : '') + instruction + '\n\n' + result.csv;
      input.dispatchEvent(new Event('input'));
      $('work-weather-dialog').close();
      input.focus();
    } catch (error) { weatherStatus.textContent = t(error.message); }
    finally { submit.disabled = false; }
  };
  const previewButtons = new Map();
  function renderResults(job) {
    const host = $('work-deliverables');
    const turns = job ? [...(job.turns || []), job] : [];
    const results = turns.slice().reverse().flatMap((turn, index) =>
      (turn.changes || []).filter(change => change.applied && change.applied_sha256)
        .map(change => [turn.id, change, turns.length - index]));
    const key = JSON.stringify([job?.workspace_id, document.documentElement.lang, results.map(([turnId, change, turn]) => [turnId, change.id, turn])]);
    if (key === resultKey) return;
    resultKey = key;
    host.replaceChildren();
    host.hidden = !results.length;
    previewButtons.clear();
    if (!results.length) return;
    host.append(element('h3', tr('交付文件', 'Delivered files')));
    for (const [turnId, change, turn] of results) {
      const path = `/api/work/results/${encodeURIComponent(turnId)}/${encodeURIComponent(change.id)}?${new URLSearchParams({workspace_id:job.workspace_id})}`;
      const row = element('div', undefined, 'work-deliverable');
      const label = `${change.path} · ${tr(`第 ${turn} 次任务`, `Task ${turn}`)}`;
      const name = element('strong', label);
      const preview = element('button', tr('预览', 'Preview'));
      preview.type = 'button';
      previewButtons.set(`${turnId}/${change.id}`, preview);
      preview.setAttribute('aria-label', `${preview.textContent} ${label}`);
      preview.onclick = async () => {
        const version = ++previewVersion;
        $('work-result-preview-title').textContent = label;
        const content = $('work-result-preview-text');
        content.textContent = tr('正在读取…', 'Loading…');
        const replacement = $('work-result-replacement');
        replacement.hidden = true;
        replacement.disabled = false;
        replacement.onclick = null;
        replacement.textContent = tr('查看替代交付', 'Show replacement delivery');
        resultDialog.showModal();
        try {
          const response = await fetch(path + '&view=text');
          const saved = await response.json();
          if (version !== previewVersion || !resultDialog.open) return;
          if (response.ok) {
            content.textContent = saved.text;
          } else {
            content.textContent = t(saved.error || '无法预览文件。');
            const target = saved.superseded_by;
            if (saved.code === 'delivery_superseded' && target) {
              replacement.onclick = async () => {
                const key = `${target.job_id}/${target.change_id}`;
                const current = () => version === previewVersion && resultDialog.open;
                if (!previewButtons.get(key)?.isConnected) {
                  replacement.disabled = true;
                  try {
                    const state = await json('/api/work/status');
                    if (current()) document.dispatchEvent(new CustomEvent('work:replacement-status', {detail:state}));
                  } catch { /* Show a manual refresh hint below. */ }
                  if (!current()) return;
                  replacement.disabled = false;
                }
                const button = previewButtons.get(key);
                if (!button?.isConnected) {
                  content.textContent = tr('请刷新后查看替代交付。', 'Refresh to view the replacement delivery.');
                  return;
                }
                resultDialog.close();
                button.focus();
              };
              replacement.hidden = false;
            }
          }
        } catch (error) {
          if (version === previewVersion && resultDialog.open) content.textContent = t(error.message);
        }
      };
      const download = element('button', tr('下载', 'Download'));
      download.type = 'button';
      download.setAttribute('aria-label', `${download.textContent} ${label}`);
      download.onclick = async () => {
        const message = $('work-message');
        download.disabled = true;
        try {
          const response = await fetch(path);
          if (!response.ok) throw Error((await response.json()).error);
          const url = URL.createObjectURL(await response.blob());
          const link = element('a');
          link.href = url;
          link.download = change.path.split('/').at(-1);
          link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch (error) { message.textContent = t(error.message); }
        finally { download.disabled = false; }
      };
      row.append(name, preview, download);
      host.append(row);
    }
  }
  document.addEventListener('work:job', event => { workJob = event.detail; renderResults(workJob); });
  new MutationObserver(() => renderResults(workJob)).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
})();
