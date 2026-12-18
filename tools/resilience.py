"""Harness helpers shared by all tools: retry w/ backoff + small TTL cache."""
from __future__ import annotations

import functools
import logging
import time

log = logging.getLogger("travel.tools")


def retry(times: int = 2, backoff: float = 0.6, exceptions=(Exception,)):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            for attempt in range(times + 1):
                try:
                    return fn(*a, **kw)
                except exceptions as e:  # noqa: PERF203
                    if attempt == times:
                        raise
                    log.warning("%s failed (%s); retry %d/%d", fn.__name__, e, attempt + 1, times)
                    time.sleep(backoff * (2 ** attempt))
        return wrapper
    return deco


class TTLCache:
    def __init__(self, ttl: float = 600, max_items: int = 256):
        self.ttl, self.max, self.data = ttl, max_items, {}

    def get(self, key):
        v = self.data.get(key)
        if v and time.monotonic() - v[0] < self.ttl:
            return v[1]
        self.data.pop(key, None)
        return None

    def set(self, key, value):
        if len(self.data) >= self.max:
            self.data.pop(next(iter(self.data)))
        self.data[key] = (time.monotonic(), value)
