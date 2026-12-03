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
  function render(text) {
    const root = el('div');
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
    return root;
  }
  return {render};
})();
