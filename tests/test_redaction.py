import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_roundtable.seats import Reply, SeatError
from server.diagnostics import RecentCalls
from server.redaction import RedactionStats, has_residual_placeholder, redact, restore, valid_cn_id, valid_luhn
from server.store import Store


class RedactionTests(unittest.TestCase):
    def test_types_validators_same_value_and_restore(self):
        # Valid CN ID: 11010519491231002X (check digit X)
        valid_id = '11010519491231002X'
        invalid_id = '110105194912310021'
        self.assertTrue(valid_cn_id(valid_id))
        self.assertFalse(valid_cn_id(invalid_id))

        # Valid Luhn card vs invalid Luhn
        valid_card = '4111111111111111'
        invalid_card = '4111111111111112'
        self.assertTrue(valid_luhn(valid_card))
        self.assertFalse(valid_luhn(invalid_card))

        secret = 'sk-testsecretvalue1234567890'
        msgs = [{
            'role': 'user',
            'content': (
                f'联系 alice@example.com 和 alice@example.com，手机 13800138000，'
                f'有效身份证 {valid_id}，无效身份证 {invalid_id}，'
                f'有效卡 {valid_card}，无效卡 {invalid_card}，密钥 {secret}，'
                f'本机 127.0.0.1 与 0.0.0.0，外网 203.0.113.42，项目 绝密代号Alpha。'
            ),
        }]
        rules = {
            'enabled': True, 'email': True, 'cn_phone': True, 'cn_id': True,
            'bank_card': True, 'secret': True, 'ip': True, 'custom': ['绝密代号Alpha'],
        }
        redacted, mapping, counts = redact(msgs, rules)
        body = redacted[0]['content']

        # Same value -> same placeholder
        self.assertEqual(body.count('⟦邮箱1⟧'), 2)
        self.assertNotIn('alice@example.com', body)
        self.assertNotIn('13800138000', body)
        self.assertNotIn(valid_id, body)
        self.assertIn(invalid_id, body)          # invalid checksum NOT replaced
        self.assertNotIn(valid_card, body)
        self.assertIn(invalid_card, body)        # invalid Luhn NOT replaced
        self.assertNotIn(secret, body)
        self.assertIn('127.0.0.1', body)         # loopback excluded
        self.assertIn('0.0.0.0', body)           # unspecified excluded
        self.assertNotIn('203.0.113.42', body)   # external IP replaced
        self.assertNotIn('绝密代号Alpha', body)

        # Restore recovers exact original text
        restored = restore(body, mapping)
        self.assertEqual(restored, msgs[0]['content'])
        self.assertFalse(has_residual_placeholder(restored))
        self.assertTrue(has_residual_placeholder('模型改坏了 ⟦邮箱9⟧'))

    def test_all_four_paths_redacted_no_leak_to_disk_and_error_blocks_send(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root)
            try:
                stats = RedactionStats(store)
                rules = {'enabled': True, 'email': True}
                calls = RecentCalls(redaction_rules=lambda: rules, redaction_stats=stats)
                secret_email = 'private-owner-xyz@example.org'

                # Test all 4 provider paths (magpie, direct API, subscription, chatgpt)
                for kind, pid in [('magpie', None), ('direct', 'api-prov'), ('direct', 'sub-plan'), ('chatgpt', 'chatgpt')]:
                    seen_outbound = []

                    def fake_send(outbound):
                        seen_outbound.append(outbound)
                        return Reply(text=f'收到 {outbound[0]["content"]}', tokens_in=5, tokens_out=5, estimated=False)

                    reply = calls.call_messages(
                        kind, 'test-model',
                        [{'role': 'user', 'content': f'邮箱是 {secret_email}'}],
                        fake_send,
                        provider_id=pid,
                    )
                    self.assertNotIn(secret_email, seen_outbound[0][0]['content'])
                    self.assertIn('⟦邮箱1⟧', seen_outbound[0][0]['content'])
                    self.assertIn(secret_email, reply.text)

                # Diagnostics snapshot & SQLite & all files in data_dir must NOT contain original value
                self.assertNotIn(secret_email, str(calls.snapshot()))
                self.assertNotIn(secret_email, str(calls.activity()))
                sdata = stats.read(7)
                self.assertEqual(sdata['total'], 4)
                self.assertEqual(sdata['by_kind'].get('email'), 4)
                for fpath in root.rglob('*'):
                    if fpath.is_file():
                        raw = fpath.read_bytes()
                        self.assertNotIn(secret_email.encode('utf-8'), raw, str(fpath))

                # Redaction error must NOT send original text
                sent = []
                with patch('server.diagnostics.redact', side_effect=RuntimeError('boom')):
                    with self.assertRaises(SeatError) as ctx:
                        calls.call_messages(
                            'magpie', 'test-model',
                            [{'role': 'user', 'content': secret_email}],
                            lambda out: (sent.append(out), Reply(text='ok', tokens_in=1, tokens_out=1, estimated=False))[1],
                        )
                self.assertIn('脱敏出错', str(ctx.exception))
                self.assertEqual(sent, [])
            finally:
                store.close()


if __name__ == '__main__':
    unittest.main()
