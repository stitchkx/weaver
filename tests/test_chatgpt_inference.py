import io
import json
import unittest
from unittest.mock import patch

from agent_roundtable.seats import SeatError
from server.chatgpt_inference import models, reply


class Response(io.BytesIO):
    status = 200


class PlanHTTPTests(unittest.TestCase):
    def connection(self, body):
        factory = patch('server.chatgpt_inference.connection')
        mock = factory.start()
        self.addCleanup(factory.stop)
        mock.return_value.getresponse.return_value = Response(body)
        return mock

    def test_catalog_uses_account_visibility(self):
        mock = self.connection(b'{"models":[{"slug":"a","visibility":"list"},{"slug":"b","visibility":"hidden"}]}')
        self.assertEqual(models('my-token'), ['a'])
        self.assertEqual(mock.call_args.args, ('api.openai.com',))
        self.assertEqual(mock.return_value.request.call_args.args[:2], ('GET', '/v1/models'))

    def test_stream_consumed_through_terminal_usage(self):
        mock = self.connection(b'data: {"type":"response.output_text.delta","delta":"Hi"}\r\n\r\ndata: {"type":"response.completed","response":{"usage":{"input_tokens":12,"output_tokens":18}}}\n\n')
        result = reply('my-token', 'approved', [{'role':'system','content':'hello'},{'role':'user','content':'q'}], 80)
        self.assertEqual((result.text, result.tokens_in, result.tokens_out, result.estimated), ('Hi', 12, 18, False))
        method, path, body, headers = mock.return_value.request.call_args.args
        self.assertEqual((method, path, headers['Accept']), ('POST','/v1/responses','text/event-stream'))
        payload = json.loads(body)
        self.assertEqual(set(payload), {'model','instructions','input','store','stream'})
        self.assertEqual(payload['input'], [{'role':'user','content':'q'}]); self.assertFalse(payload['store'])
        self.assertTrue(payload['stream']); self.assertIn('hello',payload['instructions'])

    def test_incomplete_fails_without_replaying(self):
        mock = self.connection(b'data: {"type":"response.output_text.delta","delta":"partial"}\n\ndata: [DONE]\n\n')
        with self.assertRaises(SeatError):
            reply('my-token', 'approved', [], 80)
        self.assertEqual(mock.return_value.request.call_count, 1)
