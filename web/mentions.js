'use strict';

const roundtableMentions = (() => {
  // Match server.names.model_names for a draft whose room has not been created yet.
  function draftNames(routes) {
    const bases = routes.filter(Boolean).map(route => route.split('/').pop());
    const seen = new Map();
    return bases.map(base => {
      if (bases.indexOf(base) === bases.lastIndexOf(base)) return base;
      const ordinal = (seen.get(base) || 0) + 1;
      seen.set(base, ordinal);
      return `${base} ${ordinal}号`;
    });
  }

  function suggestions(text, caret, names) {
    const start = text.slice(0, caret).lastIndexOf('@');
    if (start < 0 || /[\w@.+-]/.test(text.charAt(start - 1))) return null;
    const query = text.slice(start + 1, caret).toLowerCase();
    const matches = names.filter(name => name.toLowerCase().startsWith(query));
    if (!matches.length) return null;
    // Consume the rest of an existing name when editing from its middle.
    let end = caret;
    while (end < text.length && matches.some(name => name.toLowerCase().startsWith(text.slice(start + 1, end + 1).toLowerCase()))) end++;
    return {start, end, matches};
  }

  function attach(input, list, status, getNames) {
    let current = null, active = 0, composing = false, dismissed = null;
    const position = () => JSON.stringify([input.value, input.selectionStart, input.selectionEnd]);
    function close() {
      current = null;
      list.hidden = true;
      input.removeAttribute('aria-activedescendant');
      list.replaceChildren();
      status.textContent = '';
    }
    function highlight() {
      Array.from(list.children).forEach((option, index) => option.setAttribute('aria-selected', String(index === active)));
      const option = list.children[active];
      input.setAttribute('aria-activedescendant', option.id);
      option.scrollIntoView({block:'nearest'});
    }
    function refresh() {
      if (dismissed !== position()) dismissed = null;
      const result = document.activeElement === input && !composing && dismissed !== position() && input.selectionStart === input.selectionEnd
        ? suggestions(input.value, input.selectionStart, getNames()) : null;
      if (!result) { if (current) close(); return; }
      if (JSON.stringify(result) === JSON.stringify(current)) return;
      current = result;
      active = 0;
      list.replaceChildren(...result.matches.map((name, index) => {
        const option = document.createElement('div');
        option.id = `mention-option-${index}`;
        option.setAttribute('role', 'option');
        option.textContent = `@${name}`;
        return option;
      }));
      list.hidden = false;
      highlight();
      status.textContent = `${result.matches.length} 位匹配成员。上下键选择，回车插入，Esc 关闭。`;
    }
    function choose(index) {
      if (!current) return;
      const {start, end, matches} = current;
      const next = input.value.charAt(end);
      const separator = next && /[\s\p{P}]/u.test(next) && next !== ' ' ? '' : ' ';
      input.setRangeText(`@${matches[index]}${separator}`, start, end + Number(next === ' '), 'end');
      dismissed = position();
      close();
      input.focus();
      input.dispatchEvent(new Event('input', {bubbles:true}));
    }
    function keydown(event) {
      if (!current || composing || event.isComposing || event.keyCode === 229 || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) return false;
      switch (event.key) {
        case 'Escape': dismissed = position(); close(); break;
        case 'ArrowDown': case 'ArrowUp':
          active = (active + (event.key === 'ArrowDown' ? 1 : -1) + current.matches.length) % current.matches.length;
          highlight(); break;
        case 'Enter': case 'Tab': choose(active); break;
        default: return false;
      }
      event.preventDefault();
      event.stopPropagation();
      return true;
    }
    list.addEventListener('mousedown', event => event.preventDefault());
    list.addEventListener('click', event => {
      const index = Array.from(list.children).indexOf(event.target);
      if (index >= 0) choose(index);
    });
    input.addEventListener('blur', close);
    input.addEventListener('compositionstart', () => { composing = true; close(); });
    input.addEventListener('compositionend', () => { composing = false; refresh(); });
    input.addEventListener('input', refresh);
    input.addEventListener('selectionchange', refresh);
    input.addEventListener('click', refresh);
    return {refresh, keydown};
  }
  return {draftNames, suggestions, attach};
})();
if (typeof module !== 'undefined') module.exports = roundtableMentions;
