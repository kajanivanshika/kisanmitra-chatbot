"""
KisanMitra Chatbot Backend — In-Memory Rate Limiter.

Implements a **fixed-window** rate limiter that enforces a maximum number of
requests per API key per 60-second window.  No external services (Redis,
Memcached, databases) are used — all state lives in a Python dict in process
memory.

Algorithm — Fixed Window
------------------------
Each API key has an associated ``(count, window_start)`` tuple:

- If ``now − window_start >= WINDOW_SECONDS``, the window has expired.
  A new window is started with ``count = 1``.
- If ``count < MAX_REQUESTS``, the request is allowed and ``count`` is
  incremented.
- If ``count >= MAX_REQUESTS``, the request is rejected with 429.

Trade-offs
----------
+-------------------------+---------------------------------------------+
| Advantage               | Details                                     |
+=========================+=============================================+
| Zero dependencies       | No Redis, no external I/O                   |
+-------------------------+---------------------------------------------+
| O(1) per request        | Dict lookup + arithmetic                    |
+-------------------------+---------------------------------------------+
| Easy to replace         | The limiter is isolated in one class; swap  |
|                         | ``InMemoryRateLimiter`` for a Redis-backed  |
|                         | one without changing middleware             |
+-------------------------+---------------------------------------------+

+-------------------------+---------------------------------------------+
| Limitation              | Details                                     |
+=========================+=============================================+
| Single-process only     | State is not shared across workers          |
+-------------------------+---------------------------------------------+
| Lost on restart         | Acceptable for Phase 3                      |
+-------------------------+---------------------------------------------+

Thread safety
-------------
:class:`InMemoryRateLimiter` uses :class:`threading.Lock` because
:class:`~app.services.chat_service.ChatService` calls Gemini via
:func:`asyncio.to_thread`, meaning concurrent requests may execute on
different OS threads.

Classes
-------
:class:`RateLimitResult`
    Return value from :meth:`InMemoryRateLimiter.check`.
:class:`InMemoryRateLimiter`
    Thread-safe, in-process fixed-window rate limiter.
:class:`RateLimiterMiddleware`
    Starlette middleware that calls :class:`InMemoryRateLimiter` and returns
    a ``429`` response when the limit is exceeded.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

MAX_REQUESTS: int = 60
"""Maximum number of requests allowed per API key per window."""

WINDOW_SECONDS: int = 60
"""Duration of each rate-limit window in seconds."""


# ─────────────────────────────────────────────────────────────────────────────
# Data types
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RateLimitResult:
    """Immutable result of a rate-limit check.

    Attributes:
        allowed: ``True`` if the request is within the rate limit;
            ``False`` if it has been exceeded.
        remaining: Number of requests remaining in the current window
            (``0`` when ``allowed`` is ``False``).
        retry_after: Seconds until the current window resets.  Useful for
            the ``Retry-After`` HTTP response header.
    """

    allowed: bool
    remaining: int
    retry_after: int


# ─────────────────────────────────────────────────────────────────────────────
# Rate limiter
# ─────────────────────────────────────────────────────────────────────────────


class InMemoryRateLimiter:
    """Thread-safe, in-process, fixed-window rate limiter.

    Each API key gets its own independent counter and window.  Counters are
    garbage-collected lazily — the :meth:`check` method overwrites stale
    entries as it encounters them.

    Attributes:
        _max_requests: Maximum allowed requests per window.
        _window_seconds: Window duration in seconds.
        _store: Maps API key strings to ``(count, window_start_epoch)`` tuples.
        _lock: Guards all read-modify-write operations on :attr:`_store`.

    Example::

        limiter = InMemoryRateLimiter()

        result = limiter.check("KM_myapikey")
        if not result.allowed:
            return 429_response(retry_after=result.retry_after)
    """

    def __init__(
        self,
        max_requests: int = MAX_REQUESTS,
        window_seconds: int = WINDOW_SECONDS,
    ) -> None:
        """Initialise the rate limiter.

        Args:
            max_requests: Maximum requests per key per window.
                Defaults to :data:`MAX_REQUESTS` (60).
            window_seconds: Window duration in seconds.
                Defaults to :data:`WINDOW_SECONDS` (60).
        """
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._store: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def check(self, api_key: str) -> RateLimitResult:
        """Check whether ``api_key`` is within its rate limit.

        This method is the only mutating operation on the store.  It:

        1. Reads the current ``(count, window_start)`` for the key.
        2. If the window has expired, starts a new one.
        3. If within the window, increments the counter.
        4. Returns a :class:`RateLimitResult`.

        Args:
            api_key: The validated API key string obtained from the
                ``x-api-key`` request header.  This is used as the
                bucket key.

        Returns:
            A :class:`RateLimitResult` indicating whether the request is
            allowed and how many requests remain.
        """
        now = time.monotonic()

        with self._lock:
            count, window_start = self._store.get(api_key, (0, now))

            # ── Window expired — start a new window ──────────────────────────
            if now - window_start >= self._window_seconds:
                self._store[api_key] = (1, now)
                return RateLimitResult(
                    allowed=True,
                    remaining=self._max_requests - 1,
                    retry_after=self._window_seconds,
                )

            # ── Within window — check limit ───────────────────────────────────
            if count >= self._max_requests:
                seconds_elapsed = now - window_start
                retry_after = max(
                    1, int(self._window_seconds - seconds_elapsed)
                )
                return RateLimitResult(
                    allowed=False,
                    remaining=0,
                    retry_after=retry_after,
                )

            self._store[api_key] = (count + 1, window_start)
            return RateLimitResult(
                allowed=True,
                remaining=self._max_requests - count - 1,
                retry_after=int(self._window_seconds - (now - window_start)),
            )

    def reset(self, api_key: str) -> None:
        """Clear the rate-limit state for a specific API key.

        Intended for testing and administrative use only.  Not called
        during normal request processing.

        Args:
            api_key: The key whose counter should be reset.
        """
        with self._lock:
            self._store.pop(api_key, None)


# ─────────────────────────────────────────────────────────────────────────────
# Module-level singleton — shared across all requests in the process
# ─────────────────────────────────────────────────────────────────────────────

#: Application-wide rate limiter singleton.
rate_limiter: InMemoryRateLimiter = InMemoryRateLimiter()


# ─────────────────────────────────────────────────────────────────────────────
# Middleware
# ─────────────────────────────────────────────────────────────────────────────


class RateLimiterMiddleware(BaseHTTPMiddleware):
    """Starlette middleware that enforces per-key rate limits.

    Reads the validated API key from ``request.state.api_key`` (set by
    :class:`~app.middleware.auth.AuthMiddleware`).  If the key is not
    present on ``request.state`` (e.g. for public paths that bypass auth),
    the middleware is a no-op and forwards the request.

    On success, ``X-RateLimit-Limit`` and ``X-RateLimit-Remaining`` headers
    are appended to the response so clients can track their usage.

    On limit exceeded, returns ``429 Too Many Requests`` with a
    ``Retry-After`` header indicating when the client may retry.
    """

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        """Enforce the rate limit for the request's API key.

        Args:
            request: The incoming HTTP request.
            call_next: Callable that forwards the request downstream.

        Returns:
            A ``429`` response if the limit is exceeded, otherwise the
            downstream response enriched with ``X-RateLimit-*`` headers.
        """
        api_key: str | None = getattr(request.state, "api_key", None)

        # Public paths (no api_key on state) are not rate-limited.
        if not api_key:
            return await call_next(request)

        result = rate_limiter.check(api_key)

        if not result.allowed:
            logger.warning(
                "Rate limit exceeded | method=%s path=%s retry_after=%ds",
                request.method,
                request.url.path,
                result.retry_after,
            )
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": "Too Many Requests",
                    "message": (
                        f"Rate limit exceeded. Maximum {MAX_REQUESTS} requests "
                        f"per {WINDOW_SECONDS} seconds per API key."
                    ),
                },
                headers={
                    "Retry-After": str(result.retry_after),
                    "X-RateLimit-Limit": str(MAX_REQUESTS),
                    "X-RateLimit-Remaining": "0",
                },
            )

        # ── Forward request and add rate-limit headers to the response ────────
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(MAX_REQUESTS)
        response.headers["X-RateLimit-Remaining"] = str(result.remaining)
        return response
