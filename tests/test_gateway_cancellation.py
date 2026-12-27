"""取消与总期限的交错回归：只用事件控制的本地假 I/O。"""
import threading
import unittest

from newGeYi.models import ModelRequest
from newGeYi.providers.llm_gateway import is_provider_fault
from newGeYi.runtime.active_requests import ActiveRequests
from .test_gateway_failover import build


class GatewayCancellationTest(unittest.TestCase):
    def request(self, cancel):
        return ModelRequest(messages=[{'role': 'user', 'content': 'offline'}], model='x', cancel_event=cancel)

    def assert_untouched(self, gw, store, notes):
        self.assertEqual(store.api_calls, [])
        self.assertEqual(notes, [])
        self.assertEqual(gw._current_name, 'p1')
        self.assertEqual(gw._hold_name, '')
        self.assertTrue(all(st.healthy and st.fail_count == 0 for _, st in gw._pairs))

    def test_precancelled_request_never_touches_http_or_state(self):
        gw, store, session, notes = build()
        cancel = threading.Event()
        cancel.set()
        self.assertEqual(gw.chat(self.request(cancel)).error_code, 'cancelled')
        self.assertEqual(session.posts, [])
        self.assertFalse(is_provider_fault('cancelled'))
        self.assert_untouched(gw, store, notes)

    def test_cancellation_while_waiting_for_http_slot_returns_promptly(self):
        gw, store, session, notes = build(total_timeout_seconds=10)
        gw._semaphore = threading.Semaphore(0)
        cancel = threading.Event()
        results = []
        caller = threading.Thread(target=lambda: results.append(gw.chat(self.request(cancel))))
        caller.start()
        cancel.set()
        caller.join(0.5)
        self.assertFalse(caller.is_alive())
        self.assertEqual(results[0].error_code, 'cancelled')
        self.assertEqual(session.posts, [])
        self.assert_untouched(gw, store, notes)

    def test_late_success_cannot_commit_and_slot_remains_owned_until_io_exits(self):
        for budget in (0, 10):
            with self.subTest(budget=budget):
                gw, store, _, notes = build(total_timeout_seconds=budget)
                gw._semaphore = threading.Semaphore(1)
                entered, release = threading.Event(), threading.Event()
                cancel = threading.Event()
                results = []

                class Response:
                    status_code = 200
                    def json(self):
                        return {'choices': [{'message': {'content': 'late answer'}}]}
                    def close(self):
                        pass

                class Session:
                    def post(self, *args, **kwargs):
                        entered.set()
                        if not release.wait(2):
                            raise AssertionError('test release missing')
                        return Response()

                gw._get_session = lambda: Session()
                caller = threading.Thread(target=lambda: results.append(gw.chat(self.request(cancel))))
                caller.start()
                try:
                    self.assertTrue(entered.wait(1))
                    cancel.set()
                    caller.join(0.5)
                    self.assertFalse(caller.is_alive())
                    self.assertEqual(results[0].error_code, 'cancelled')
                    self.assertFalse(gw._semaphore.acquire(blocking=False))
                    self.assert_untouched(gw, store, notes)
                finally:
                    release.set()
                    caller.join(2)
                self.assertTrue(gw._semaphore.acquire(timeout=1))
                gw._semaphore.release()
                self.assert_untouched(gw, store, notes)

    def test_cancel_during_retry_backoff_stops_retries_and_failover(self):
        gw, store, _, notes = build(total_timeout_seconds=10)
        gw.config['max_retries'] = 4
        response_closed = threading.Event()
        cancel = threading.Event()
        calls = []

        class Response:
            status_code = 500
            def close(self):
                response_closed.set()

        class Session:
            def post(self, *args, **kwargs):
                calls.append(1)
                return Response()

        gw._get_session = lambda: Session()
        results = []
        caller = threading.Thread(target=lambda: results.append(gw.chat(self.request(cancel))))
        caller.start()
        try:
            self.assertTrue(response_closed.wait(1))
            cancel.set()
            caller.join(0.5)
            self.assertFalse(caller.is_alive())
            self.assertEqual(results[0].error_code, 'cancelled')
            self.assertTrue(gw._semaphore.acquire(timeout=1))
            gw._semaphore.release()
            self.assertEqual(calls, [1])
            self.assert_untouched(gw, store, notes)
        finally:
            cancel.set()
            caller.join(2)

    def test_cancelled_active_evaluations_do_not_spawn_unbounded_http_workers(self):
        gw, store, _, notes = build(total_timeout_seconds=0)
        gw._semaphore = threading.Semaphore(1)
        entered, release = threading.Event(), threading.Event()
        calls = []

        class Session:
            def post(self, *args, **kwargs):
                calls.append(1)
                entered.set()
                if not release.wait(3):
                    raise AssertionError('test release missing')
                raise RuntimeError('late fake failure')

        gw._get_session = lambda: Session()
        active = ActiveRequests(limit=1)
        slot_released = threading.Event()
        original_release = active._release
        def release_active(session):
            original_release(session)
            slot_released.set()
        active._release = release_active
        try:
            for i in range(5):
                slot_released.clear()
                cancel, yield_now, started = threading.Event(), threading.Event(), threading.Event()
                result = []
                finished = threading.Event()
                def generate():
                    started.set()
                    try:
                        return gw.chat(self.request(cancel))
                    finally:
                        finished.set()
                def call():
                    result.append(active.call(str(i), generate, yield_now.is_set, cancel))
                thread = threading.Thread(target=call)
                thread.start()
                self.assertTrue(started.wait(1))
                if i == 0:
                    self.assertTrue(entered.wait(1))
                yield_now.set()
                thread.join(0.5)
                self.assertFalse(thread.is_alive())
                self.assertEqual(result, [None])
                # The next evaluation may wait for a slot, but cannot start a second HTTP.
                self.assertTrue(finished.wait(1))
                self.assertTrue(slot_released.wait(1))
            self.assertEqual(calls, [1])
            self.assertFalse(gw._semaphore.acquire(blocking=False))
            self.assert_untouched(gw, store, notes)
        finally:
            release.set()
            active.shutdown()
        self.assertTrue(gw._semaphore.acquire(timeout=1))
        gw._semaphore.release()
        self.assert_untouched(gw, store, notes)
