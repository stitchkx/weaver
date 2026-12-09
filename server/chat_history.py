"""Restore conversation data without starting the engine or replaying commands."""
from dataclasses import asdict
import re

from agent_roundtable.budget import BudgetConfig, Charge
from agent_roundtable.chat import ChatRoom, ChatTurn
from agent_roundtable.context import BuiltContext
from agent_roundtable.room import Message, RoomConfig, _grams


CHAT_FIELDS = ('chat_roles', 'chat_rule', 'chat_mode', 'chat_style', 'chat_pace', 'chat_rounds', 'chat_paused')
ENGINE_FIELDS = ('segment', 'round_no', 'errors', 'muted', 'question_index', 'completed',
                 'revision', 'summary_through', 'summary_attempted_at', 'discussion_round')


def checkpoint(room, accepted, reservation=None):
    # Explicit data fields only. Seat objects hold provider clients and credentials.
    return dict(version=1, config=asdict(room.budget.cfg), messages=[asdict(m) for m in room.messages],
                summary=room.summary.id if room.summary else None, accepted=accepted,
                charges=[asdict(c) for c in room.budget.charges], renewals=room.budget.renewals,
                pending=[s.id for s in room.pending], failures=[dict(seat=t.seat.id,
                    last_message=t.last_message, segment=t.segment, revision=t.revision,
                    summary_sources=t.summary_sources, summary_refs=sorted(t.summary_refs),
                    automatic=t.automatic, context=asdict(t.context)) for t in room.failures],
                reservation=reservation, **{key: getattr(room, key) for key in ENGINE_FIELDS})


def restore(snapshot, engine, seats):
    if engine is not None and engine['version'] != 1:
        raise ValueError('不支持的聊天记录版本。')
    engine = engine or {}
    if 'config' in engine:
        budget = BudgetConfig(**engine['config'])
    else:
        # Old display snapshots stored only the total and per-seat caps.
        limit = snapshot['limit']
        reply = min(400, limit // 2)
        budget = BudgetConfig(room_tokens=limit, reply_tokens=reply,
                              context_tokens=min(3000, limit - reply),
                              converge_at=snapshot.get('converge_at', .8))
    room = ChatRoom(RoomConfig(room_id=snapshot['id'], topic=snapshot['topic'], owner='owner',
                               mode='chat', max_admins=0, budget=budget), seats)
    room._started = True
    room.temporary = snapshot.get('temporary', False)
    room.budget.limit = snapshot['limit']
    room.budget.spent = snapshot['spent']
    for row in snapshot['seats']:
        sid = row['id']
        room.budget.by_seat[sid] = row['spent']
        room.budget.seat_limit[sid] = row.get('cap')
        if row.get('muted'):
            room.muted[sid] = 'admin'
    for key in CHAT_FIELDS:
        if key in snapshot:
            setattr(room, key, snapshot[key])
    labels = {s.label: s.id for s in seats}
    raw = {m['id']: m for m in engine.get('messages', [])}
    sources = 0
    for entry in snapshot['messages']:
        kind, tag = entry['kind'], entry.get('tag', '')
        if kind == 'system' and not entry.get('message_id') and tag != 'topic':
            room.events.append({'type': 'history_notice', 'entry': entry})
            if not engine and tag == 'error':
                sid = labels.get(entry['text'].removesuffix(' 本次未能回复。'))
                if sid:
                    room.errors[sid] += 1
            continue
        mid = entry.get('message_id') or f'm{len(room.messages) + 1:04d}'
        if mid in raw:
            message = Message(**raw[mid])
        else:
            seat_id = (entry.get('seat_id') or labels.get(entry['author'])) if kind == 'ai' else None
            message = Message(mid, '', kind, entry['author'], entry['text'], tag=tag, seat_id=seat_id)
        if kind == 'human':
            room.question_index = len(room.messages)
        room.messages.append(message)
        room.events.append({'type': 'message', 'message': asdict(message)})
        if entry.get('pinned', tag == 'topic'):
            room.pinned.add(mid)
        if kind == 'ai' and tag != 'pass':
            room._recent_grams.append(_grams(message.text))
        if kind in ('human', 'ai') and tag != 'summary':
            sources += 1
        if not engine and message.seat_id in room.errors:
            room.errors[message.seat_id] = 0
        if not engine and tag == 'summary':
            partial = re.match(r'阶段摘要（截至第 (\d+) 条发言，', message.text)
            room.summary = message
            room.summary_through = min(sources, int(partial[1])) if partial else sources
            room.summary_attempted_at = sources
        if mid == engine.get('summary'):
            room.summary = message
    for key in ENGINE_FIELDS:
        if key in engine:
            setattr(room, key, engine[key])
    room.budget.charges = [Charge(**c) for c in engine.get('charges', [])]
    room.budget.renewals = engine.get('renewals', [])
    room.pending = [room.by_id[s] for s in engine.get('pending', [])]
    for failed in engine.get('failures', []):
        fields = dict(failed, seat=room.by_id[failed['seat']], context=BuiltContext(**failed['context']),
                      summary_refs=frozenset(failed['summary_refs']))
        room.failures.append(ChatTurn(**fields))
    # A killed process cannot settle an outstanding call. Charge its reserved
    # maximum once, when the recovered checkpoint is committed, without retrying.
    if reservation := engine.get('reservation'):
        room.budget.charge(reservation['seat'], reservation['input'], reservation['output'], True)
    return room
