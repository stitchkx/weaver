'use strict';

window.weaverStepTimeline = (() => {
  const reducedMotion = () => (
    document.documentElement.dataset.uiAnimations === 'false'
    || (typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches)
  );

  function formatSec(ms) {
    const s = Math.max(0, Math.round((Number(ms) || 0) / 1000));
    return `${s} 秒`;
  }

  function animateText(span, targetText) {
    if (span.dataset.fullText === targetText) return;
    span.dataset.fullText = targetText;
    if (span._typeTimer) {
      clearInterval(span._typeTimer);
      span._typeTimer = null;
    }
    if (reducedMotion() || targetText.length <= 2) {
      span.textContent = targetText;
      return;
    }
    const chars = Array.from(targetText);
    const stepMs = 15;
    const maxSteps = Math.max(1, Math.floor(600 / stepMs));
    const perTick = Math.max(1, Math.ceil(chars.length / maxSteps));
    let idx = 0;
    span.textContent = '';
    span._typeTimer = setInterval(() => {
      idx = Math.min(chars.length, idx + perTick);
      span.textContent = chars.slice(0, idx).join('');
      if (idx >= chars.length) {
        clearInterval(span._typeTimer);
        span._typeTimer = null;
      }
    }, stepMs);
  }

  function createController(container) {
    let steps = [];
    let liveTimer = null;
    let userToggled = false;
    let wasRunning = false;

    const details = document.createElement('details');
    details.className = 'step-timeline';
    const summary = document.createElement('summary');
    summary.className = 'step-timeline-summary';
    const list = document.createElement('ol');
    list.className = 'step-timeline-list';
    details.append(summary, list);
    summary.addEventListener('click', () => {
      userToggled = true;
    });

    function ensureMounted() {
      if (!container.contains(details)) container.replaceChildren(details);
    }

    function updateElapsedLabels() {
      const now = Date.now();
      for (const li of list.children) {
        if (li.dataset.state !== 'running') continue;
        const started = Number(li.dataset.startedMs || now);
        const sec = Math.max(0, Math.floor((now - started) / 1000));
        const meta = li.querySelector('.step-elapsed');
        if (meta) meta.textContent = `已用 ${sec} 秒`;
      }
    }

    function stopTimer() {
      if (liveTimer) {
        clearInterval(liveTimer);
        liveTimer = null;
      }
    }

    function render(nextSteps, {active = false} = {}) {
      steps = Array.isArray(nextSteps) ? nextSteps : [];
      if (!steps.length) {
        stopTimer();
        container.hidden = true;
        userToggled = false;
        wasRunning = false;
        return;
      }
      container.hidden = false;
      ensureMounted();

      const hasRunning = active || steps.some(s => s.state === 'running');
      const totalMs = steps.reduce((acc, s) => acc + (Number(s.elapsed_ms) || 0), 0);
      if (hasRunning) {
        summary.textContent = `执行过程 · ${steps.length} 步`;
        if (!wasRunning) {
          userToggled = false;
          details.open = true;
        }
        wasRunning = true;
        if (!liveTimer) liveTimer = setInterval(updateElapsedLabels, 1000);
      } else {
        stopTimer();
        summary.textContent = `已完成 · 用时 ${formatSec(totalMs)} · ${steps.length} 步`;
        if (!userToggled) details.open = false;
        wasRunning = false;
      }

      const existingById = new Map(Array.from(list.children, li => [li.dataset.stepId, li]));
      const nextNodes = [];
      for (const s of steps) {
        let li = existingById.get(s.id);
        if (!li) {
          li = document.createElement('li');
          li.className = 'step-item';
          li.dataset.stepId = s.id;
          li.dataset.startedMs = String(Date.parse(s.started_at || '') || Date.now());
          const icon = document.createElement('span');
          icon.className = 'step-icon';
          icon.setAttribute('aria-hidden', 'true');
          const txt = document.createElement('span');
          txt.className = 'step-text';
          const meta = document.createElement('span');
          meta.className = 'step-elapsed';
          li.append(icon, txt, meta);
        }
        li.dataset.state = s.state || 'done';
        const icon = li.querySelector('.step-icon');
        icon.className = `step-icon is-${s.state || 'done'}`;
        icon.textContent = s.state === 'running' ? '' : (s.state === 'failed' ? '✕' : '✓');
        animateText(li.querySelector('.step-text'), String(s.text || ''));
        const meta = li.querySelector('.step-elapsed');
        if (s.state === 'running') {
          const started = Number(li.dataset.startedMs || Date.now());
          const sec = Math.max(0, Math.floor((Date.now() - started) / 1000));
          meta.textContent = `已用 ${sec} 秒`;
        } else if (Number(s.elapsed_ms) > 0) {
          meta.textContent = `${(Number(s.elapsed_ms) / 1000).toFixed(1)}s`;
        } else {
          meta.textContent = '';
        }
        nextNodes.push(li);
      }
      const retained = new Set(nextNodes);
      for (const li of Array.from(list.children)) {
        if (!retained.has(li)) li.remove();
      }
      // Keep rows already in place mounted so updating a step cannot replay its entry animation.
      for (const [index, li] of nextNodes.entries()) {
        const current = list.children[index];
        if (current !== li) list.insertBefore(li, current || null);
      }
    }

    function upsert(ev) {
      if (!ev || !ev.id) return;
      const copy = steps.slice();
      const idx = copy.findIndex(s => s.id === ev.id);
      if (idx >= 0) copy[idx] = Object.assign({}, copy[idx], ev);
      else copy.push(Object.assign({}, ev));
      render(copy, {active: ev.state === 'running'});
    }

    function clear() {
      stopTimer();
      steps = [];
      list.replaceChildren();
      container.hidden = true;
      userToggled = false;
      wasRunning = false;
    }

    return {render, upsert, clear, getSteps: () => steps};
  }

  function createThinkingBlock(thinkingText, {open = false} = {}) {
    if (!thinkingText || !String(thinkingText).trim()) return null;
    const d = document.createElement('details');
    d.className = 'thinking-block';
    d.open = Boolean(open);
    const s = document.createElement('summary');
    s.textContent = '思考';
    const body = document.createElement('div');
    body.className = 'thinking-body';
    body.textContent = String(thinkingText);
    d.append(s, body);
    return d;
  }

  return {createController, createThinkingBlock};
})();
