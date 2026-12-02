import threading
from collections import defaultdict, deque


class WindowLimiter:
    def __init__(self, clock, limit: int, window_seconds: float):
        self.clock = clock
        self.limit = limit
        self.window_seconds = window_seconds
        self.events: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def retry_after(self, key: str) -> int:
        now = self.clock()
        with self.lock:
            events = self.events[key]
            cutoff = now - self.window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                return max(1, int(events[0] + self.window_seconds - now + 0.999))
            events.append(now)
            return 0


class LoginLimiter:
    def __init__(self, clock):
        self.clock = clock
        self.failures: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def blocked_for(self, email: str) -> int:
        now = self.clock()
        cutoff = now - 15 * 60
        with self.lock:
            events = self.failures[email]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= 5:
                return max(1, int(events[0] + 15 * 60 - now + 0.999))
            return 0

    def failure(self, email: str) -> None:
        with self.lock:
            self.failures[email].append(self.clock())

    def success(self, email: str) -> None:
        with self.lock:
            self.failures[email].clear()
