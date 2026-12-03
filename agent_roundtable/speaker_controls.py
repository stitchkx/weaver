"""Interpret human speaker requests locally, before scheduling any paid turn."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Instruction:
    action: str
    subject: str
    complement: bool = False


# First mask quoted examples, then substitute grounded member references. The
# grammar operates on references regardless of the provider or display name.
QUOTES = re.compile(r'(?m:^[ \t]*>[^\n]*)|```[\s\S]*?(?:```|$)|`[^`\n]*(?:`|$)|“[^”]*(?:”|$)|「[^」]*(?:」|$)|『[^』]*(?:』|$)|"[^"\n]*(?:"|$)|‘[^’]*(?:’|$)|(?<!\w)\'[^\'\n]*(?:\'|$)')
PREVIOUS = r'(?:刚刚|刚才|刚|上次|最后|最近)(?:那[个位])?(?:一个|一位)?(?:说过话|发过言|说话|发言|回答|回复|开口)(?:过)?的(?:那[个位])?(?:成员|模型|人|AI)?|(?:上一[个位]|上一个|上一名|前一位|前一个)(?:发言者|发言人|(?:发言|回复|回答|说话)的(?:人|成员|模型)?|成员|模型)?|(?:刚才|刚刚)那[个位](?:成员|模型|人|AI)?'
ALL = r'(?:其余|剩下|其他|其它)(?:的)?(?:所有)?(?:人|成员|模型|席位)?|大家|所有(?:人|成员|模型)|全员|每个人'
REF = r'\x01g?\d+\x02'
GROUP = r'\x01g\d+\x02'
JOIN = r'(?:以及|还有|跟|和|与|及|、|,|，|\+|&|\s+)'
SUBJECT = rf'{REF}(?:\s*{JOIN}\s*{REF})*'
SPEAK = r'(?:回答|回复|回应|发言|开口|插话|插嘴|说话|说说|说|聊聊|讲讲|讲|参与|接话|补充|表态|发表意见|聊)'
ONE = r'(?:这一轮|这一回|这一次|这次|这轮|本轮|这回|本次|这条消息|这道题|这个问题)'
ONGOING = r'(?:从现在(?:起|开始)|接下来的每一轮|今后|往后|后续|以后|之后|一直|暂时|接下来)'
POLITE = r'(?:能不能|可不可以|能否|可以请|麻烦你|麻烦|拜托|请你|请|劳烦|要不然|要不|咱们|我们|还是)'
PREFIX = rf'(?:(?:{ONE}|{ONGOING}|{POLITE}|先|就|都|再|让|把|由)\s*)*'
TAIL = r'(?:一下子?|一会儿?|一阵子?|一轮|一轮就好|一声|两句|几句|一说|一讲|了|吧|哈|啦|呀|啊|哦|呢|就好(?:了)?|就行(?:了)?|可以吗|好吗|行吗|谢谢|呗|嘛|吗|么|[？?])*$'
SKIP = rf'(?:(?:别|不用|不必|不要|无需|不需要|不要再|别再|不用再)(?:再|来|参与)?{SPEAK}|先?歇(?:一歇|会儿?|一下)|休息休息|休息|听着|听一听|听听|旁听|(?:当|做|作)(?:个|一[名个])?听众|闭麦|保持安静|暂停发言|静音)'
RESUME = rf'(?:解除静音|取消静音|解禁|开麦|(?:可以|恢复|重新)(?:再|继续)?{SPEAK})'


def interpret(clause, turn_scope=False):
    """Match speech acts, keeping negation, scope, and subject separate."""
    clause = clause.strip()
    if re.search(r'(?:是什么意思|是什么含义|意味着什么|怎么理解|这句话怎么解释|是怎么回事)[？?]?$', clause):
        return None
    prefix = re.match(PREFIX, clause)[0]
    body = clause[len(prefix):].strip()
    scoped = bool(re.search(ONE, prefix)) or (turn_scope and not re.search(ONGOING, prefix))
    # Plain questions about permission, reports, or negated imperatives do
    # not grant permission or change the future state of a member.
    if re.search(r'(?:吗|么|[?？])$', body) and not (re.search(POLITE, prefix) or re.search(r'(?:好吗|行吗|可以吗)[?？]?$', body)):
        return None
    # Names before and after an operator have the same representation.
    exception = re.fullmatch(rf'除(?:了|去)?\s*({SUBJECT})\s*(?:以外|之外|外)?\s*(?:、\s*)?({GROUP})?\s*(.+)', body)
    if exception:
        member, _, predicate = exception.groups()
        # Reuse the same predicate grammar with the complement as subject.
        inner = interpret(member + predicate, scoped) if not predicate.startswith(('除', '、')) else None
        if inner and inner.subject == member:
            return Instruction(inner.action, member, complement=True)
    exclusion = re.fullmatch(rf'除(?:了|去)?\s*({SUBJECT})\s*(?:以外|之外|外)?', body)
    if exclusion:
        return Instruction('exclude', exclusion[1])
    negative = re.fullmatch(rf'(?:不用|不必|不要|别|不)(?:再)?让\s*({SUBJECT})\s*(?:再|来)?{SPEAK}{TAIL}', body)
    if negative:
        return Instruction('exclude' if scoped else 'mute', negative[1])
    topic = r'(?:这个问题|这道题|我的问题|一下这个问题|这一题|问题)'
    exclusive = re.fullmatch(rf'(?:只|仅)(?:想听听|想听|听听|听|需要|让|要|请|由|有|限)?\s*({SUBJECT})(?:\s*(?:一个人|自己|单独|来|先|直接)*{SPEAK}(?:一下|看看)?(?:{topic})?{TAIL}|\s*(?:的)?(?:意见|看法|观点|回答|声音)?\s*{TAIL})', body)
    if exclusive:
        return Instruction('persistent_only' if re.search(ONGOING, prefix) else 'only', exclusive[1])
    object_first = re.fullmatch(rf'(解除静音|取消静音|静音|跳过)\s*({SUBJECT})\s*{TAIL}', body)
    if object_first:
        action = {'静音': 'exclude' if scoped else 'mute', '跳过': 'exclude'}.get(object_first[1], 'unmute')
        return Instruction(action, object_first[2])
    subject_first = re.fullmatch(rf'({SUBJECT})\s*({PREFIX})(.*)', body)
    if subject_first:
        subject, modifiers, predicate = subject_first.groups()
        if re.fullmatch(SKIP + TAIL, predicate):
            local_scope = re.search(ONE, modifiers) or (scoped and not re.search(ONGOING, modifiers))
            return Instruction('exclude' if local_scope else 'mute', subject)
        if re.fullmatch(RESUME + TAIL, predicate):
            return Instruction('unmute', subject)
        if re.fullmatch(rf'(?:单独|独自|一个人|自己|来|先|都|接着|继续|一起|轮流)*{SPEAK}(?:{topic})?{TAIL}', predicate):
            return Instruction('include', subject)
    # A clearly requested but ungrounded target must not fall back to all.
    if re.match(r'(?:只(?:让|请|听|由)|解除静音|取消静音|静音|跳过|除(?:了|去))', body) and (re.search(REF, body) or re.search(SPEAK, body)):
        raise ValueError('无法确定发言成员，请使用 @完整成员名 或席位 ID。')
    return None


class SpeakerParser:
    def __init__(self, seats, previous):
        self.ids = {s.id for s in seats}
        self.previous = previous
        aliases = {}
        exact = {}
        for seat in seats:
            base = seat.model.rsplit('/', 1)[-1]
            names = {seat.id, seat.label, seat.model, base, re.sub(r'\s+\d+号$', '', seat.label)}
            for alias in names - {'', '?'}:
                exact.setdefault(alias.casefold(), set()).add(seat.id)
            for source in (base, seat.label):
                # Use whole model-name components (sol in sol-2, etc.).
                names.update(re.findall(r'[A-Za-z]{2,}', source))
            for alias in names - {'', '?'}:
                aliases.setdefault(alias.casefold(), set()).add(seat.id)
        aliases.update(exact)
        self.aliases = aliases
        members = '|'.join(map(re.escape, sorted(aliases, key=len, reverse=True)))
        self.names = re.compile(rf'(?<![A-Za-z0-9_.@-])(@?)(?P<name>{members})(?![A-Za-z0-9_-]|\.[A-Za-z0-9])|(?<![A-Za-z0-9_.@-])@(?=[\w-])(?P<unknown>[\w.-]+)|(?P<prev>{PREVIOUS})|(?P<group>{ALL})|(?<![A-Za-z0-9_.@-])[A-Za-z][A-Za-z0-9_.-]*', re.I)

    def parse(self, text):
        refs = []

        def mark(match):
            name = (match['name'] or '').casefold()
            group = match['group'] or ''
            kind = ('others' if group.startswith(('其', '剩')) else 'all') if group else 'member'
            ids = self.aliases.get(name, set()) if not match['prev'] else ({self.previous} if self.previous else set())
            refs.append((kind, ids, bool(match[1] or match['unknown'])))
            marker = 'g' if group else ''
            return f'\x01{marker}{len(refs)-1}\x02'

        text = QUOTES.sub(' 引文 ', text.replace('\x01', ' ').replace('\x02', ' '))
        marked = self.names.sub(mark, text)
        marked = re.sub(r'[^\S\n]+', ' ', marked)
        # Attach a group predicate to its explicit exception.
        marked = re.sub(rf'(除(?:了|去)?\s*{SUBJECT}\s*(?:以外|之外|外)?)\s*[,，]\s*(?=(?:{GROUP}\s*)?{PREFIX}(?:{SPEAK}|{SKIP}|{RESUME}))', r'\1、', marked)
        # A vocative and its second-person predicate form a single clause.
        marked = re.sub(rf'({REF})\s*[,，]\s*你(?:们)?(?=\s*(?:{PREFIX})(?:{SKIP}|{RESUME}|{SPEAK}))', r'\1 ', marked)
        # A comma joining two names before a predicate belongs to the list.
        marked = re.sub(rf'(^|[，,。；;！!：:\n])({PREFIX}(?:(?:只|仅)(?:让|请|由)?)?\s*{SUBJECT})\s*[,，]\s*(?={REF}\s*(?:[、,，和与]|{SKIP}|{SPEAK}|来{SPEAK}))', r'\1\2、', marked)
        clauses = re.split(r'[，,。；;！!：:\n]', marked)
        instructions = []
        mentions = set()

        def references(subject):
            return [refs[int(token[1:-1].lstrip('g'))] for token in re.findall(REF, subject)]

        def unique(ids):
            if len(ids) != 1:
                raise ValueError('无法唯一确定成员，请使用完整成员名（含同名编号）或席位 ID。')
            return ids

        turn_scope = any(re.match(rf'\s*(?:{POLITE})*{ONE}', c) for c in clauses)
        scope = ''
        for index, clause in enumerate(clauses):
            if re.fullmatch(rf'\s*{ONE}\s*', clause):
                scope = clause.strip()
                continue
            instruction = interpret(scope + clause, turn_scope)
            if instruction and instruction.action == 'exclude' and clause.lstrip().startswith('除'):
                following = clauses[index + 1] if index + 1 < len(clauses) else ''
                if re.match(r'\s*(?:还)?(?:有(?:什么|哪些|谁)|哪(?:些|个)|谁)', following):
                    instruction = None
            scope = ''
            if instruction:
                instructions.append(instruction)
            else:
                for kind, ids, explicit in references(clause):
                    if explicit:
                        mentions.update(unique(ids))

        named = set(mentions)
        for instruction in instructions:
            for kind, ids, _ in references(instruction.subject):
                if kind == 'member':
                    named.update(unique(ids))
        included = set(mentions)
        has_inclusion = bool(mentions)
        only = None
        excluded = set()
        changes = []
        for instruction in instructions:
            selected = set()
            for kind, ids, _ in references(instruction.subject):
                if kind == 'others' and not named:
                    raise ValueError('请说明「其他成员」是指谁以外的成员。')
                selected.update(self.ids - named if kind == 'others' else self.ids if kind == 'all' else ids)
            if instruction.complement:
                selected = self.ids - selected
            if instruction.action in ('only', 'persistent_only'):
                if only is not None and selected != only:
                    raise ValueError('这条消息包含不同的唯一发言人，请明确本轮成员。')
                if instruction.action == 'persistent_only':
                    changes.append(('mute', self.ids - selected))
                only = selected
            elif instruction.action == 'include':
                has_inclusion = True
                included.update(selected)
            elif instruction.action == 'exclude':
                excluded.update(selected)
            else:
                changes.append((instruction.action, selected))
        candidates = included if has_inclusion else self.ids
        if only is not None:
            candidates = only
        return candidates - excluded, changes
