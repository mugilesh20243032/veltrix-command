"""In-process sliding-window rate limiter.

Good for one backend process (the free-tier deployment). With several workers or hosts, swap the store for Redis
behind the same interface.
"""
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple


class SlidingWindowLimiter:
    def __init__(self, max_events: int, window_seconds: float, clock=time.monotonic):
        self.max_events = max_events
        self.window = window_seconds
        self._clock = clock
        self._events: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> Tuple[bool, float]:
        """Record an attempt. Returns (allowed, retry_after_seconds)."""
        now = self._clock()
        with self._lock:
            q = self._events[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.max_events:
                return False, max(0.0, self.window - (now - q[0]))
            q.append(now)
            if not q:
                self._events.pop(key, None)
            return True, 0.0

    def peek(self, key: str) -> Tuple[bool, float]:
        """Would another attempt be allowed? Does not record one."""
        now = self._clock()
        with self._lock:
            q = self._events.get(key)
            if not q:
                return True, 0.0
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.max_events:
                return False, max(0.0, self.window - (now - q[0]))
            return True, 0.0

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()
