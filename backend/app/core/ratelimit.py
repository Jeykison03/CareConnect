"""Small in-memory rate limiter for the public auth endpoints.

It is per process. Account lockout (in the database) is the protection that holds
across several processes; this one only slows down broad guessing from one address.
"""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import AppError

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def rate_limit(limit: int, seconds: int):
    def dependency(request: Request) -> None:
        if get_settings().app_env == "test":
            return
        key = f"{request.url.path}:{request.client.host if request.client else '-'}"
        moment = time.monotonic()
        with _lock:
            hits = _hits[key]
            while hits and hits[0] < moment - seconds:
                hits.popleft()
            if len(hits) >= limit:
                raise AppError(429, "rate_limited", "Too many attempts. Please wait a minute and try again.")
            hits.append(moment)

    return dependency
