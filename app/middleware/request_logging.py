"""
KisanMitra Chatbot Backend — Request Logging Middleware.

:class:`RequestLoggingMiddleware` logs a structured access-log record for
every HTTP request the server handles, including requests that are rejected
by upstream middleware (authentication failures, rate-limit violations).

Log format
----------
Each record follows this format::

    {method} {path} → {status_code} ({duration_ms:.1f}ms) [cid={cid}]

Example output::

    POST /api/v1/chat → 200 (312.4ms) [cid=3f7a1b2c]
    GET  /health      → 200 (1.1ms) [cid=none]
    POST /api/v1/chat → 401 (0.3ms) [cid=none]
    POST /api/v1/chat → 429 (0.2ms) [cid=none]

What is logged
--------------
- HTTP method (GET, POST, …)
- URL path (e.g. ``/api/v1/chat``)
- HTTP status code
- Request duration in milliseconds
- Conversation ID from ``request.state.conversation_id`` (if set by route)

What is NOT logged
------------------
- Request body / question text — may contain sensitive farming data
- ``x-api-key`` header value — security secret
- ``GEMINI_API_KEY`` — never visible at this layer anyway
- Any response body content

Conversation ID integration
----------------------------
The route handler (or the service layer) may attach the conversation ID to
``request.state`` so that the logging middleware can include it in the access
log.  This is a one-way contract: the middleware reads ``request.state``
**after** ``call_next()`` returns, at which point the full request cycle
has completed.

Placement in middleware stack
------------------------------
``RequestLoggingMiddleware`` is registered as the **outermost** middleware so
that it measures the total end-to-end request duration including time spent
in authentication, rate limiting, and route handling.
"""

from __future__ import annotations

import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Outermost access-log middleware.

    Measures wall-clock time using :func:`time.perf_counter` (monotonic,
    sub-millisecond precision) and emits one log record per request.

    The log level varies by status code:

    - ``< 400`` → ``INFO``
    - ``4xx`` → ``WARNING``
    - ``5xx`` → ``ERROR``

    This allows operators to quickly filter for problem requests in
    log aggregators without losing context for successful requests.
    """

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        """Measure request duration and emit an access-log record.

        Args:
            request: The incoming HTTP request.
            call_next: Callable that forwards the request to the next handler.

        Returns:
            The response from the downstream handler, unmodified.
        """
        start = time.perf_counter()

        # Forward the request.  All middleware and the route handler run here.
        response: Response = await call_next(request)

        duration_ms = (time.perf_counter() - start) * 1000

        # ── Collect optional conversation ID set by the route handler ─────────
        # The route handler sets request.state.conversation_id if it is known
        # at the time the response is built.  We default to "none" if absent.
        cid: str = getattr(request.state, "conversation_id", "none")

        # ── Build the log message ─────────────────────────────────────────────
        status_code: int = response.status_code
        message = (
            "%-4s %-30s → %d  (%6.1fms) [cid=%s]"
            % (request.method, request.url.path, status_code, duration_ms, cid)
        )

        # ── Choose log level by status code ───────────────────────────────────
        if status_code >= 500:
            logger.error(message)
        elif status_code >= 400:
            logger.warning(message)
        else:
            logger.info(message)

        return response
