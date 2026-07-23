"""
KisanMitra Chatbot Backend — Core Security Utilities.

This module owns the **pure business logic** for API key validation.
It is intentionally separate from middleware so that:

1. Middleware stays thin — it calls this module and returns an HTTP response.
2. These functions can be unit-tested without an HTTP context.
3. Authentication logic is never mixed into route handlers or services.

Security design
---------------
API keys are compared using :func:`hmac.compare_digest` (constant-time
comparison) to prevent timing-based side-channel attacks.  An attacker who
measures response latency cannot infer how many characters of the key were
correct before the comparison short-circuited.

Excluded paths
--------------
:data:`AUTH_EXCLUDED_PATHS` lists every URL path that is accessible without
an ``x-api-key`` header.  These are intentionally minimal:

- ``/health`` — required by load balancers and container orchestrators.
- ``/docs``, ``/redoc``, ``/openapi.json`` — Swagger UI (development only;
  FastAPI disables these endpoints in production).

Functions
---------
:func:`verify_api_key`
    Constant-time comparison between a provided key and the expected key.

:func:`is_public_path`
    Returns ``True`` if the given URL path is excluded from authentication.
"""

from __future__ import annotations

import hmac
from typing import Final

# ─────────────────────────────────────────────────────────────────────────────
# Public path exclusion list
# ─────────────────────────────────────────────────────────────────────────────

AUTH_EXCLUDED_PATHS: Final[frozenset[str]] = frozenset(
    {
        "/",         # Root discovery endpoint — always public
        "/health",   # Always public — required by health checks
        "/version",  # Version info — always public
        "/docs",         # Swagger UI (disabled in production by FastAPI config)
        "/redoc",        # ReDoc UI  (disabled in production by FastAPI config)
        "/openapi.json", # OpenAPI schema (disabled in production by FastAPI config)
    }
)


# ─────────────────────────────────────────────────────────────────────────────
# Security functions
# ─────────────────────────────────────────────────────────────────────────────


def verify_api_key(provided_key: str, expected_key: str) -> bool:
    """Compare two API key strings using a constant-time algorithm.

    Using :func:`hmac.compare_digest` ensures that the comparison takes the
    same wall-clock time regardless of how many leading characters match.
    This prevents timing-based side-channel attacks where an attacker could
    iteratively discover the correct key by measuring response latency.

    Both strings are encoded to UTF-8 bytes before comparison.  If either
    value is empty the function returns ``False`` immediately (an empty key
    is never valid).

    Args:
        provided_key: The key extracted from the incoming ``x-api-key``
            HTTP header.
        expected_key: The application API key loaded from the
            ``APP_API_KEY`` environment variable.

    Returns:
        ``True`` if ``provided_key`` matches ``expected_key`` exactly;
        ``False`` otherwise.

    Example::

        from app.core.security import verify_api_key

        if not verify_api_key(header_value, settings.app_api_key.get_secret_value()):
            # reject request
    """
    if not provided_key or not expected_key:
        return False
    return hmac.compare_digest(
        provided_key.encode("utf-8"),
        expected_key.encode("utf-8"),
    )


def is_public_path(path: str) -> bool:
    """Return ``True`` if ``path`` is excluded from API key authentication.

    Checks the URL path (without query string) against the
    :data:`AUTH_EXCLUDED_PATHS` frozenset.  Paths not in the set require a
    valid ``x-api-key`` header.

    Args:
        path: The URL path component from the incoming request
            (e.g. ``"/health"`` or ``"/api/v1/chat"``).

    Returns:
        ``True`` if the path is public (no API key required);
        ``False`` if the path must be authenticated.

    Example::

        from app.core.security import is_public_path

        if is_public_path(request.url.path):
            return await call_next(request)   # skip auth
    """
    return path in AUTH_EXCLUDED_PATHS
