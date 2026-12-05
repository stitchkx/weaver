(() => {
  'use strict';
  const {t, addMessages} = window.weaverI18n;
  addMessages({en:{
    '无法获取这三天的天气。请稍后重试。': 'Could not get weather for these three days. Try again later.',
    '找不到已确认写入的文件。': 'The applied file could not be found.',
    '文件已移动或无法读取。': 'The file moved or could not be read.',
    '文件内容已在外部修改。': 'The file was changed outside Weaver.',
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
  function renderResults(job) {
    const host = $('work-deliverables');
    const results = job ? [job, ...(job.turns || []).slice().reverse()].flatMap(turn =>
      (turn.changes || []).filter(change => change.applied && change.applied_sha256).map(change => [turn.id, change])) : [];
    const key = JSON.stringify([job?.workspace_id, document.documentElement.lang, results.map(([turnId, change]) => [turnId, change.id])]);
    if (key === resultKey) return;
    resultKey = key;
    host.replaceChildren();
    host.hidden = !results.length;
    if (!results.length) return;
    host.append(element('h3', tr('交付文件', 'Delivered files')));
    for (const [turnId, change] of results) {
      const path = `/api/work/results/${encodeURIComponent(turnId)}/${encodeURIComponent(change.id)}?${new URLSearchParams({workspace_id:job.workspace_id})}`;
      const row = element('div', undefined, 'work-deliverable');
      const name = element('strong', change.path);
      const preview = element('button', tr('预览', 'Preview'));
      preview.type = 'button';
      preview.setAttribute('aria-label', `${preview.textContent} ${change.path}`);
      preview.onclick = async () => {
        const version = ++previewVersion;
        $('work-result-preview-title').textContent = change.path;
        const content = $('work-result-preview-text');
        content.textContent = tr('正在读取…', 'Loading…');
        resultDialog.showModal();
        try {
          const saved = await json(path + '&view=text');
          if (version === previewVersion && resultDialog.open) content.textContent = saved.text;
        } catch (error) {
          if (version === previewVersion && resultDialog.open) content.textContent = t(error.message);
        }
      };
      const download = element('button', tr('下载', 'Download'));
      download.type = 'button';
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
