"""Bounded local full-text search over files visible in a selected workspace."""
from time import monotonic


def search_files(files, query):
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 160:
        raise ValueError('请输入 1 到 160 个字符。')
    needle = query.strip().casefold()
    paths = files.list_files()
    matches = []
    skipped = scanned = 0
    deadline = monotonic() + 5
    truncated = False
    for path in paths:
        if scanned >= 200 or monotonic() >= deadline:
            truncated = True
            break
        scanned += 1
        try:
            text = files.read(path)['text']
        except (ValueError, OSError, RuntimeError):
            skipped += 1
            continue
        for number, line in enumerate(text.splitlines(), 1):
            offset = line.casefold().find(needle)
            if offset < 0:
                continue
            start = max(0, offset - 45)
            matches.append({'path': path, 'line': number, 'snippet': line[start:start + 220]})
            if len(matches) == 80:
                truncated = True
                break
        if truncated:
            break
    return {'matches': matches, 'scanned': scanned, 'skipped': skipped, 'truncated': truncated}
