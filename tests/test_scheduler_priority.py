"""本地被动优先与上游 Future/generation 所有权的组合回归。"""
import threading
import unittest

from newGeYi.runtime.scheduler import SessionScheduler
from .test_scheduler import FakeRuntime, SESSION, make_msg, wait_for


class SchedulerPassivePriorityTest(unittest.TestCase):
    def test_passive_drops_queued_active_without_starting_second_worker(self):
        runtime = FakeRuntime({'incomplete_hold_seconds': 0})
        scheduler = SessionScheduler(runtime, max_workers=1)
        release = threading.Event()
        blocked = threading.Event()
        def block_pool():
            blocked.set()
            release.wait(2)
        scheduler._executor.submit(block_pool)
        try:
            self.assertTrue(blocked.wait(1))
            self.assertTrue(scheduler.submit(make_msg('stale active'), 'active'))
            state = scheduler._states[SESSION.as_text()]
            original = state.future
            self.assertTrue(scheduler.submit(make_msg('user message'), 'passive'))
            self.assertIs(state.future, original)
            self.assertEqual(state.generation, 1)
            self.assertTrue(scheduler.passive_waiting(SESSION.as_text()))
            self.assertFalse(scheduler.submit(make_msg('another active'), 'active'))
            release.set()
            self.assertTrue(wait_for(lambda: len(runtime.processed) == 1))
            self.assertEqual(runtime.processed, [('user message', 'passive')])
        finally:
            release.set()
            scheduler.shutdown()

    def test_priority_disabled_keeps_original_fifo(self):
        release = threading.Event()
        runtime = FakeRuntime({'incomplete_hold_seconds': 0, 'passive_priority_enabled': False}, block=release)
        scheduler = SessionScheduler(runtime)
        try:
            scheduler.submit(make_msg('first'), 'active')
            self.assertTrue(runtime.entered.wait(1))
            self.assertTrue(scheduler.submit(make_msg('second'), 'active'))
            self.assertTrue(scheduler.submit(make_msg('third'), 'passive'))
            self.assertFalse(scheduler.passive_waiting(SESSION.as_text()))
            release.set()
            self.assertTrue(wait_for(lambda: len(runtime.processed) == 3))
            self.assertEqual(runtime.processed, [('first', 'active'), ('second', 'active'), ('third', 'passive')])
        finally:
            release.set()
            scheduler.shutdown()
