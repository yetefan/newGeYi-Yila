"""Offline integration coverage for thought leakage and group context reset."""
import os
import tempfile
import types
import unittest
from unittest.mock import Mock

os.environ.setdefault('GEYI_DATA_DIR', tempfile.mkdtemp(prefix='geyi_thought_tests_'))

from newGeYi.models import ModelResult
from newGeYi.runtime.app import Runtime
from newGeYi.routing.commands import CommandRouter
from newGeYi.tests.test_active_burst import make_msg


class ThoughtFlowTest(unittest.TestCase):
    def setUp(self):
        self.rt = Runtime()
        self.rt.config = dict(self.rt.config)
        self.rt.config.update(memory_enabled=False, active_shadow=False, voice_enabled=False)
        self.rt.prompt_builder.set_role_prompt('你是伊菈，直接回复。')
        self.rt.voice_manager.dispatch_voice = Mock()
        self.rt.curator.buffer_assistant = Mock()
        self.msg, self.sent = make_msg(seq=900)
        self.key = self.msg.session.as_text()
        self.rt.store.clear_turns(self.key)

    def stub(self, outputs):
        self.calls = []
        def chat(req, kind='chat', session_key=''):
            self.calls.append(req)
            return ModelResult(ok=True, text=outputs[min(len(self.calls)-1, len(outputs)-1)], model='stub')
        self.rt.gateway.chat = chat

    def test_retry_sends_and_records_only_clean_answer(self):
        self.stub(['🫧thought\nPlan. [VOICE:撒娇|Hello]思考', '这次好啦～'])
        self.rt.process_job(self.msg, 'passive')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][2], '这次好啦～')
        rows = self.rt.store.recent_turns(self.key, limit=20)
        self.assertEqual([r['content'] for r in rows if r['role']=='assistant'], ['这次好啦～'])
        self.rt.voice_manager.dispatch_voice.assert_not_called()

    def test_repeated_thought_never_sends_or_records_or_dispatches_actions(self):
        self.stub(['🫧thought\n[REST:谩骂][VOICE:撒娇|Hello]Plan. 思考'])
        self.rt.process_job(self.msg, 'passive')
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.sent, [])
        self.assertFalse(any(r['role']=='assistant' for r in self.rt.store.recent_turns(self.key, limit=20)))
        self.assertEqual(self.rt.live_context.snapshot(self.key, 1000), [])
        self.rt.voice_manager.dispatch_voice.assert_not_called()
        self.rt.curator.buffer_assistant.assert_not_called()
        self.assertFalse(self.rt.is_resting(self.key))

    def test_old_leaks_are_not_reintroduced_as_assistant_history(self):
        self.rt.live_context.append_assistant(self.key, 1, '🫧thought\nOld leaked plan. 思考')
        self.rt.live_context.append_assistant(self.key, 2, '正常历史')
        messages = self.rt.prompt_builder.build(self.msg)
        history = [m['content'] for m in messages if m['role']=='assistant']
        self.assertEqual(history, ['正常历史'])

    def test_reset_command_clears_database_and_live_group_history(self):
        self.rt.live_context.append_assistant(self.key, 1, '旧群聊')
        self.rt.store.add_turn(self.key, 'assistant', '旧数据库历史')
        CommandRouter._cmd_reset_context(types.SimpleNamespace(r=self.rt), self.msg)
        self.assertEqual(self.rt.store.recent_turns(self.key, limit=20), [])
        self.assertEqual(self.rt.live_context.snapshot(self.key, 1000), [])
