import socket
import unittest
from unittest.mock import patch

from agent_roundtable.seats import Reply, SeatError
from server.diagnostics import RecentCalls
from server.local import LocalSeat, gateway_status


class DiagnosticsTests(unittest.TestCase):
    def test_offline_catalog(self):
        with socket.socket() as unused:
            unused.bind(('127.0.0.1', 0))
            host, port = unused.getsockname()
            with patch('server.local.GATEWAY', (host, port)):
                self.assertEqual(gateway_status(), {'address': f'http://{host}:{port}/v1',
                                                   'reachable': False, 'catalogStatus': 'offline', 'models': []})

    def test_bounded_history_failure_and_url_redaction(self):
        calls = RecentCalls()
        for i in range(50):
            calls.call('direct', f'm{i}', Reply, 'private body', 0, 0, True)
        calls.call('direct', 'https://private.example', Reply, 'private body', 0, 0, True)
        seat = LocalSeat('s1', 'owner', 'GPT', 'codex/gpt-test', calls=calls)
        with patch('server.local.gateway_json', side_effect=SeatError('private error')), self.assertRaises(SeatError):
            seat.reply([{'role': 'user', 'content': 'private prompt'}], 32)
        rows = calls.snapshot()
        self.assertEqual(len(rows), 50)
        self.assertFalse(rows[0]['success'])
        self.assertIsNone(rows[0]['usage'])
        self.assertIsNone(rows[1]['model'])
        self.assertEqual(rows[-1]['model'], 'm2')
        self.assertNotIn('private', str(rows))
        self.assertEqual(RecentCalls().snapshot(), [])
