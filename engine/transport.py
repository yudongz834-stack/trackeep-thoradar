"""Provider rate limits and retry handling."""

import http.client
import random
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError


class DeadlineExceeded(RuntimeError):
    pass


def time_left(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise DeadlineExceeded
    return remaining


class TokenBucket:
    def __init__(self, rate, capacity=1):
        if not 0 < rate < float("inf"):
            raise ValueError("Request rate must be finite and positive")
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.updated = time.monotonic()
        self.lock = threading.Lock()

    def acquire(self, deadline=None):
        while True:
            with self.lock:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                delay = (1 - self.tokens) / self.rate
            time.sleep(min(delay, time_left(deadline)) if deadline is not None else delay)


def retryable(exc):
    if isinstance(exc, HTTPError):
        return exc.code in (408, 429) or 500 <= exc.code < 600
    # http.client.HTTPException：应答读到半截（IncompleteRead）、对端半途断开（RemoteDisconnected）等，都是链路抖动。
    return isinstance(exc, (URLError, TimeoutError, ConnectionError, http.client.HTTPException))


def retry_delay(exc, attempt):
    value = exc.headers.get("Retry-After") if isinstance(exc, HTTPError) and exc.headers else None
    if value:
        try:
            delay = float(value)
            if 0 <= delay < float("inf"):
                return delay
        except ValueError:
            try:
                end = parsedate_to_datetime(value)
                return max(0, (end - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    return 2 ** attempt + random.uniform(0, 1)
