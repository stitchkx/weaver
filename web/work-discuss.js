(() => {
  'use strict';
  let lastKey = null;
  function node(tag, text) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    return el;
  }
  document.addEventListener('work:job', ({detail: job}) => {
    const host = document.getElementById('work-discuss');
    if (!host) return;
    const decision = job?.decision;
    const key = JSON.stringify([job?.id,decision?.id,job?.status,job?.conclusion,job?.discussion_error]);
    if (key === lastKey) return;
    lastKey = key;
    host.replaceChildren();
    if (!job) return;
    const count = job.calls.filter(c => c.phase === 'proposal' && c.status === 'completed').length;
    const single = count === 1;

    if (job.conclusion) {
      const conclusion = node('section'); conclusion.id = 'work-conclusion';
      conclusion.append(node('h3',single ? '任务结果' : '共同结论'),node('small',`${routeLabel(job.conclusion.model)}${single ? '' : ' 汇总成员意见'}`));
      const content = node('div'); content.className = 'work-final-text'; content.style.whiteSpace = 'pre-wrap';
      content.append(window.roundtableMarkdown.render(job.conclusion.text));
      conclusion.append(content); host.append(conclusion);
    }
    if (job.discussion_error) host.append(node('p',job.discussion_error));
    if (!decision || !['completed','partial','failed'].includes(job.status)) return;
    const form = node('form'); form.className = 'work-decision';
    const heading = decision.reason === 'retry' ? '汇总未完成，是否重新汇总？' : decision.reason === 'partial' ? '有成员未完成这一轮。接下来怎么做？' : decision.questions.length ? '成员需要你确认' : '成员已提交意见，还要讨论几轮？';
    form.append(node('h3',heading));
    for (const q of decision.questions) form.append(node('p',`${routeLabel(q.model)}：${q.text}`));
    const label = node('label','讨论安排　'); const rounds = node('select'); rounds.id = 'work-rounds';
    for (let n = 0; n <= decision.remaining; n++) rounds.add(new Option(n ? `再讨论 ${n} 轮后汇总` : '现在汇总',String(n)));
    rounds.value = String(decision.reason === 'retry' ? 0 : Math.min(1,decision.remaining)); label.append(rounds);
    label.hidden = single;
    const direction = node('textarea'); direction.id = 'work-direction'; direction.rows = 2; direction.maxLength = 2000;
    direction.placeholder = '补充要求或回答成员的问题（可选）'; direction.setAttribute('aria-label','给参与成员的补充要求');
    const answering = decision.questions.length > 0;
    const cost = node('p'); const go = node('button'); go.id = 'work-discuss-go'; go.type = 'submit'; go.className = 'work-primary';
    function costHint() {
      cost.textContent = single ? '发送后会再调用这位成员一次。' : `本次最多调用模型 ${Number(rounds.value) * count + 1} 次，含最后一次汇总。`;
      go.textContent = answering ? '跳过回答并继续' : single ? '重新生成结果' : Number(rounds.value) ? '开始讨论并汇总' : '生成共同结论';
    }
    rounds.onchange = costHint; costHint();
    const stop = node('button','结束任务'); stop.type = 'button'; stop.id = 'work-discuss-stop';
    stop.onclick = () => document.dispatchEvent(new Event('work:discussion-stop'));
    form.append(label);
    if (answering) {
      form.append(node('p','请在底部输入框回答。'),cost);
      if (!single) form.append(go);
      form.append(stop);
    } else {
      form.append(direction,cost,go,stop);
    }
    host.append(form);
    form.onsubmit = event => {
      event.preventDefault();
      if (!go.disabled) document.dispatchEvent(new CustomEvent('work:discussion-submit',{detail:answering ? '' : direction.value}));
    };
  });
})();
