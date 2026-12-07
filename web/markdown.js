'use strict';

// Render the common message formats directly into text nodes. A model reply
// never supplies HTML, element attributes, image requests, or event handlers.
window.roundtableMarkdown = (() => {
  const el = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  function inline(parent, text) {
    const tokens = /(`[^`\n]+`|\\\([^\n]*?\\\)|\\\[[^\n]*?\\\]|\*\*[^\n]+?\*\*|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/g;
    let start = 0;
    for (const match of text.matchAll(tokens)) {
      parent.append(text.slice(start, match.index));
      const token = match[0];
      if (token.startsWith('`')) parent.append(el('code', token.slice(1, -1)));
      else if (token.startsWith('\\')) {
        const formula = el('span');
        try {
          if (token.length > 3000) throw new RangeError();
          window.katex.render(token.slice(2, -2), formula, {output:'mathml', displayMode:token[1] === '[', trust:false, strict:'error', maxExpand:150, maxSize:12});
          parent.append(formula);
        } catch { parent.append(token); }
      }
      else if (token.startsWith('**')) parent.append(el('strong', token.slice(2, -2)));
      else {
        const split = token.indexOf('](');
        const link = el('a', token.slice(1, split));
        link.href = token.slice(split + 2, -1);
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        parent.append(link);
      }
      start = match.index + token.length;
    }
    parent.append(text.slice(start));
  }
  const marker = /^\s{0,3}([-+*]|\d{1,6}[.)])\s+(.*)$/;
  const highlightTypes = {
    '总结': 'summary',
    '赞同': 'agree',
    '反驳': 'disagree',
    '我的结论': 'conclusion',
    '问用户': 'question',
  };
  const tagToken = /【(\/?)(总结|赞同|反驳|我的结论|问用户)(?:\s+(@[^】\r\n]{1,40}))?】/g;

  function renderBlocks(root, text) {
    let paragraph, list, quote, code;
    for (const line of String(text).replace(/\r\n?/g, '\n').split('\n')) {
      if (/^\s{0,3}```/.test(line)) {
        if (code) code = null;
        else { const pre = el('pre'); code = el('code'); pre.append(code); root.append(pre); }
        paragraph = list = quote = null;
        continue;
      }
      if (code) { code.append(`${line}\n`); continue; }
      if (!line.trim()) { paragraph = list = quote = null; continue; }
      const bullet = marker.exec(line);
      if (bullet) {
        const ordered = /^\d/.test(bullet[1]);
        const tag = ordered ? 'ol' : 'ul';
        if (list?.localName !== tag) {
          list = el(tag);
          if (ordered) list.start = parseInt(bullet[1], 10);
          root.append(list);
        }
        const item = el('li'); inline(item, bullet[2]); list.append(item);
        paragraph = quote = null; continue;
      }
      list = null;
      const heading = /^(#{1,6})\s+(.+)$/.exec(line);
      if (heading) {
        const title = el(`h${Math.min(6, heading[1].length + 2)}`);
        inline(title, heading[2]); root.append(title); paragraph = quote = null; continue;
      }
      if (/^>\s?/.test(line)) {
        if (!quote) { quote = el('blockquote'); root.append(quote); }
        else quote.append(el('br'));
        inline(quote, line.replace(/^>\s?/, '')); paragraph = null; continue;
      }
      quote = null;
      if (!paragraph) { paragraph = el('p'); root.append(paragraph); }
      else paragraph.append(el('br'));
      inline(paragraph, line);
    }
  }

  function splitHighlightSegments(raw) {
    const text = String(raw).replace(/\r\n?/g, '\n');
    const tokens = [];
    // Collect tags outside fenced code blocks only.
    let offset = 0, inFence = false;
    for (const line of text.split('\n')) {
      if (/^\s{0,3}```/.test(line)) inFence = !inFence;
      else if (!inFence) {
        tagToken.lastIndex = 0;
        let m;
        while ((m = tagToken.exec(line)) !== null) {
          const closing = m[1] === '/';
          if (closing && m[3]) continue; // closing tags cannot carry @target
          tokens.push({
            index: offset + m.index,
            end: offset + m.index + m[0].length,
            closing,
            kind: m[2],
            target: m[3] || '',
          });
        }
      }
      offset += line.length + 1;
    }
    const segments = [];
    let cursor = 0;
    for (let i = 0; i < tokens.length; i++) {
      const open = tokens[i];
      if (open.closing) continue;
      const next = tokens[i + 1];
      if (!next || !next.closing || next.kind !== open.kind) continue;
      if (open.index > cursor) segments.push({type: 'text', text: text.slice(cursor, open.index)});
      const label = open.target ? `${open.kind} ${open.target}` : open.kind;
      segments.push({type: 'highlight', hlType: highlightTypes[open.kind], label, body: text.slice(open.end, next.index)});
      cursor = next.end;
      i += 1;
    }
    if (cursor < text.length) segments.push({type: 'text', text: text.slice(cursor)});
    return segments;
  }

  function render(text, options = {}) {
    const root = el('div');
    if (options.highlights !== true) {
      renderBlocks(root, text);
      return root;
    }
    const segments = splitHighlightSegments(text);
    if (!segments.some(seg => seg.type === 'highlight')) {
      renderBlocks(root, text);
      return root;
    }
    for (const seg of segments) {
      if (seg.type === 'text') {
        if (seg.text.trim()) renderBlocks(root, seg.text);
        continue;
      }
      const box = el('section');
      box.className = `msg-hl msg-hl-${seg.hlType}`;
      box.dataset.hlType = seg.hlType;
      const badge = el('span', seg.label);
      badge.className = 'msg-hl-tag';
      const body = el('div');
      body.className = 'msg-hl-body';
      renderBlocks(body, seg.body);
      box.append(badge, body);
      root.append(box);
    }
    return root;
  }
  return {render};
})();
