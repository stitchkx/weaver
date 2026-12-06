"""Deliver explicitly applied workspace results."""
import asyncio
import hashlib
from os.path import normcase
from pathlib import PurePosixPath
from urllib.parse import quote

from aiohttp import web

from .work_files import _result


def register(app, mode, problem):
    async def result(request):
        async with mode.lock:
            mode.selected(request.query.get('workspace_id'))
            job = mode.job
            turns = [*job.get('turns', []), job] if job else []
            turn = next((row for row in turns if row['id'] == request.match_info['job_id']), None)
            change = next((row for row in turn['changes'] if row['id'] == request.match_info['change_id']), None) if turn else None
            if not change or not change['applied'] or not change.get('applied_sha256'):
                raise problem(404, '找不到已确认写入的文件。')
            try:
                data = await asyncio.to_thread(mode.files.read_bytes, change['path'])
            except (OSError, ValueError):
                raise problem(409, '文件已移动或无法读取。') from None
            digest = hashlib.sha256(data).hexdigest()
            if digest != change['applied_sha256']:
                path = normcase(change['path'])
                for later in reversed(turns[turns.index(turn) + 1:]):
                    for candidate in later['changes']:
                        if (candidate['applied'] and candidate.get('applied_sha256') == digest
                                and normcase(candidate['path']) == path):
                            return web.json_response({
                                'error': '文件已被后续交付覆盖。',
                                'code': 'delivery_superseded',
                                'superseded_by': {'job_id': later['id'], 'change_id': candidate['id']},
                            }, status=409, headers={'Cache-Control': 'no-store'})
                raise problem(409, '文件已被修改（可能是织雀的其他对话或外部程序）。')
        if request.query.get('view') == 'text':
            try:
                return web.json_response(await asyncio.to_thread(_result, change['path'], data),
                                         headers={'Cache-Control': 'no-store'})
            except (ValueError, OSError):
                raise problem(409, '无法预览文件。') from None
        name = quote(PurePosixPath(change['path']).name, safe='')
        return web.Response(body=data, content_type='application/octet-stream', headers={
            'Content-Disposition': f"attachment; filename*=UTF-8''{name}",
            'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        })

    app.router.add_get('/api/work/results/{job_id}/{change_id}', result, allow_head=False)
