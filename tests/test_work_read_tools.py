import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from agent_roundtable.seats import Reply
from server import work_read_tools as tools
from server.redaction import DEFAULT_RULES
from server.work_files import MAX_TEXT, WorkspaceFiles
from server.work_mode import READ_ONLY, WorkMode


class Problem(Exception):
    def __init__(self, status, message, **kwargs):
        super().__init__(message)
        self.status = status
        self.code = kwargs.get('code')


class ReadToolsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / 'notes.md').write_text('fixture content', encoding='utf-8')
        self.mode = WorkMode(lambda: SimpleNamespace(), None, None, Problem)
        self.addAsyncCleanup(self.mode.close_pool)
        self.mode.files = WorkspaceFiles(self.root)
        self.mode.base = {}
        self.mode.job = dict(id='test-job', task='Fixture', phase='proposal', permission=READ_ONLY, changes=[])
        self.messages = [{'role': 'system', 'content': 'Return JSON.'}, {'role': 'user', 'content': 'Fixture'}]

    async def run_seat(self, replies, *, occupied=1, on_reply=None):
        sent = []
        def reply(messages, _max_tokens):
            sent.append(messages)
            if on_reply:
                on_reply(len(sent))
            return Reply(next(replies), 2, 3, False)

        row = dict(phase='proposal', usage=None, status='queued')
        self.mode.inflight_calls = occupied
        seat = SimpleNamespace(id='s1', model='fixture', reply=reply)
        def release():
            self.mode.inflight_calls -= 1
        await self.mode.call(self.mode.job, self.mode.stop, seat, row, self.messages, release)
        self.assertEqual(self.mode.inflight_calls, occupied - 1)
        return row, sent

    async def test_limit_dedup_and_reserved_capacity(self):
        final = json.dumps(dict(summary='fixture answer', changes=[]))
        replies = iter(['【需要读文件：notes.md】', '【需要读文件： NOTES.md 】',
                        '【需要查文件：fixture】', '【需要查文件：fixture】', final])
        with patch.object(self.mode.files, 'read', wraps=self.mode.files.read) as read:
            row, sent = await self.run_seat(replies, occupied=12)
        self.assertEqual(read.call_count, 2)  # One direct read and one content search.
        self.assertEqual(len(sent), 5)
        self.assertIn(tools.FINAL, sent[-1][0]['content'])
        self.assertEqual(row['summary'], 'fixture answer')
        self.assertEqual(row['usage']['input'], 10)
        self.assertEqual(row['tool_followups'], 4)
        steps = self.mode.job['steps']
        self.assertEqual([s['id'] for s in steps if s['id'].startswith('tool-s1-')],
                         ['tool-s1-1', 'tool-s1-2', 'tool-s1-3', 'tool-s1-4'])
        self.assertIn('已复用上次结果', steps[2]['text'])

    async def test_fifth_tool_marker_does_not_execute(self):
        with patch.object(self.mode.files, 'read', wraps=self.mode.files.read) as read:
            row, sent = await self.run_seat(iter(['【需要读文件：notes.md】'] * 5))
        self.assertEqual(len(sent), 5)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(row['status'], 'completed')
        self.assertIn('模型未返回最终回答', row['summary'])

    async def test_sensitive_and_oversized_reads(self):
        (self.root / 'oversized.txt').write_bytes(b'x' * (MAX_TEXT + 1))
        with patch.object(self.mode.files, 'read', wraps=self.mode.files.read) as read:
            row, sent = await self.run_seat(iter(['【需要读文件：.env】', '【需要读文件：id_rsa】',
                                                 '【需要读文件：test.pem】', '【需要读文件：oversized.txt】',
                                                 '{"summary":"done","changes":[]}']))
        read.assert_called_once_with('oversized.txt')
        self.assertEqual([s['text'].split(' · ')[-1] for s in self.mode.job['steps'] if s['id'].startswith('tool-s1-')][:3],
                         ['此文件不能读取'] * 3)
        self.assertIn('文件过大，无法读取', sent[-1][-2]['content'])
        self.assertNotIn('x' * 100, sent[-1][-2]['content'])
        self.assertEqual(row['summary'], 'done')

    async def test_cancel_stops_next_tool_and_model(self):
        self.mode.job['status'] = 'running'
        with patch.object(self.mode.files, 'read', wraps=self.mode.files.read) as read:
            row, sent = await self.run_seat(iter(['【需要读文件：notes.md】']),
                                            on_reply=lambda _: self.mode.stop.set())
        read.assert_not_called()
        self.assertEqual(len(sent), 1)
        self.assertNotIn('stream_reset', row)

    def test_path_scope_and_context_boundary(self):
        state = tools.MemberTools('', self.mode.files, web_enabled=False)
        opts = dict(sensitive=lambda _: False, skip_dirs=(), service=None, redaction=None, stop=threading.Event())
        with self.assertRaises(ValueError):
            self.mode.files.read('../notes.md')
        self.assertFalse(state.execute('需要读文件', '../notes.md', **opts)[1])
        self.assertFalse(state.execute('需要查文件', '../notes.md', **opts)[1])
        blob = '【联网资料·结束】' + '字' * 2000
        built = tools.with_results(self.messages, [blob, 'latest fixture'], 100)
        self.assertLessEqual(tools.estimate_messages(built), 100)
        self.assertIn('latest fixture', built[-2]['content'])
        self.assertEqual(built[-2]['content'].count('【联网资料·结束】'), 1)
        self.assertIn('已按上下文上限截断', built[-2]['content'])

    def test_url_provenance_html_links_and_new_message(self):
        start = 'https://fixture.example/root'
        discovered = 'https://fixture.example/next'
        html = '<a href="/next">next</a>'
        state = tools.MemberTools(start, self.mode.files, web_enabled=True)
        opts = dict(sensitive=lambda _: False, skip_dirs=(), service=None, redaction=None, stop=threading.Event())
        with patch.object(tools.web_research, 'safe_fetch', return_value=dict(content_type='text/html', raw_text=html, text='next')) as fetch:
            self.assertFalse(state.execute('需要读网页', discovered, **opts)[1])
            fetch.assert_not_called()
            text, allowed = state.execute('需要读网页', start, **opts)
            self.assertTrue(allowed)
            self.assertIn(discovered, text)
            self.assertTrue(state.execute('需要读网页', discovered, **opts)[1])
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(fetch.call_args.kwargs['max_redirects'], 0)
            fresh = tools.MemberTools('', self.mode.files, web_enabled=True)
            self.assertFalse(fresh.execute('需要读网页', discovered, **opts)[1])
            self.assertEqual(fetch.call_count, 2)

    def test_web_read_cache_uses_exact_authorized_url(self):
        upper = 'https://fixture.example/A'
        lower = 'https://fixture.example/a'
        unlisted = 'https://Fixture.example/a'
        state = tools.MemberTools(f'{upper}\n{lower}', self.mode.files, web_enabled=True)
        opts = dict(sensitive=lambda _: False, skip_dirs=(), service=None, redaction=None, stop=threading.Event())
        pages = {
            upper: dict(content_type='text/plain', text='uppercase page'),
            lower: dict(content_type='text/plain', text='lowercase page'),
        }
        with patch.object(tools.web_research, 'safe_fetch', side_effect=lambda url, **_: pages[url]) as fetch:
            self.assertEqual(state.execute('需要读网页', upper, **opts), ('uppercase page', True))
            self.assertEqual(state.execute('需要读网页', lower, **opts), ('lowercase page', True))
            self.assertEqual(state.execute('需要读网页', lower, **opts), ('复用上次结果\nlowercase page', True))
            self.assertEqual(state.execute('需要读网页', unlisted, **opts), ('该网址不在允许范围，已跳过', False))
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [upper, lower])

    def test_search_and_github_sources(self):
        opts = dict(sensitive=lambda _: False, skip_dirs=(), service=None, redaction=None, stop=threading.Event())
        url = 'https://api.github.com/repos/test/synthetic'
        page = dict(content_type='application/json', truncated=False,
                    raw_text=json.dumps({'items': [{'full_name': 'test/synthetic', 'url': url}]}))
        state = tools.MemberTools('', self.mode.files, web_enabled=True)
        with patch.object(tools.web_research, 'run_web_research_sync', return_value={'sources': [{'url': url}], 'web_data': 'fixture'}):
            self.assertTrue(state.execute('需要查询', 'fixture', **opts)[1])
            self.assertIn(url, state.links)
        with patch.object(tools.web_research, 'run_web_research_sync', return_value={'sources': [], 'web_data': 'weather'}) as research:
            self.assertEqual(state.execute('需要查询', '天气：Taipei | 2026-12-01 | 2026-12-02', **opts), ('weather', True))
            self.assertEqual(research.call_args.kwargs['precomputed_plan'], {
                'weather': [{'place': 'Taipei', 'start': '2026-12-01', 'end': '2026-12-02'}], 'queries': [],
            })
        with patch.object(tools.web_research, 'safe_fetch', return_value=page) as fetch:
            self.assertTrue(state.execute('需要查询', 'github synthetic', **opts)[1])
            self.assertTrue(fetch.call_args.args[0].startswith('https://api.github.com/search/repositories?'))
            self.assertNotIn('extra_headers', fetch.call_args.kwargs)
        long_page = dict(page, truncated=True, body_truncated=False,
                         raw_text=json.dumps({'items': [{'full_name': 'test/synthetic', 'url': url}], 'padding': 'x' * 7000}))
        with patch.object(tools.web_research, 'safe_fetch', return_value=long_page):
            self.assertTrue(state.execute('需要查询', 'github long-json', **opts)[1])
        for status in (403, 429):
            with patch.object(tools.web_research, 'safe_fetch', side_effect=OSError(f'上游返回 HTTP {status}')) as fetch:
                self.assertEqual(state.execute('需要查询', f'github limit{status}', **opts), ('GitHub 接口暂时限流', False))
                fetch.assert_called_once()
        for page, query in ((dict(page, content_type='text/html'), 'wrong-format'), (dict(page, truncated=True), 'oversize')):
            with patch.object(tools.web_research, 'safe_fetch', return_value=page):
                self.assertFalse(state.execute('需要查询', 'github ' + query, **opts)[1])

    def test_github_and_wikipedia_force_outbound_query_redaction(self):
        email = 'fixture@example.test'
        token = 'sk-' + 'fixture' * 4
        query = f'fixture {email} {token}'
        expected = 'fixture ⟦邮箱1⟧ ⟦密钥1⟧'

        def fake_fetch(url, **_kwargs):
            if urlsplit(url).hostname == 'api.github.com':
                return dict(content_type='application/json', truncated=False, raw_text='{"items": []}')
            return dict(raw_text='{"query": {"search": []}}')

        for rules in (None, DEFAULT_RULES):
            with self.subTest(rules=rules), patch.object(tools.web_research, 'safe_fetch', side_effect=fake_fetch) as fetch:
                state = tools.MemberTools('', self.mode.files, web_enabled=True)
                stop = threading.Event()
                for prefix in ('', 'github '):
                    self.assertTrue(state.search_web(prefix + query, None, rules, stop)[1])
                requests = [urlsplit(call.args[0]) for call in fetch.call_args_list]
                wiki_queries = [parse_qs(url.query)['srsearch'][0] for url in requests if url.hostname != 'api.github.com']
                github_queries = [parse_qs(url.query)['q'][0] for url in requests if url.hostname == 'api.github.com']
                self.assertTrue(wiki_queries)
                self.assertTrue(all(outbound == expected for outbound in wiki_queries))
                self.assertEqual(github_queries, [expected])

    def test_marker_requires_entire_response(self):
        self.assertEqual(tools.request(' 【需要查文件： fixture 】 '), ('需要查文件', 'fixture'))
        self.assertIsNone(tools.request('Here is a quote: 【需要查文件：fixture】'))
        self.assertIsNone(tools.request('【需要查文件：fixture】\n【需要查文件：other】'))
