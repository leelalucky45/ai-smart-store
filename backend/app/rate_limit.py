import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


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

    def full(self, key: str = "all") -> bool:
        """Whether the limit has been reached for this key."""
        now = time.monotonic()
        events = self.events[key]
        while events and now - events[0] >= self.seconds:
            events.popleft()
        return len(events) >= self.limit

    def hit(self, key: str = "all") -> None:
        """Count one event, or raise 429 if the limit has been reached."""
        if self.full(key):
            raise HTTPException(429, self.message)
        self.events[key].append(time.monotonic())
        if len(self.events) > 10_000:  # Don't let old keys pile up forever.
            self.events = defaultdict(deque, {k: v for k, v in self.events.items() if v})

    def reset(self) -> None:
        self.events.clear()


def hit_all(checks: list[tuple[RateLimiter, str]]) -> None:
    """Count one event in several limits at once: either all of them, or none if
    any is full (so a refused request doesn't use up the others)."""
    for limiter, key in checks:
        if limiter.full(key):
            raise HTTPException(429, limiter.message)
    for limiter, key in checks:
        limiter.hit(key)


def client_address(request: Request) -> str:
    """The visitor's network address, for limits on visitors who aren't signed in.

    The browser reaches the API through the frontend's /api rewrite on Vercel, which
    puts the visitor's address first in X-Forwarded-For. Someone calling the API
    directly can write anything there; that only splits their own requests into
    separate counts, so the limits shared by all visitors still hold."""
    first = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return first or (request.client.host if request.client else "unknown")
