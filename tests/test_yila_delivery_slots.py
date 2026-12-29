"""只使用假事件和本地线程，不访问平台或模型。"""
from collections import Counter, deque
from types import SimpleNamespace
import threading
import time
import unittest

from newGeYi.models import IncomingMessage, SessionKey
from newGeYi.presentation.renderer import Renderer, escape_message_text, image_message
from newGeYi.providers.model_slots import ModelSlots
from newGeYi.runtime.app import Runtime


class OutboundTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.rt = Runtime.__new__(Runtime)
        self.rt._self_sent_lock = threading.Lock()
        self.rt._inflight_self_sent = Counter()
        self.rt._recent_self_sent = deque(maxlen=8)
        event = SimpleNamespace(send=lambda channel, target, text: self.sent.append(text))
        self.msg = IncomingMessage(SessionKey('test', 'qq', 'onebot', 'group', '-', '8'),
                                   'm', '100001', '甲', '你好', '', True, True, event, None)

    def send(self, value):
        self.assertTrue(self.rt.reply(self.msg, value).accepted)
        return self.sent[-1]

    def test_receipt_is_text_unless_action_was_built_by_renderer(self):
        original = '回执 [CQ:at,qq=all] [OP:face,id=1] [普通标签] & &#91;'
        output = self.send(original)
        self.assertNotIn('[CQ:', output)
        self.assertNotIn('[OP:', output)
        self.assertIn('[普通标签]', output)
        self.assertIn('&amp;#91;', output)
        self.assertEqual(self.send(escape_message_text(original)), escape_message_text(original))
        self.assertNotIn('[CQ:', self.send('[CQ:image,file=demo.png]'))
        image = image_message('file:///demo,[样例].png')
        self.assertEqual(self.send(image), '[CQ:image,file=file:///demo&#44;&#91;样例&#93;.png]')
        self.assertNotIn('[CQ:', self.send(image + original))
        captioned = self.send(image_message('file:///demo.png', '说明 [CQ:at,qq=all]'))
        self.assertTrue(captioned.startswith('[CQ:image,file=file:///demo.png]'))
        self.assertEqual(captioned.count('[CQ:'), 1)

    def test_renderer_retains_only_current_speaker_mention(self):
        reply = Renderer({}).render('嗨[OP:at,id=100001] [CQ:at,qq=all] [CQ:face,id=1]', self.msg)
        output = self.send(reply.text)
        self.assertIn('[CQ:at,qq=100001]', output)
        self.assertEqual(output.count('[CQ:'), 1)


class SlotsTest(unittest.TestCase):
    def order(self, advance):
        clock = [0.0]
        slots = ModelSlots(1, clock=lambda: clock[0])
        self.assertTrue(slots.acquire())
        self.assertFalse(slots.acquire(blocking=False))
        order, workers = [], []

        def run(kind):
            if slots.acquire(kind=kind):
                order.append(kind)
                slots.release()

        try:
            for i, kind in enumerate(('memory_curate', 'scene', 'passive')):
                if i == 1:
                    clock[0] += advance
                worker = threading.Thread(target=run, args=(kind,), daemon=True)
                workers.append(worker)
                worker.start()
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    with slots._condition:
                        if sum(map(len, slots._queues)) == i + 1:
                            break
                    time.sleep(0.002)
                else:
                    self.fail('model waiter was not registered')
        finally:
            slots.release()
            for worker in workers:
                worker.join(2)
        return order

    def test_chat_goes_first_but_old_jobs_are_not_starved(self):
        self.assertEqual(self.order(0), ['passive', 'scene', 'memory_curate'])
        self.assertEqual(self.order(121), ['memory_curate', 'passive', 'scene'])

    def test_timeout_and_cancellation_leave_slot_owned_by_real_work(self):
        slots = ModelSlots(1)
        slots.acquire()
        self.assertFalse(slots.acquire(timeout=0.005))
        cancel = threading.Event()
        result = []
        worker = threading.Thread(target=lambda: result.append(slots.acquire(kind='active', cancel_event=cancel)))
        worker.start()
        cancel.set()
        worker.join(1)
        self.assertEqual(result, [False])
        self.assertFalse(slots.acquire(blocking=False))
        slots.release()
        self.assertTrue(slots.acquire(timeout=0))
        slots.release()
