import time
from collections import defaultdict, deque

from fastapi import HTTPException


class RateLimiter:
    """Allows at most `limit` events per key in any `seconds`-long window.

    Kept in memory, which suits this app's single backend process. A restart
    forgets the counts, which is acceptable for a demo.
    """

    def __init__(self, limit: int, seconds: float, message: str):
        self.limit = limit
        self.seconds = seconds
        self.message = message
        self.events: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str = "all") -> None:
        """Count one event, or raise 429 if the limit has been reached."""
        now = time.monotonic()
        events = self.events[key]
        while events and now - events[0] >= self.seconds:
            events.popleft()
        if len(events) >= self.limit:
            raise HTTPException(429, self.message)
        events.append(now)
        if len(self.events) > 10_000:  # Don't let old keys pile up forever.
            self.events = defaultdict(deque, {k: v for k, v in self.events.items() if v})

    def reset(self) -> None:
        self.events.clear()
