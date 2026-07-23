"""
KisanMitra Chatbot Backend — Middleware Package.

Re-exports all middleware classes so that :mod:`app.main` can register them
from a single, stable import path::

    from app.middleware import (
        AuthMiddleware,
        RateLimiterMiddleware,
        SecurityHeadersMiddleware,
        RequestLoggingMiddleware,
    )

Middleware registration order in :func:`~app.main.create_app`
-------------------------------------------------------------
Starlette processes ``add_middleware()`` calls in LIFO (last-in, first-out)
order for **requests** — the last middleware added is the outermost wrapper
and the first to see each incoming request.

The intended request-processing order is::

    RequestLogging → SecurityHeaders → Auth → RateLimiter → Route Handler

Which maps to this ``add_middleware`` sequence (innermost first)::

    app.add_middleware(RateLimiterMiddleware)       # 1 — innermost
    app.add_middleware(AuthMiddleware)              # 2
    app.add_middleware(SecurityHeadersMiddleware)   # 3
    app.add_middleware(RequestLoggingMiddleware)    # 4 — outermost

This ordering ensures:

- Security headers are present on **every** response (including 401 / 403 / 429).
- Rate limiting only applies to **authenticated** requests.
- The access log captures the **total** wall-clock time including auth and
  rate-limit checks.
"""

from app.middleware.auth import AuthMiddleware
from app.middleware.rate_limiter import RateLimiterMiddleware
from app.middleware.request_logging import RequestLoggingMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware

__all__ = [
    "AuthMiddleware",
    "RateLimiterMiddleware",
    "SecurityHeadersMiddleware",
    "RequestLoggingMiddleware",
]
