"""
KisanMitra Chatbot Backend — Security Headers Middleware.

:class:`SecurityHeadersMiddleware` appends a standard set of defensive HTTP
response headers to **every** response served by the application — including
error responses produced by other middleware (401, 403, 429, 500).

Why each header matters
-----------------------

``X-Content-Type-Options: nosniff``
    Prevents browsers from MIME-sniffing a response away from the declared
    ``Content-Type``.  Mitigates MIME-confusion attacks.

``X-Frame-Options: DENY``
    Prevents the API responses from being embedded in ``<iframe>`` or
    ``<frame>`` elements.  Mitigates click-jacking attacks.

``Referrer-Policy: strict-origin-when-cross-origin``
    Restricts the ``Referer`` header sent with cross-origin requests to just
    the origin (scheme + host), not the full URL.  Prevents leaking API paths
    via referrer headers.

``Cache-Control: no-store``
    Instructs every cache (browser, CDN, proxy) not to persist the response.
    API responses containing agricultural advice should not be cached and
    replayed; they may be stale or context-dependent.

``X-XSS-Protection: 0``
    Disables the legacy browser XSS auditor.  Modern browsers have removed
    this feature and setting it to ``0`` avoids the auditor being exploited
    to block legitimate content.

``Permissions-Policy: geolocation=(), microphone=(), camera=()``
    Explicitly disables sensitive browser permissions.  The KisanMitra API
    does not use client-side geolocation, microphone, or camera access.

Placement in middleware stack
------------------------------
``SecurityHeadersMiddleware`` is registered **outside** (i.e. processes
responses after) :class:`~app.middleware.auth.AuthMiddleware` and
:class:`~app.middleware.rate_limiter.RateLimiterMiddleware` so that security
headers are present on authentication errors (401, 403) and rate-limit errors
(429) as well as successful responses.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware that appends defensive security headers to every response.

    This middleware is intentionally stateless and side-effect-free.  It
    only mutates the outgoing ``Response.headers`` dict and never inspects
    or modifies the request body, URL, or state.

    All headers listed in :mod:`app.middleware.security_headers` module
    docstring are applied unconditionally.  This means even error responses
    (401, 403, 429, 500) carry the full set of security headers.
    """

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        """Forward the request and append security headers to the response.

        Args:
            request: The incoming HTTP request (not inspected).
            call_next: Callable that forwards the request to the next handler.

        Returns:
            The response from the downstream handler, augmented with
            security headers.
        """
        response: Response = await call_next(request)

        # ── Prevent MIME-type sniffing ────────────────────────────────────────
        response.headers["X-Content-Type-Options"] = "nosniff"

        # ── Prevent click-jacking via iframes ─────────────────────────────────
        response.headers["X-Frame-Options"] = "DENY"

        # ── Limit referrer information on cross-origin requests ───────────────
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # ── Disable all caching of API responses ──────────────────────────────
        response.headers["Cache-Control"] = "no-store"

        # ── Disable legacy XSS auditor (safer to turn it off entirely) ────────
        response.headers["X-XSS-Protection"] = "0"

        # ── Restrict browser feature access ───────────────────────────────────
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=()"
        )

        return response
