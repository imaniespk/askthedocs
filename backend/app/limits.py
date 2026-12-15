"""Process-local rolling windows for the single Uvicorn worker."""

from collections import OrderedDict
from math import ceil
from threading import Lock
from time import monotonic

from fastapi import HTTPException


class RateLimit:
    def __init__(self, seconds: int, capacity: int = 10000):
        self.seconds = seconds
        self.capacity = capacity
        self._hits = OrderedDict()
        self._lock = Lock()

    def check(self, key: object, limit: int) -> None:
        with self._lock:
            now = monotonic()
            cutoff = now - self.seconds
            # Keys are ordered by last accepted request, so cleanup is incremental.
            while self._hits and next(iter(self._hits.values()))[-1] <= cutoff:
                self._hits.popitem(last=False)
            if key not in self._hits and len(self._hits) >= self.capacity:
                raise HTTPException(503, "Service busy. Try again later.", headers={"Retry-After": "60"})
            hits = [t for t in self._hits.get(key, ()) if t > cutoff]
            if len(hits) >= limit:
                wait = max(1, ceil(hits[0] - cutoff))
                raise HTTPException(
                    429, f"Usage limit reached. Try again in {wait} seconds.",
                    headers={"Retry-After": str(wait)},
                )
            self._hits[key] = [*hits, now]
            self._hits.move_to_end(key)


auth_attempts = RateLimit(60)
requests = RateLimit(60)
uploads = RateLimit(3600)
questions = RateLimit(60)
daily_questions = RateLimit(86400)
