"""Bounded peer discussion and one explicitly authorized synthesis per task."""
import secrets


MAX_ROUNDS = 3


def successful_models(job):
    return [r['model'] for r in job['calls'] if r['phase'] == 'proposal' and r['status'] == 'completed']


def prompt_user(job, rows, reason='rounds'):
    questions = [dict(model=r['model'], text=r['question']) for r in rows if r.get('question')]
    remaining = MAX_ROUNDS - job.get('round', 0) if len(successful_models(job)) >= 2 else 0
    job['decision'] = dict(id=secrets.token_hex(16), reason=reason, questions=questions,
                           remaining=remaining)


def record(row):
    entry = dict(model=row['model'], phase=row['phase'], round=row.get('round', 0), summary=row['summary'][:3200])
    if row.get('question'):
        entry['question'] = row['question']
    return entry


def next_messages(mode, phase):
    job = mode.job
    rows = [r for r in job['calls'] if r['status'] == 'completed' and r['phase'] != 'synthesis']
    success = [record(r) for r in rows]
    payload = dict(mode.context, discussion=success, user_decisions=job.get('directions', []), phase=phase)
    # A member can see the actual proposed edits as well as the discussion about them.
    payload['proposed_files'] = [dict(model=c['model'], phase=c['phase'], path=c['path'], text=c['text']) for c in job['changes']]
    try:
        messages = mode.messages(payload)
    except mode.problem as exc:
        if exc.status != 413:
            raise
        # Keep attribution, user choices, and peer remarks when documents exceed the context window.
        payload['files'] = list(mode.context['files'])
        payload['proposed_files'] = [dict(model=c['model'], path=c['path'], phase=c['phase']) for c in job['changes']]
        payload['context_note'] = 'Large file contents omitted. Base conclusions on the supplied opinions; omit replacement files if their full content is missing.'
        payload.pop('workspace_file_list', None)
        payload.pop('conversation', None)
        for item in payload['discussion']:
            item['summary'] = item['summary'][:900]
        messages = mode.messages(payload)
    if phase == 'discussion':
        instruction = ('Respond directly to a specific point from another member, explain agreement or disagreement and improve the solution. '
                       'Use the user decisions to guide your answer. Ask a concrete blocking question using the optional JSON string question only if the team needs user input.')
    elif len(successful_models(job)) == 1:
        instruction = ('Complete the task using your earlier question and the user’s reply. Provide one answer in summary. '
                       'Include only the final recommended files in changes. Never claim a staged file was written.')
    else:
        instruction = ('Write ONE self-contained team conclusion in summary, grounded in the actual discussion. Resolve differences where possible and identify any unresolved disagreement. '
                       'Give the user the deliverable in their language. In changes include only the final recommended files. Never claim a staged file was written.')
    messages[0]['content'] += ' ' + instruction
    return messages


def synthesis_seat(job, seats):
    preferred = job.get('summary_model')
    if preferred:
        match = next((s for s in seats if s.model == preferred), None)
        if match is not None:
            return match, None
        return seats[0], preferred
    return seats[0], None


def launch_next(mode):
    job = mode.job
    phase = 'discussion' if job['round'] < job['until_round'] else 'synthesis'
    messages = next_messages(mode, phase)
    eligible = set(successful_models(job))
    seats = [s for s in mode.seats if s.model in eligible]
    if not seats or (phase == 'discussion' and len(seats) < 2):
        raise mode.problem(409, '至少需要两位已提交意见的成员才能讨论。')
    if phase == 'discussion':
        target_seats = seats
    else:
        chosen, fallback_from = synthesis_seat(job, seats)
        target_seats = [chosen]
        if fallback_from:
            job['summary_fallback_from'] = fallback_from
        else:
            job.pop('summary_fallback_from', None)
    mode.ensure_capacity(len(target_seats))
    if phase == 'discussion':
        job['round'] += 1
    job.update(phase=phase, status='running', decision=None)
    mode.launch(target_seats, messages)


