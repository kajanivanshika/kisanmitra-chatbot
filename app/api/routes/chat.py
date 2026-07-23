"""
KisanMitra Chatbot Backend — Chat Router.

Defines the ``POST /chat`` endpoint that accepts a farming question and
returns an AI-generated answer from Google Gemini.

The router:
- Validates the incoming request via the :class:`~app.models.ChatRequest`
  Pydantic model (FastAPI handles 422 Unprocessable Entity automatically).
- Delegates to :class:`~app.services.ChatService` for AI generation.
- Maps domain exceptions to appropriate HTTP error responses.

Dependency injection
--------------------
:func:`get_chat_service` is a FastAPI dependency that provides a
:class:`~app.services.ChatService` instance to the route handler.
The service is intentionally created inside the dependency rather than at
module import time so that:

1. Unit tests can override the dependency with a mock.
2. Configuration errors surface at request time with a 503 response rather
   than crashing the entire application at startup.

Phase 2 changes
---------------
- The handler now passes ``request.conversation_id`` to
  :meth:`~app.services.ChatService.answer_question`.
- The returned :class:`~app.services.chat_service.ServiceResult` is mapped
  to the enriched :class:`~app.models.ChatResponse` (``answer``, ``category``,
  ``confidence``, ``conversation_id``).

Routes
------
``POST /chat``
    Accepts a JSON body with ``question`` (required) and optional
    ``conversation_id``, returns a JSON body with ``answer``, ``category``,
    ``confidence``, and ``conversation_id``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.exceptions import ConfigurationError, GeminiServiceError, InvalidRequestError
from app.models.chat import ChatRequest, ChatResponse, ErrorResponse
from app.services.chat_service import ChatService

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)


# ─── Dependency ───────────────────────────────────────────────────────────────


def get_chat_service() -> ChatService:
    """FastAPI dependency that provides a :class:`ChatService` instance.

    Instantiates :class:`ChatService` on demand.  If the service cannot be
    created (e.g. because ``GEMINI_API_KEY`` is missing), a
    :class:`ConfigurationError` is raised here and converted to an HTTP 503
    by the exception handler registered in :mod:`app.main`.

    Returns:
        A ready-to-use :class:`ChatService` instance.

    Raises:
        :class:`~app.core.exceptions.ConfigurationError`: If the Gemini SDK
            cannot be configured (missing or invalid API key).
        :class:`~app.core.exceptions.GeminiServiceError`: If the SDK raises
            during initialisation for any other reason.
    """
    return ChatService()


# ─── Route ────────────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=ChatResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask the AI farming assistant a question",
    description=(
        "Submit a natural-language farming question and receive an "
        "AI-generated answer from KisanMitra's Gemini-powered assistant. "
        "The assistant specialises in crop diseases, fertilizers, irrigation, "
        "pest control, and general agricultural guidance."
    ),
    responses={
        200: {
            "description": "AI-generated answer returned successfully.",
            "model": ChatResponse,
        },
        422: {
            "description": "Request validation failed (e.g. empty question).",
        },
        503: {
            "description": "AI service is temporarily unavailable.",
            "model": ErrorResponse,
        },
        500: {
            "description": "Unexpected server error.",
            "model": ErrorResponse,
        },
    },
)
async def chat(
    request: ChatRequest,
    service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    """Handle ``POST /chat`` — forward a farming question to Gemini and return the answer.

    Args:
        request: Validated request body containing the farmer's question.
        service: :class:`ChatService` instance injected by FastAPI's DI system.

    Returns:
        A :class:`ChatResponse` containing the AI-generated answer.

    Raises:
        :class:`fastapi.HTTPException` 503: When the Gemini service is
            unavailable or the API key is not configured.
        :class:`fastapi.HTTPException` 500: For any other unexpected error.

    Example request::

        POST /api/v1/chat
        Content-Type: application/json

        {"question": "How do I treat tomato leaf blight?", "conversation_id": null}

    Example response::

        HTTP/1.1 200 OK
        Content-Type: application/json

        {
            "answer": "Tomato leaf blight is caused by...",
            "category": "Disease",
            "confidence": "High",
            "conversation_id": "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c"
        }
    """
    try:
        result = await service.answer_question(
            question=request.question,
            conversation_id=request.conversation_id,
        )
        return ChatResponse(
            answer=result.answer,
            category=result.category,
            confidence=result.confidence,
            conversation_id=result.conversation_id,
        )

    except (ConfigurationError, GeminiServiceError) as exc:
        # Surface AI/config failures as 503 Service Unavailable so that
        # upstream load balancers and monitoring tools treat them correctly.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": _to_error_code(exc),
                "message": exc.message,
                "detail": exc.detail,
            },
        ) from exc

    except InvalidRequestError as exc:
        # Semantic validation errors are 400 Bad Request.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "invalid_request",
                "message": exc.message,
                "detail": exc.detail,
            },
        ) from exc


def _to_error_code(exc: ConfigurationError | GeminiServiceError) -> str:
    """Convert a domain exception to a snake_case error code string.

    Args:
        exc: The exception to convert.

    Returns:
        A snake_case error code string suitable for the ``error`` field of
        :class:`~app.models.ErrorResponse`.
    """
    mapping: dict[type, str] = {
        ConfigurationError: "configuration_error",
        GeminiServiceError: "gemini_service_error",
    }
    return mapping.get(type(exc), "internal_error")
