"""
KisanMitra Chatbot Backend — API Key Authentication Middleware.

:class:`AuthMiddleware` sits at the HTTP boundary and enforces that every
non-public endpoint receives a valid ``x-api-key`` header before the request
is forwarded to any route handler or service.

Responsibilities
----------------
- Inspect every incoming request for the ``x-api-key`` header.
- Skip authentication for public paths (``/health``, ``/docs``, etc.).
- Return ``401 Unauthorized`` when the header is absent.
- Return ``403 Forbidden`` when the header is present but the key is wrong.
- Store the validated key on ``request.state.api_key`` so that downstream
  middleware (e.g. the rate limiter) can use it without re-reading headers.

What this middleware does NOT do
---------------------------------
- It does not touch route handler logic or service classes.
- It does not log the API key value.
- It does not implement rate limiting (see :mod:`app.middleware.rate_limiter`).

Placement in middleware stack
------------------------------
``AuthMiddleware`` is registered **inside** :class:`SecurityHeadersMiddleware`
and **outside** :class:`RateLimiterMiddleware`.  This means:

- Security headers are applied to authentication error responses (401, 403).
- Rate limiting only runs for requests that have already been authenticated.

See :func:`app.main.create_app` for the exact registration order.
"""

from __future__ import annotations

import logging

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings
from app.core.security import is_public_path, verify_api_key

logger = logging.getLogger(__name__)

# Header name — lowercase because Starlette normalises all header names.
_API_KEY_HEADER: str = "x-api-key"


class AuthMiddleware(BaseHTTPMiddleware):
    """API key authentication middleware.

    Validates the ``x-api-key`` header on every protected request.
    Public paths defined in :func:`~app.core.security.is_public_path` are
    forwarded to the next handler without authentication.

    On success the validated key is attached to ``request.state.api_key``
    so that the :class:`~app.middleware.rate_limiter.RateLimiterMiddleware`
    can bucket rate-limit counts per key without re-extracting the header.

    Responses
    ---------
    - ``401 Unauthorized`` — ``x-api-key`` header is absent.
    - ``403 Forbidden`` — ``x-api-key`` header is present but incorrect.

    Example curl::

        # Missing key → 401
        curl http://localhost:8000/api/v1/chat

        # Wrong key → 403
        curl -H "x-api-key: wrong_key" http://localhost:8000/api/v1/chat

        # Correct key → passes through to route
        curl -H "x-api-key: KM_yourkey..." http://localhost:8000/api/v1/chat
    """

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        """Process the request and enforce API key authentication.

        Args:
            request: The incoming HTTP request.
            call_next: Callable that forwards the request to the next
                middleware or route handler.

        Returns:
            The HTTP response — either an error response (401/403) produced
            by this middleware or the response from the downstream handler.
        """
        # ── Public paths bypass authentication ───────────────────────────────
        if is_public_path(request.url.path):
            return await call_next(request)

        # ── Extract the API key from the request header ───────────────────────
        provided_key = request.headers.get(_API_KEY_HEADER, "").strip()

        if not provided_key:
            logger.warning(
                "Auth: missing x-api-key | method=%s path=%s",
                request.method,
                request.url.path,
            )
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={
                    "error": "Unauthorized",
                    "message": "Missing API key. Include your key in the 'x-api-key' header.",
                },
            )

        # ── Constant-time key comparison ──────────────────────────────────────
        expected_key = settings.app_api_key.get_secret_value()
        if not verify_api_key(provided_key, expected_key):
            logger.warning(
                "Auth: invalid x-api-key | method=%s path=%s",
                request.method,
                request.url.path,
            )
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={
                    "error": "Forbidden",
                    "message": "Invalid API key.",
                },
            )

        # ── Attach validated key to request state for downstream middleware ───
        # NOTE: We store only the key, never log it.
        request.state.api_key = provided_key
        return await call_next(request)
