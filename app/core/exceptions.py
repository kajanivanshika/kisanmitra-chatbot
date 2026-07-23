"""
KisanMitra Chatbot Backend — Custom Exception Hierarchy.

All application-level exceptions inherit from :class:`KisanMitraBaseError` so
that callers can catch every domain error with a single ``except`` clause.

Exception hierarchy::

    KisanMitraBaseError
    ├── ConfigurationError      # Missing or invalid configuration (e.g. API key)
    ├── GeminiServiceError      # Gemini API communication failure
    └── InvalidRequestError     # Malformed or semantically invalid request

Usage::

    from app.core.exceptions import GeminiServiceError

    raise GeminiServiceError("Model returned an empty response.")
"""

from __future__ import annotations


class KisanMitraBaseError(Exception):
    """Base class for all KisanMitra application errors.

    All domain-specific exceptions derive from this class so that the FastAPI
    exception handlers can register a single broad catch-all alongside narrower
    per-type handlers.

    Attributes:
        message: Human-readable description of the error.
        detail:  Optional additional context (e.g. an upstream error message).
    """

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(message={self.message!r}, detail={self.detail!r})"


class ConfigurationError(KisanMitraBaseError):
    """Raised when application configuration is missing or invalid.

    Typical triggers:
    - ``GEMINI_API_KEY`` environment variable is absent or contains the
      placeholder value from ``.env.example``.
    - A required setting fails Pydantic validation at startup.

    Example::

        raise ConfigurationError(
            "GEMINI_API_KEY is not set.",
            detail="Set the variable in your .env file or system environment.",
        )
    """


class GeminiServiceError(KisanMitraBaseError):
    """Raised when the Google Gemini API returns an error or unexpected response.

    Typical triggers:
    - Network timeout or connectivity failure reaching the Gemini endpoint.
    - Gemini returns an empty or blocked response (e.g. safety filters).
    - The API quota has been exceeded.
    - The specified model identifier does not exist or is unavailable.

    Example::

        raise GeminiServiceError(
            "Gemini returned an empty response.",
            detail="The model may have blocked the content due to safety filters.",
        )
    """


class InvalidRequestError(KisanMitraBaseError):
    """Raised when the incoming request is semantically invalid.

    This is distinct from Pydantic validation errors (which cover *structural*
    issues like missing fields or wrong types).  :class:`InvalidRequestError`
    covers *semantic* problems — for example, a ``question`` field that passes
    schema validation but contains only whitespace.

    Example::

        raise InvalidRequestError(
            "Question must not be empty or whitespace only.",
        )
    """