async def after_pass(mode, rows):
    job = mode.job
    if job['status'] == 'cancelled':
        job['decision'] = None
        return
    good = [r for r in rows if r['status'] == 'completed']
    phase = job['phase']
    if phase in ('proposal', 'review'):
        if phase == 'review':
            vote_summary = {}
            for row in good:
                if vote := row.get('vote'):
                    counts = vote_summary.setdefault(vote['seat'], dict(approve=0, revise=0))
                    counts[vote['stance']] += 1
            job['vote_summary'] = vote_summary
        if len(good) >= 2:
            if (phase == 'proposal' and job.get('auto_summary')
                    and len(good) == len(rows)
                    and not any(row.get('question') for row in good)):
                job.setdefault('round', 0)
                job['until_round'] = job['round'] + int(job.get('auto_rounds', 0))
                launch_next(mode)
            else:
                prompt_user(job, good)
        elif any(row.get('question') for row in good):
            prompt_user(job, good, 'clarify')
        elif (phase == 'proposal' and len(good) == 1 and len(rows) == 1
              and len(job.get('models') or []) == 1):
            await mode.auto_apply_changes(job)
    elif phase == 'discussion':
        if len(good) != len(rows) or any(r.get('question') for r in good):
            prompt_user(job, good, 'clarify' if len(good) == len(rows) else 'partial')
        else:
            launch_next(mode)
    elif phase == 'synthesis':
        if good:
            conclusion = dict(model=good[0]['model'], text=good[0]['summary'])
            if job.get('summary_fallback_from'):
                conclusion['fallback_from'] = job['summary_fallback_from']
            job['conclusion'] = conclusion
            job['decision'] = None
            await mode.auto_apply_changes(job)
        else:
            preferred = job.get('summary_model')
            failed_model = rows[0]['model'] if rows else None
            if (preferred and failed_model == preferred and not job.get('summary_fallback_from')
                    and job.get('auto_summary')):
                eligible = set(successful_models(job))
                fallback = next((s for s in mode.seats if s.model in eligible and s.model != preferred), None)
                if fallback is not None:
                    job['summary_fallback_from'] = preferred
                    try:
                        messages = next_messages(mode, 'synthesis')
                        mode.ensure_capacity(1)
                        job.update(phase='synthesis', status='running', decision=None)
                        mode.launch([fallback], messages)
                        return
                    except Exception:
                        job.pop('summary_fallback_from', None)
            prompt_user(job, [], 'retry')


async def decide(mode, jid, data):
    async with mode.lock:
        job = mode.current(jid)
        decision_id = data['decision_id']
        rounds, direction = data['rounds'], data['direction']
        if not isinstance(decision_id, str) or type(rounds) is not int or not isinstance(direction, str) or len(direction) > 2000:
            raise mode.problem(400, '讨论参数无效。')
        for prior in job.get('directions', []):
            if prior['id'] == decision_id:
                if prior['rounds'] == rounds and prior['text'] == direction.strip():
                    return job
                raise mode.problem(409, '这个决定已经提交。')
        mode.idle()
        decision = job.get('decision')
        if not decision or decision['id'] != decision_id or any(c['applied'] for c in job['changes']):
            raise mode.problem(409, '当前任务没有等待讨论安排。')
        if not 0 <= rounds <= decision['remaining']:
            raise mode.problem(400, '所选轮数超过本次任务上限。')
        models = successful_models(job)
        if decision['questions'] and len(models) == 1 and not direction.strip():
            raise mode.problem(400, '请先回答成员的问题。')
        preferred = job.get('summary_model')
        synth_model = preferred if preferred and preferred in models else models[0]
        needed = models if rounds else [synth_model]
        direct = await mode.authorized(needed)
        if job.get('decision') is not decision:
            raise mode.problem(409, '本次讨论已结束。')
        if not mode.seats or not set(needed) <= {seat.model for seat in mode.seats}:
            state = job.get('discussion_context')
            if state is None:
                raise mode.problem(409, '此历史任务缺少文件快照，请在对话中继续提问。')
            mode.base, mode.context = state['base'], state['context']
            service = mode.service()
            tid = job.get('thread_id', jid)
            mode.seats = [mode.local_seat(dict(id=r['seat'], owner='owner', label=r['model'], model=r['model'], room_id=tid, calls=service.calls),
                                         r['model'] in direct, service.providers) for r in job['calls'] if r['phase']=='proposal' and r['status']=='completed' and r['model'] in needed]
        job.setdefault('round', 0)
        job.setdefault('directions', []).append(dict(id=decision_id, after_round=job['round'], rounds=rounds, text=direction.strip()))
        job['until_round'] = job['round'] + rounds
        try:
            launch_next(mode)
        except Exception:
            job['directions'].pop()
            raise
        return job
