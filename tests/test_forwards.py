import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from newGeYi.context.forwards import FAILED, Records
from newGeYi.models import IncomingMessage, SessionKey


def message(raw, mid='1', uid='10001', group='88888'):
    return IncomingMessage(
        SessionKey('bot', 'qq', 'onebot', 'group', '', group),
        mid,
        uid,
        '群友',
        raw,
        raw,
        True,
        False,
        SimpleNamespace(base_info={'self_id': '10003'}),
        None,
        received_at=1700000000,
    )


class ForwardTest(unittest.TestCase):
    @patch('newGeYi.context.forwards.api')
    def test_quote_after_restart_and_private_batch(self, api):
        api.side_effect = [
            {'group_id': 88888, 'message_id': 1, 'message': '[CQ:forward,id=a]'},
            {'messages': [self.node]},
            {'messages': [self.node]},
        ]
        request = message('[OP:reply,id=1]伊菈怎么看', '2')
        self.assertIn('原话', self.records.chat(request).quote_context)
        batch = replace(request, is_group=False, raw_text='伊菈你看', coalesced_messages=(self.root,))
        self.assertIn('原话', self.records.chat(batch).quote_context)

    def setUp(self):
        self.records = Records(SimpleNamespace(config={}))
        self.root = message('[OP:forward,id=a]')
        self.node = {
            'sender': {'user_id': 10002, 'nickname': '原作者'},
            'time': 1699999999,
            'message_type': 'private',
            'content': [
                {'type': 'text', 'data': {'text': '原话'}},
                {'type': 'face', 'data': {'id': 14}},
                {'type': 'image', 'data': {'url': 'https://example.com/a'}},
            ],
        }

    @patch('newGeYi.context.forwards.api')
    def test_chat_and_quote(self, api):
        api.return_value = {'messages': [self.node]}
        self.records.recent(self.root, True)
        for msg in [self.root, message('[CQ:reply,id=1]伊菈看看', '2')]:
            result = self.records.chat(msg)
            self.assertIn('原作者(10002)：原话【QQ表情14】', result.quote_context)
            self.assertEqual(result.evidence_images[0]['sender_id'], '10002')
        original = self.records.expand(self.root, self.records.recent(self.root)[0])[0]
        self.assertTrue(original['trusted'])
        self.assertEqual(original['origin_group'], '')

    @patch('newGeYi.context.forwards.api')
    def test_nested_and_failure(self, api):
        api.side_effect = [{'messages': [{'content': '[CQ:forward,id=b]'}]}, [self.node]]
        self.assertIn('原话', self.records.chat(self.root).quote_context)
        for value in (None, {}, {'messages': [{'content': '[CQ:forward,id=a]'}]}):
            api.side_effect = None
            api.return_value = value
            self.assertIn(FAILED, self.records.chat(self.root).quote_context)
