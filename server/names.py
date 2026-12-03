"""Readable participant labels for current and archived local rooms."""
import re
from collections import Counter


def model_names(models):
    bases = [model.rsplit('/', 1)[-1] for model in models]
    totals = Counter(bases)
    seen = Counter()
    names = []
    for base in bases:
        seen[base] += 1
        names.append(f'{base} {seen[base]}号' if totals[base] > 1 else base)
    return names


def present(room):
    seats = room['seats']
    names = model_names([s.get('model') or re.sub(r'^\d+ · ', '', s['label']) for s in seats])
    # Modern seat labels remain stable when their model changes. Legacy labels start with an ordinal.
    names = [name if re.match(r'^\d+ · ', s['label']) else s['label'] for s, name in zip(seats, names)]
    by_author = {s['label']: name for s, name in zip(seats, names)}
    by_id = {s['id'].lower(): name for s, name in zip(seats, names)}
    def readable(text):
        return re.sub(r'@([sS]\d+)(?![A-Za-z0-9_])', lambda m: '@' + by_id.get(m[1].lower(), m[1]), text)
    messages = []
    source_number = 0
    for m in room['messages']:
        author = '用户' if m['kind'] == 'human' and room.get('mode') != 'import' else by_author.get(m['author'], m['author'])
        message = dict(m, display_author=author, display_text=readable(m['text']))
        if room.get('mode') == 'chat' and m['kind'] in ('human', 'ai') and m.get('tag') != 'summary':
            source_number += 1
            message['source_number'] = source_number
        messages.append(message)
    if room.get('mode') == 'chat':
        room = dict(room, chat_paused=room.get('chat_paused', False),
                    chat_roles=room.get('chat_roles', {}), chat_rule=room.get('chat_rule', ''))
    return dict(room, seats=[dict(s, display_name=n) for s, n in zip(seats, names)], messages=messages)
