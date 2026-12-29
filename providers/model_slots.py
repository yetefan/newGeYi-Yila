"""模型并发名额。在原有并发上限内为实时回复优先排队。"""
from __future__ import annotations

import threading
import time
from collections import deque


def _priority(kind):
    if kind in ('chat', 'passive', 'gate', 'narrator', 'affection'):
        return 0
    if kind in ('active', 'memory_curate'):
        return 2
    return 1


class ModelSlots:
    """每级先进先出。等满两分钟按到达顺序补偿，取消不重排其他任务。"""

    def __init__(self, capacity, *, clock=time.monotonic):
        if capacity < 0:
            raise ValueError('negative model capacity')
        self._clock = clock
        self._available = capacity
        self._capacity = capacity
        self._queues = [deque() for _ in range(3)]
        self._condition = threading.Condition()
        self._serial = 0

    def _next(self, now):
        heads = [queue[0] for queue in self._queues if queue]
        oldest = min(heads)
        return oldest if now - oldest[0] >= 120 else heads[0]

    def acquire(self, blocking=True, timeout=None, *, kind='chat', cancel_event=None):
        start = self._clock()
        queue = self._queues[_priority(kind)]
        with self._condition:
            self._serial += 1
            ticket = (start, self._serial)
            queue.append(ticket)
            try:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        return False
                    now = self._clock()
                    remaining = None if timeout is None else timeout - (now - start)
                    if timeout and remaining <= 0:
                        return False
                    if self._available and self._next(now) == ticket:
                        self._available -= 1
                        return True
                    if not blocking or remaining == 0:
                        return False
                    if cancel_event is not None:
                        remaining = 0.05 if remaining is None else min(0.05, remaining)
                    self._condition.wait(remaining)
            finally:
                queue.remove(ticket)
                self._condition.notify_all()

    def release(self):
        with self._condition:
            if self._available >= self._capacity:
                raise ValueError('model slot released twice')
            self._available += 1
            self._condition.notify_all()
