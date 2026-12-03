'use strict';

const gatewayDiagnostics = (() => {
  const panel = $('settings-diagnostics');
  const heading = element('div', undefined, 'settings-heading');
  const refresh = element('button', '刷新状态');
  const status = element('p');
  status.setAttribute('role', 'status');
  const connection = element('div');
  const history = element('div');
  heading.append(element('h3', '网关与调用记录'), refresh);
  panel.append(heading, status, connection, element('h4','最近的模型调用'), history);
  let sequence = 0;
  function render(data) {
    const gateway = data.gateway;
    const states = {ready:`已连接，${gateway.models.length} 个可用聊天模型`, empty:'已连接，目录中没有可用聊天模型', unavailable:'网关有响应，但无法读取模型目录', offline:'本机 Magpie 未连接，可使用已配置的 API 供应商'};
    status.textContent = states[gateway.catalogStatus];
    const models = element('details');
    models.append(element('summary', '可用模型'), element('p', gateway.models.join('、') || '暂无'));
    connection.replaceChildren(element('p', gateway.address), models);
    history.replaceChildren();
    if (!data.recentCalls.length) { history.append(element('p', '本次启动后还没有完成的聊天调用。', 'hint')); return; }
    const items = element('ol', undefined, 'diagnostic-calls');
    for (const call of data.recentCalls) {
      const row = element('li', undefined, 'provider-row');
      const time = new Date(call.timestamp).toLocaleTimeString('zh-CN', {hour12:false});
      const elapsed = (call.durationMs / 1000).toLocaleString('zh-CN',{maximumFractionDigits:2});
      row.append(element('strong',call.model), element('small', `${time} · ${call.pathKind === 'chatgpt' ? 'ChatGPT 套餐' : call.pathKind === 'direct' ? 'API 直连' : 'Magpie'} · ${call.success ? '成功' : '失败'} · ${elapsed} 秒`));
      if (call.usage) row.append(element('small', `输入 ${call.usage.inputTokens} · 输出 ${call.usage.outputTokens} token`));
      items.append(row);
    }
    history.append(items,element('p','仅保留本次启动的最近 50 次调用；关闭织雀后清除。','hint'));
  }
  async function load() {
    const current = ++sequence;
    refresh.disabled = true; status.textContent = '正在读取本机网关状态…';
    try { const data = await json('/api/diagnostics'); if (sequence === current) render(data); }
    catch (error) { if (sequence === current) { connection.replaceChildren(); history.replaceChildren(); status.textContent = error.message; } }
    finally { if (sequence === current) refresh.disabled = false; }
  }
  refresh.onclick = load;
  return {load};
})();
