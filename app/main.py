"""
KisanMitra Chatbot Backend — FastAPI Application Entry Point (Phase 4).

This module creates and configures the :class:`fastapi.FastAPI` application
instance.  It is the only file that Uvicorn imports at startup.

Full middleware stack (outermost → innermost)
---------------------------------------------

::

    HTTP Request
         │
         ▼
    CORSMiddleware            (handles preflight; adds Access-Control headers)
         │
         ▼
    RequestLoggingMiddleware  (measures total duration, emits access log)
         │
         ▼
    SecurityHeadersMiddleware (adds 6 defensive HTTP headers to ALL responses)
         │
         ▼
    AuthMiddleware            (validates x-api-key; 401/403 if missing/invalid)
         │
         ▼
    RateLimiterMiddleware     (60 req/min per key; 429 if exceeded)
         │
         ▼
    FastAPI Router  ──→  ChatRequest (Pydantic validation)
         │
         ▼
    chat() handler  ──→  ChatService.answer_question()
                               │
                               ├─ AgricultureScopeGuard
                               ├─ ConversationStore
                               ├─ build_prompt()
                               ├─ Gemini API
                               ├─ _classify_category()
                               └─ _determine_confidence()
                               │
                               ▼
                         ChatResponse (Pydantic serialisation)

Exception flow
--------------

::

    GeminiServiceError  ──→  HTTP 503 Service Unavailable
    ConfigurationError  ──→  HTTP 503 Service Unavailable
    InvalidRequestError ──→  HTTP 400 Bad Request
    ValidationError     ──→  HTTP 422 Unprocessable Entity  (FastAPI built-in)
    Exception           ──→  HTTP 500 Internal Server Error (global handler)

Lifecycle
---------
The :func:`lifespan` context manager runs startup/shutdown logic:

- **Startup**: configure logging, validate settings, warm imports, log summary.
- **Shutdown**: flush logs, release resources.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncIterator

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.api.routes.chat import router as chat_router
from app.core.config import settings
from app.core.exceptions import (
    ConfigurationError,
    GeminiServiceError,
    KisanMitraBaseError,
)
from app.core.logging_config import setup_logging
from app.middleware import (
    AuthMiddleware,
    RateLimiterMiddleware,
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
)
from app.models.chat import ErrorResponse

# ─────────────────────────────────────────────────────────────────────────────
# Startup time tracking (set in lifespan, read by /health)
# ─────────────────────────────────────────────────────────────────────────────

#: Monotonic timestamp recorded at startup.  Used to compute uptime in /health.
_startup_monotonic: float = 0.0

#: UTC wall-clock timestamp recorded at startup.  Included in /health response.
_startup_utc: str = ""


# ─────────────────────────────────────────────────────────────────────────────
# Application lifespan
# ─────────────────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:  # noqa: ARG001
    """Manage application startup and shutdown lifecycle events.

    **Startup sequence:**

    1. Configure the root logger using :func:`~app.core.logging_config.setup_logging`.
    2. Record monotonic startup time for uptime tracking.
    3. Validate that all required environment variables are present.
    4. Warm-import :class:`~app.services.chat_service.ChatService` so the
       first real request does not pay the SDK initialisation cost.
    5. Emit a structured startup summary log.

    **Shutdown sequence:**

    1. Emit a shutdown log record.
    2. Python's ``logging`` module flushes handlers automatically when the
       process exits; no explicit flush is needed here.

    Args:
        app: The :class:`fastapi.FastAPI` instance (not used directly; the
            parameter satisfies the FastAPI lifespan signature).

    Yields:
        Control to FastAPI while the server is running.
    """
    global _startup_monotonic, _startup_utc

    # ── Configure logging first so every subsequent log is formatted ──────────
    import logging as _logging
    log_level = getattr(_logging, settings.log_level, _logging.INFO)
    setup_logging(level=log_level)

    logger = logging.getLogger(__name__)

    # ── Record startup timestamps ─────────────────────────────────────────────
    _startup_monotonic = time.monotonic()
    _startup_utc = datetime.now(timezone.utc).isoformat()

    # ── Validate configuration (fail fast) ───────────────────────────────────
    # settings is already validated by Pydantic at module-import time.
    # Re-access key fields here to surface any deferred errors clearly.
    _ = settings.gemini_api_key.get_secret_value()
    _ = settings.app_api_key.get_secret_value()

    # ── Warm up service imports ───────────────────────────────────────────────
    # Importing ChatService here forces any SDK-level lazy initialisation to
    # happen at startup rather than on the first request.
    try:
        from app.services.chat_service import ChatService  # noqa: F401
        gemini_status = "available"
    except Exception as exc:
        logger.warning("ChatService warm-up failed: %s", exc)
        gemini_status = "unavailable"

    # ── Startup summary ───────────────────────────────────────────────────────
    cors = settings.cors_origins
    logger.info("=" * 60)
    logger.info("KisanMitra Chatbot API")
    logger.info("  Version   : %s", settings.app_version)
    logger.info("  Env       : %s", settings.app_env)
    logger.info("  Log level : %s", settings.log_level)
    logger.info("  Gemini    : %s (%s)", settings.gemini_model, gemini_status)
    logger.info("  CORS      : %s", ", ".join(cors))
    logger.info("  Started   : %s", _startup_utc)
    logger.info("=" * 60)

    # ── Yield control to FastAPI (server is now running) ──────────────────────
    yield

    # ── Shutdown ──────────────────────────────────────────────────────────────
    uptime = time.monotonic() - _startup_monotonic
    logger.info(
        "KisanMitra Chatbot API shutting down. Uptime: %.1fs", uptime
    )


# ─────────────────────────────────────────────────────────────────────────────
# Application factory
# ─────────────────────────────────────────────────────────────────────────────


def create_app() -> FastAPI:
    """Create and configure the FastAPI application.

    Separating construction into a factory function (instead of creating the
    ``app`` directly at module scope) makes the application testable —
    test suites can call ``create_app()`` without importing side-effects.

    Returns:
        A fully configured :class:`fastapi.FastAPI` instance ready to serve
        requests.
    """
    application = FastAPI(
        title=settings.app_name,
        summary="AI-powered agricultural advice for Indian farmers.",
        description=(
            "## KisanMitra Chatbot API\n\n"
            "Ask any farming question and receive an expert AI-generated answer "
            "powered by Google Gemini.\n\n"
            "### Authentication\n"
            "All `/api/*` endpoints require the `x-api-key` header.\n\n"
            "### Supported topics\n"
            "- Crop disease identification and treatment\n"
            "- Fertilizer and nutrient management\n"
            "- Pest control (chemical and organic)\n"
            "- Irrigation scheduling\n"
            "- Seasonal crop planning\n"
            "- Government agricultural schemes (PM-KISAN, PMFBY, etc.)\n\n"
            "### Quick start\n"
            "```\n"
            "POST /api/v1/chat\n"
            "x-api-key: KM_your_app_api_key\n"
            "Content-Type: application/json\n\n"
            '{"question": "How do I treat tomato leaf blight?"}\n'
            "```"
        ),
        version=settings.app_version,
        contact={
            "name": "KisanMitra Development Team",
            "url": "https://github.com/kisanmitra",
        },
        license_info={
            "name": "MIT",
            "url": "https://opensource.org/licenses/MIT",
        },
        lifespan=lifespan,
        # Disable /docs and /redoc in production to reduce attack surface.
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
        openapi_url="/openapi.json" if settings.is_development else None,
    )

    # ── Routers ───────────────────────────────────────────────────────────────
    application.include_router(chat_router, prefix="/api/v1")

    # ── Middleware ─────────────────────────────────────────────────────────────
    # IMPORTANT: Starlette processes add_middleware() calls in LIFO order for
    # requests.  The LAST middleware added is the OUTERMOST wrapper (first to
    # see the request).  Add in innermost → outermost sequence:
    #
    #   add order      | request processes first
    #   ───────────────────────────────────────
    #   1. RateLimiter | last  (innermost)
    #   2. Auth        | fourth
    #   3. SecHeaders  | third
    #   4. ReqLogging  | second
    #   5. CORS        | first (outermost) — handles OPTIONS preflight before auth
    application.add_middleware(RateLimiterMiddleware)      # innermost
    application.add_middleware(AuthMiddleware)             # next
    application.add_middleware(SecurityHeadersMiddleware)  # next
    application.add_middleware(RequestLoggingMiddleware)   # next
    application.add_middleware(                            # outermost
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "x-api-key", "Accept", "Authorization"],
        expose_headers=["X-RateLimit-Limit", "X-RateLimit-Remaining"],
        max_age=600,   # cache preflight for 10 minutes
    )

    # ── Exception handlers ─────────────────────────────────────────────────────
    _register_exception_handlers(application)

    return application


def _register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application.

    Handlers convert Python exceptions into structured JSON error responses
    that match the :class:`~app.models.ErrorResponse` schema.

    Args:
        app: The FastAPI application instance to register handlers on.
    """

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Handle Pydantic/FastAPI request validation errors (HTTP 422).

        FastAPI raises :class:`~fastapi.exceptions.RequestValidationError` when
        the incoming JSON body fails Pydantic schema validation.  This handler
        formats the error as an :class:`~app.models.ErrorResponse`.
        """
        first_error = exc.errors()[0] if exc.errors() else {}
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ErrorResponse(
                error="validation_error",
                message="The request body is invalid.",
                detail=str(first_error.get("msg", exc)),
            ).model_dump(),
        )

    @app.exception_handler(ConfigurationError)
    async def _configuration_error_handler(
        _request: Request, exc: ConfigurationError
    ) -> JSONResponse:
        """Handle configuration errors raised before the route handler runs."""
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=ErrorResponse(
                error="configuration_error",
                message=exc.message,
                detail=exc.detail,
            ).model_dump(),
        )

    @app.exception_handler(GeminiServiceError)
    async def _gemini_error_handler(
        _request: Request, exc: GeminiServiceError
    ) -> JSONResponse:
        """Handle Gemini API errors raised by :class:`~app.services.ChatService`."""
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=ErrorResponse(
                error="gemini_service_error",
                message=exc.message,
                detail=exc.detail,
            ).model_dump(),
        )

    @app.exception_handler(KisanMitraBaseError)
    async def _base_error_handler(
        _request: Request, exc: KisanMitraBaseError
    ) -> JSONResponse:
        """Catch-all handler for any other :class:`~app.core.exceptions.KisanMitraBaseError`."""
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error="internal_error",
                message=exc.message,
                detail=exc.detail,
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def _unhandled_error_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        """Last-resort handler for completely unexpected exceptions.

        Returns a generic 500 response without leaking internal details in
        production.  In development mode, the raw exception message is
        included in ``detail`` to aid debugging.
        """
        detail = str(exc) if settings.is_development else None
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error="internal_server_error",
                message="An unexpected error occurred. Please try again later.",
                detail=detail,
            ).model_dump(),
        )


# ─────────────────────────────────────────────────────────────────────────────
# Application instance (module-level for Uvicorn)
# ─────────────────────────────────────────────────────────────────────────────

app: FastAPI = create_app()


# ─────────────────────────────────────────────────────────────────────────────
# Public utility endpoints
# These routes are exempt from API key authentication (see core/security.py).
# ─────────────────────────────────────────────────────────────────────────────


def _uptime_string() -> str:
    """Return a human-readable uptime string since server startup.

    Returns:
        A string like ``"2h 14m 07s"`` or ``"0s"`` before first startup.
    """
    if not _startup_monotonic:
        return "0s"
    elapsed = int(time.monotonic() - _startup_monotonic)
    hours, remainder = divmod(elapsed, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {seconds:02d}s"
    if minutes:
        return f"{minutes}m {seconds:02d}s"
    return f"{seconds}s"


@app.get(
    "/",
    summary="API root",
    description="Returns API discovery information — name, version, key endpoints.",
    tags=["Info"],
    include_in_schema=True,
)
async def root() -> dict[str, str]:
    """Return API discovery information.

    This endpoint is always public and is the first thing a Flutter client
    should call to confirm connectivity and discover key endpoints.

    Returns:
        A dictionary with application name, version, and key endpoint paths.
    """
    return {
        "application": settings.app_name,
        "version": settings.app_version,
        "documentation": "/docs" if settings.is_development else "disabled in production",
        "health": "/health",
        "chat": "/api/v1/chat",
    }


@app.get(
    "/version",
    summary="Version information",
    description="Returns structured version information for the application and API.",
    tags=["Info"],
    include_in_schema=True,
)
async def version_info() -> dict[str, str]:
    """Return application version metadata.

    Intended for Flutter clients to confirm they are talking to a compatible
    backend version before making chat requests.

    Returns:
        A dictionary with application name, semantic version, and API version.
    """
    return {
        "application": settings.app_name,
        "version": settings.app_version,
        "api": "v1",
        "environment": settings.app_env,
    }


@app.get(
    "/health",
    summary="Health check",
    description=(
        "Returns HTTP 200 with structured status information. "
        "Used by load balancers, container orchestrators, and monitoring tools. "
        "This endpoint does NOT require an API key."
    ),
    tags=["Health"],
    include_in_schema=True,
)
async def health_check() -> dict[str, str]:
    """Return a structured health-check payload.

    Called by Render/Railway health checks every 30 seconds.
    Also called by the Flutter app on startup to confirm connectivity.

    Checks performed
    ----------------
    - **Server**: Always ``"healthy"`` if this function executes.
    - **Gemini**: ``"configured"`` if ``GEMINI_API_KEY`` is present and
      valid (does **not** make a live API call — that would add latency).

    Returns:
        A dictionary with status, service name, version, environment,
        Gemini configuration status, uptime, and UTC timestamp.

    Example response::

        {
            "status": "healthy",
            "service": "KisanMitra Chatbot",
            "version": "4.0.0",
            "environment": "production",
            "gemini": "configured",
            "uptime": "2h 14m 07s",
            "timestamp": "2026-07-22T12:00:00+00:00"
        }
    """
    # Check Gemini key is present (don't call the API — too expensive for health)
    try:
        _ = settings.gemini_api_key.get_secret_value()
        gemini_status = "configured"
    except Exception:
        gemini_status = "not configured"

    return {
        "status": "healthy",
        "service": "KisanMitra Chatbot",
        "version": settings.app_version,
        "environment": settings.app_env,
        "gemini": gemini_status,
        "uptime": _uptime_string(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
