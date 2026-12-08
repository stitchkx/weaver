export function isPassMessage(msg) {
  if (!msg || msg.kind !== 'ai') return false;
  if (msg.tag === 'pass') return true;
  const text = String(msg.display_text ?? msg.text ?? '').trim();
  return text === '本轮没有补充。' || text === '本轮没有补充';
}

export function collapseTimelineMessages(messages, {hasLeadWriter = false, nameOf = m => m.author || '', lang = 'zh-CN'} = {}) {
  const isEn = String(lang || '').startsWith('en');
  const out = [];
  let i = 0;
  let sawSubstantiveAiSinceHuman = false;
  while (i < messages.length) {
    const m = messages[i];
    if (m.kind === 'human' || m.kind === 'user') {
      sawSubstantiveAiSinceHuman = false;
      out.push({type: 'message', message: m});
      i++;
      continue;
    }
    if (isPassMessage(m)) {
      const group = [];
      while (i < messages.length && isPassMessage(messages[i])) {
        group.push(messages[i]);
        i++;
      }
      const next = messages[i];
      const followedByLead = Boolean(next && next.tag === 'lead_summary');
      const allConverged = !sawSubstantiveAiSinceHuman && (followedByLead || hasLeadWriter);
      const names = [];
      const seen = new Set();
      for (const item of group) {
        const n = String(nameOf(item) || item.author || '').trim();
        if (n && !seen.has(n)) { seen.add(n); names.push(n); }
      }
      const rawItems = group.filter(item => item.raw_text).map(item => ({
        author: nameOf(item) || item.author || '',
        text: item.raw_text,
      }));
      const text = allConverged
        ? (isEn ? 'Discussion converged; handing off to lead writer' : '讨论已收敛，交给主笔总结')
        : (isEn
          ? `${names.join(', ')}: nothing to add this round`
          : `${names.join('、')}：本轮无补充`);
      out.push({type: 'pass_group', messages: group, names, rawItems, allConverged, text});
      continue;
    }
    if (m.kind === 'ai' && m.tag !== 'summary' && m.tag !== 'lead_summary') {
      sawSubstantiveAiSinceHuman = true;
    }
    out.push({type: 'message', message: m});
    i++;
  }
  return out;
}
