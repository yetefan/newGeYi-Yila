"""语音的消息代际及关停回调契约；假TTS/假发送，不访问网络。"""
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from newGeYi.voice.manager import VoiceManager
from newGeYi.voice.presets import normalize_emotion
from .test_batch2_voice import HeldExecutor


class VoiceGenerationGuardTest(unittest.TestCase):
    def setUp(self):
        self.manager = VoiceManager({'voice_enabled': True, 'voice_max_pending': 2})
        self.manager._executor.shutdown(wait=True)
        self.pool = HeldExecutor()
        self.manager._executor = self.pool
        self.client = Mock()
        self.client.health_cached.return_value = (True, 'ok', 0)
        self.client.synthesize.return_value = ('', {'base64': 'YQ=='})
        self.manager.client = self.client
        self.manager.send_voice_message = Mock(return_value=True)
        self.facts = Mock()

    def tearDown(self):
        self.manager.shutdown()

    def dispatch(self, predicate=None, callback=None):
        return self.manager.dispatch_voice(
            None, 'private', '100', 'bot:qq:onebot:private:-:100',
            'happy', 'よし', is_active_request=True,
            on_success=self.facts if callback is None else callback,
            is_current=predicate)

    def test_blocked_tts_after_forget_or_space_change_never_sends_or_records(self):
        for change in ('forget', 'space'):
            with self.subTest(change=change):
                entered, release = threading.Event(), threading.Event()
                current = {'generation': 3, 'space': 'chat'}
                snapshot = dict(current)
                def synthesize(*args, **kwargs):
                    entered.set()
                    if not release.wait(2):
                        raise AssertionError('fixture TTS release missing')
                    return '', {'base64': 'YQ=='}
                self.client.synthesize.side_effect = synthesize
                self.assertTrue(self.dispatch(lambda: current == snapshot))
                with ThreadPoolExecutor(max_workers=1) as workers:
                    future = workers.submit(self.pool.run)
                    try:
                        self.assertTrue(entered.wait(1))
                        if change == 'forget':
                            current['generation'] += 1
                        else:
                            current['space'] = 'story:new'
                    finally:
                        release.set()
                    future.result(2)
                self.manager.send_voice_message.assert_not_called()
                self.facts.assert_not_called()
                self.assertFalse(self.manager._pending)

    def test_shutdown_during_tts_returns_without_late_send_or_callback(self):
        entered, release = threading.Event(), threading.Event()
        def synthesize(*args, **kwargs):
            entered.set()
            if not release.wait(2):
                raise AssertionError('fixture TTS release missing')
            return '', {'base64': 'YQ=='}
        self.client.synthesize.side_effect = synthesize
        self.assertTrue(self.dispatch(lambda: True))
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(self.pool.run)
            try:
                self.assertTrue(entered.wait(1))
                self.manager.shutdown()
            finally:
                release.set()
            future.result(2)
        self.manager.send_voice_message.assert_not_called()
        self.facts.assert_not_called()

    def test_shutdown_waits_for_started_callback_and_no_callback_starts_after_return(self):
        callback_entered, release_callback = threading.Event(), threading.Event()
        shutdown_entered, shutdown_done = threading.Event(), threading.Event()
        completions = []
        def callback(*args):
            callback_entered.set()
            if not release_callback.wait(2):
                raise AssertionError('fixture callback release missing')
            completions.append(('fact', shutdown_done.is_set()))
        def shutdown():
            shutdown_entered.set()
            self.manager.shutdown()
            completions.append(('shutdown', True))
            shutdown_done.set()
        self.assertTrue(self.dispatch(lambda: True, callback))
        with ThreadPoolExecutor(max_workers=2) as workers:
            voice = workers.submit(self.pool.run)
            try:
                self.assertTrue(callback_entered.wait(1))
                stopping = workers.submit(shutdown)
                self.assertTrue(shutdown_entered.wait(1))
                self.assertFalse(shutdown_done.wait(0.05))
            finally:
                release_callback.set()
            voice.result(2)
            stopping.result(2)
        self.assertEqual(completions, [('fact', False), ('shutdown', True)])
        self.assertTrue(shutdown_done.is_set())

    def test_normal_success_sends_and_records_exactly_one_fact(self):
        self.assertTrue(self.dispatch(lambda: True))
        self.pool.run()
        self.manager.send_voice_message.assert_called_once()
        self.facts.assert_called_once_with(
            'bot:qq:onebot:private:-:100', normalize_emotion('happy'), 'よし')
        self.assertFalse(self.manager._pending)

    def test_generation_changed_during_send_suppresses_callback_write(self):
        current = threading.Event()
        current.set()
        def send(*args, **kwargs):
            current.clear()
            return True
        self.manager.send_voice_message.side_effect = send
        self.assertTrue(self.dispatch(current.is_set))
        self.pool.run()
        self.manager.send_voice_message.assert_called_once()
        self.facts.assert_not_called()

    def test_predicate_failure_discards_without_tts(self):
        def invalid():
            raise ValueError('fixture snapshot unavailable')
        self.assertTrue(self.dispatch(invalid))
        self.pool.run()
        self.client.synthesize.assert_not_called()
        self.manager.send_voice_message.assert_not_called()
        self.facts.assert_not_called()
