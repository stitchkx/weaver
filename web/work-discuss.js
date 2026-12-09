(() => {
  'use strict';
  const {t, addMessages} = window.weaverI18n;
  addMessages({en:{
    '{model} 汇总成员意见': '{model} summarized the proposals',
    '指定主笔 {from} 未完成，已回退由 {model} 汇总。': 'Selected lead writer {from} did not finish; fell back to {model}.',
    '汇总未完成，是否重新汇总？': 'The summary failed. Try generating it again?',
    '有成员未完成这一轮。接下来怎么做？': 'Some models did not finish this round. What would you like to do next?',
    '成员需要你确认': 'A model needs your input',
    '成员已提交意见，还要讨论几轮？': 'The models submitted their proposals. How many more rounds should they discuss?',
    '讨论安排': 'Discussion plan',
    '再讨论一轮后汇总': 'Discuss for one more round, then summarize',
    '再讨论 {rounds} 轮后汇总': 'Discuss for {rounds} more rounds, then summarize',
    '补充要求或回答成员的问题（可选）': 'Add instructions or answer questions (optional)',
    '给参与成员的补充要求': 'Additional instructions for the models',
    '发送后会再调用这位成员一次。': 'Continuing calls this model one more time.',
    '本次最多调用模型 {count} 次，含最后一次汇总。': 'Up to {count} model calls, including the final summary.',
    '跳过回答并继续': 'Skip the answer and continue',
    '重新生成结果': 'Regenerate result',
    '开始讨论并汇总': 'Discuss and summarize',
    '生成共同结论': 'Generate a shared conclusion',
    '结束任务': 'End task',
    '请在底部输入框回答。': 'Answer in the composer below.',
    '至少需要两位已提交意见的成员才能讨论。': 'Discussion requires proposals from at least two models.',
    '讨论参数无效。': 'The discussion settings are invalid.',
    '这个决定已经提交。': 'This decision has already been submitted.',
    '当前任务没有等待讨论安排。': 'This task is not waiting for a discussion decision.',
    '所选轮数超过本次任务上限。': 'The selected number of rounds exceeds the task limit.',
    '请先回答成员的问题。': 'Answer the model’s question first.',
    '本次讨论已结束。': 'This discussion has ended.',
    '此历史任务缺少文件快照，请在对话中继续提问。': 'The file snapshot is unavailable for this past task. Continue with a follow-up message.',
  }});
  let lastKey = null;
  let lastDecision = null;
  function node(tag, text) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    return el;
  }
  document.addEventListener('work:job', ({detail: job}) => {
    const host = document.getElementById('work-discuss');
    if (!host) return;
    const decision = job?.decision;
    const hlPref = typeof preferences === 'undefined' || preferences.chatHighlights !== false;
    const key = JSON.stringify([window.weaverI18n.language,job?.id,decision?.id,job?.status,job?.conclusion,job?.discussion_error,job?.pinned_messages,hlPref]);
    if (key === lastKey) return;
    lastKey = key;
    const sameDecision = decision && lastDecision === decision.id;
    const priorRounds = sameDecision ? host.querySelector('#work-rounds')?.value : undefined;
    const priorDirection = sameDecision ? host.querySelector('#work-direction')?.value : undefined;
    lastDecision = decision?.id;
    host.replaceChildren();
    if (!job) return;
    const count = job.calls.filter(c => c.phase === 'proposal' && c.status === 'completed').length;
    const single = count === 1;

    if (job.conclusion) {
      const conclusion = node('section'); conclusion.id = 'work-conclusion';
      const model = routeLabel(job.conclusion.model);
      const head = node('div');
      head.className = 'work-conclusion-head';
      if (window.weaverAvatars) {
        const style = (typeof preferences !== 'undefined' && preferences.avatarStyle === 'minimal') ? 'minimal' : 'ai-girls';
        const av = window.weaverAvatars.createAvatarElement(document, {
          model: job.conclusion.model || '',
          label: model,
          familyImages: typeof preferences !== 'undefined' ? preferences.familyAvatars : null,
          style,
          sizePx: 32,
        });
        head.append(av);
      }
      const titles = node('div');
      titles.append(node('h3',t(single ? '任务结果' : '共同结论')),
        node('small',single ? model : t('{model} 汇总成员意见',{model})));
      head.append(titles);
      conclusion.append(head);
      if (job.conclusion.fallback_from) {
        const note = node('p',t('指定主笔 {from} 未完成，已回退由 {model} 汇总。',{from:routeLabel(job.conclusion.fallback_from),model}));
        note.className = 'work-fallback-note';
        conclusion.append(note);
      }
      const content = node('div'); content.className = 'work-final-text'; content.style.whiteSpace = 'pre-wrap';
      const hl = typeof preferences === 'undefined' || preferences.chatHighlights !== false;
      content.append(window.roundtableMarkdown.render(job.conclusion.text, {highlights: hl}));
      conclusion.append(content);
      window.weaverWorkActions?.append(conclusion, {
        speaker: model,
        text: job.conclusion.text,
        pinKey: `${job.id}:conclusion`,
        threadId: job.thread_id || job.id,
        title: job.task || '共同结论',
      });
      host.append(conclusion);
    }
    if (job.discussion_error) host.append(node('p',t(job.discussion_error)));
    if (!decision || !['completed','partial','failed'].includes(job.status)) return;
    const form = node('form'); form.className = 'work-decision';
    const heading = decision.reason === 'retry' ? '汇总未完成，是否重新汇总？' : decision.reason === 'partial' ? '有成员未完成这一轮。接下来怎么做？' : decision.questions.length ? '成员需要你确认' : '成员已提交意见，还要讨论几轮？';
    form.append(node('h3',t(heading)));
    for (const q of decision.questions) form.append(node('p',t('{action}：{title}',{action:routeLabel(q.model),title:q.text})));
    const label = node('label',`${t('讨论安排')} `); const rounds = node('select'); rounds.id = 'work-rounds';
    for (let n = 0; n <= decision.remaining; n++) {
      const option = n === 0 ? '现在汇总' : n === 1 ? '再讨论一轮后汇总' : '再讨论 {rounds} 轮后汇总';
      rounds.add(new Option(t(option,{rounds:n}),String(n)));
    }
    rounds.value = priorRounds ?? String(decision.reason === 'retry' ? 0 : Math.min(1,decision.remaining)); label.append(rounds);
    label.hidden = single;
    const direction = node('textarea'); direction.id = 'work-direction'; direction.rows = 2; direction.maxLength = 2000;
    direction.placeholder = t('补充要求或回答成员的问题（可选）');
    direction.setAttribute('aria-label',t('给参与成员的补充要求'));
    direction.value = priorDirection ?? '';
    const answering = decision.questions.length > 0;
    const cost = node('p'); const go = node('button'); go.id = 'work-discuss-go'; go.type = 'submit'; go.className = 'work-primary';
    function costHint() {
      cost.textContent = t(single ? '发送后会再调用这位成员一次。' : '本次最多调用模型 {count} 次，含最后一次汇总。',
        {count:Number(rounds.value) * count + 1});
      go.textContent = t(answering ? '跳过回答并继续' : single ? '重新生成结果' : Number(rounds.value) ? '开始讨论并汇总' : '生成共同结论');
    }
    rounds.onchange = costHint; costHint();
    const stop = node('button',t('结束任务')); stop.type = 'button'; stop.id = 'work-discuss-stop';
    stop.onclick = () => document.dispatchEvent(new Event('work:discussion-stop'));
    form.append(label);
    if (answering) {
      form.append(node('p',t('请在底部输入框回答。')),cost);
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
