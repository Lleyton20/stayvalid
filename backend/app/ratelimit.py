"""Small in-process sliding-window rate limiter for auth endpoints.

Deliberately dependency-free and right-sized for a single-node
deployment. Caveat, stated plainly: state lives in this process, so
with multiple API instances each instance counts separately. When
StayValid scales past one instance (see ARCHITECTURE.md scaling path),
move this to Redis — the interface (`check`) stays the same.
"""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, *, limit: int, window_seconds: int) -> None:
        """Record a hit for `key`; raise 429 once `limit` is exceeded."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + window_seconds - now))
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "Too many attempts. Please wait and try again.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """Client IP for rate-limit keys.

    Uses the socket peer only. X-Forwarded-For is spoofable unless a
    trusted proxy overwrites it, so it is ignored until deployment
    puts a known proxy in front (then configure trusted hosts in the
    server, e.g. uvicorn --forwarded-allow-ips).
    """
    return request.client.host if request.client else "unknown"
