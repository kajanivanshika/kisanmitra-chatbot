"""
KisanMitra Chatbot Backend — Pydantic Request and Response Models.

All data shapes crossing the API boundary are defined here as Pydantic v2
models.  Using Pydantic ensures:

- Automatic JSON (de-)serialisation with type coercion.
- Rich, self-documenting OpenAPI schemas in ``/docs``.
- Validation errors returned as structured 422 responses — no boilerplate
  required in route handlers.

Phase 2 changes
---------------
- :class:`ChatRequest` gains an optional ``conversation_id`` field so that
  clients can continue an existing conversation across multiple requests.
- :class:`ChatResponse` gains three new fields: ``category``,
  ``confidence``, and ``conversation_id``.

Models
------
:class:`ChatRequest`
    Incoming payload for ``POST /chat``.

:class:`ChatResponse`
    Outgoing payload for ``POST /chat``.

:class:`ErrorResponse`
    Standardised error envelope returned by exception handlers.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """Request body for ``POST /chat``.

    Attributes:
        question: The farmer's question in natural language.  Must be a
            non-empty string after stripping leading and trailing whitespace.
            Maximum length is 2 000 characters.
        conversation_id: Optional identifier for an existing conversation.
            When provided, the backend retrieves the stored history for that
            conversation and includes it in the prompt sent to Gemini,
            enabling multi-turn dialogue.  When omitted or ``null``, a new
            conversation is started and a fresh UUID is assigned.

    Example::

        {
            "question": "How do I treat tomato leaf blight?",
            "conversation_id": null
        }
    """

    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description=(
            "The farming question to answer.  "
            "Must be a non-empty string (1–2 000 characters)."
        ),
        examples=["How do I treat tomato leaf blight?"],
    )

    conversation_id: str | None = Field(
        default=None,
        description=(
            "Optional conversation identifier.  "
            "Supply a value returned by a previous response to continue "
            "the conversation with history.  Omit to start a new conversation."
        ),
        examples=[None, "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c"],
    )

    @field_validator("question", mode="before")
    @classmethod
    def _strip_and_reject_blank(cls, value: object) -> str:
        """Strip surrounding whitespace and reject blank strings.

        Pydantic's ``min_length=1`` only fires after the value has been cast
        to ``str``.  This validator ensures that a question consisting solely
        of whitespace (e.g. ``"   "``) is rejected before the service layer
        ever sees it.

        Args:
            value: The raw value supplied by the caller.

        Returns:
            The stripped string if it is non-empty.

        Raises:
            ValueError: If the stripped string is empty.
        """
        stripped = str(value).strip()
        if not stripped:
            raise ValueError(
                "question must not be empty or contain only whitespace."
            )
        return stripped

    @field_validator("conversation_id", mode="before")
    @classmethod
    def _normalise_conversation_id(cls, value: object) -> str | None:
        """Normalise the conversation ID — strip whitespace and coerce empty to None.

        Args:
            value: The raw value supplied by the caller.

        Returns:
            The stripped string, or ``None`` if the value is absent,
            ``null``, or whitespace-only.
        """
        if value is None:
            return None
        stripped = str(value).strip()
        return stripped if stripped else None

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"question": "How do I treat tomato leaf blight?", "conversation_id": None},
                {"question": "What fertilizer is best for potato crops?", "conversation_id": None},
                {"question": "When should I irrigate wheat?", "conversation_id": None},
                {
                    "question": "What about the dosage?",
                    "conversation_id": "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
                },
            ]
        }
    }


class ChatResponse(BaseModel):
    """Successful response body for ``POST /chat``.

    Attributes:
        answer: The AI-generated answer to the farmer's question.
        category: Automatically classified topic of the answer.  One of:
            ``"Disease"``, ``"Weather"``, ``"Irrigation"``, ``"Fertilizer"``,
            ``"Pest"``, ``"Government Scheme"``, ``"Soil"``,
            ``"Crop Management"``, ``"General Agriculture"``.
        confidence: The service's assessment of answer reliability.  One of:
            ``"High"``, ``"Medium"``, or ``"Low"``.  Determined by answer
            length and the presence of uncertainty language.
        conversation_id: The UUID identifying this conversation.  Clients
            should persist this value and supply it in subsequent
            :class:`ChatRequest` bodies to enable multi-turn dialogue.

    Example::

        {
            "answer": "Tomato leaf blight can be treated by...",
            "category": "Disease",
            "confidence": "High",
            "conversation_id": "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c"
        }
    """

    answer: str = Field(
        ...,
        description="The AI-generated answer to the farmer's question.",
        examples=["Tomato leaf blight is caused by Alternaria solani..."],
    )

    category: str = Field(
        ...,
        description=(
            "Automatically classified topic of the answer. "
            "One of: Disease, Weather, Irrigation, Fertilizer, Pest, "
            "Government Scheme, Soil, Crop Management, General Agriculture."
        ),
        examples=["Disease"],
    )

    confidence: str = Field(
        ...,
        description=(
            "AI answer reliability assessment. "
            "One of: High, Medium, Low."
        ),
        examples=["High"],
    )

    conversation_id: str = Field(
        ...,
        description=(
            "UUID identifying this conversation.  "
            "Pass this value in subsequent requests to continue the dialogue."
        ),
        examples=["3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c"],
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "answer": (
                        "Tomato leaf blight (Early Blight) is caused by the "
                        "fungus Alternaria solani. Treatment steps: (1) Remove "
                        "and destroy affected leaves. (2) Apply a copper-based "
                        "fungicide every 7–10 days..."
                    ),
                    "category": "Disease",
                    "confidence": "High",
                    "conversation_id": "3f7a1b2c-4d5e-6f7a-8b9c-0d1e2f3a4b5c",
                }
            ]
        }
    }


class ErrorResponse(BaseModel):
    """Standardised error envelope returned by all exception handlers.

    All non-2xx responses from this API follow this shape so that client
    applications can parse errors uniformly.

    Attributes:
        error:   A machine-readable error code (snake_case).
        message: A human-readable description of the error.
        detail:  Optional additional context to help diagnose the issue.

    Example::

        {
            "error": "gemini_service_error",
            "message": "The AI service is temporarily unavailable.",
            "detail": "Gemini API returned a 503 status code."
        }
    """

    error: str = Field(..., description="Machine-readable error code (snake_case).")
    message: str = Field(..., description="Human-readable error description.")
    detail: str | None = Field(
        default=None,
        description="Optional additional context to aid debugging.",
    )
