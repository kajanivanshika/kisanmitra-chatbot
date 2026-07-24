"""
KisanMitra Chatbot Backend — Application Settings.

All configuration is read exclusively from environment variables (or a local
``.env`` file loaded via ``python-dotenv``).  No secrets are ever hardcoded.

Phase 3 additions
-----------------
- :attr:`~Settings.app_api_key` — application-level API key.
- :attr:`~Settings.app_debug` — debug mode flag.
- :attr:`~Settings.log_level` — root logger level.

Phase 4 additions
-----------------
- :attr:`~Settings.app_name` — human-readable application name.
- :attr:`~Settings.app_version` — semantic version string.
- :attr:`~Settings.allowed_origins` — comma-separated CORS origins.
- :attr:`~Settings.cors_origins` — parsed list derived from
  :attr:`allowed_origins`.

Usage::

    from app.core.config import settings

    api_key = settings.gemini_api_key
    app_key = settings.app_api_key.get_secret_value()
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralised application configuration loaded from environment variables.

    Every field maps 1-to-1 to an environment variable.  ``pydantic-settings``
    raises a ``ValidationError`` at startup if a required field is absent,
    guaranteeing fail-fast behaviour before any request is served.

    Attributes:
        gemini_api_key: Google Gemini API key.  Stored as :class:`SecretStr`
            so the value is never accidentally exposed in logs or ``repr``.
        gemini_model: The Gemini model identifier to use for generation.
            Defaults to ``"gemini-1.5-flash"``.
        gemini_max_output_tokens: Maximum number of tokens the model may
            produce per response.  Defaults to ``1024``.
        app_api_key: Application-level API key required by all protected
            endpoints.  Clients must send this in the ``x-api-key`` header.
            Stored as :class:`SecretStr`.  Must start with ``KM_`` and be at
            least 20 characters long.
        app_host: Uvicorn bind host.  Defaults to ``"0.0.0.0"``.
        app_port: Uvicorn bind port.  Defaults to ``8000``.
        app_env: Runtime environment tag (``"development"`` or
            ``"production"``).  Defaults to ``"development"``.
        app_debug: Enable debug mode.  Defaults to ``False``.
        log_level: Python logging level name (``"DEBUG"``, ``"INFO"``,
            ``"WARNING"``, ``"ERROR"``, ``"CRITICAL"``).  Defaults to
            ``"INFO"``.
        app_name: Human-readable application name returned by info endpoints.
            Defaults to ``"KisanMitra AI Farming Assistant"``.
        app_version: Semantic version string (e.g. ``"4.0.0"``).
        allowed_origins: Comma-separated list of allowed CORS origins.
            Defaults to ``"*"`` (all origins) for development convenience.
            **Set explicit origins in production** (e.g.
            ``"https://app.kisanmitra.in,https://web.kisanmitra.in"``).
    """

    model_config = SettingsConfigDict(
        # Load a local .env file when present; silently ignore if absent.
        env_file=".env",
        env_file_encoding="utf-8",
        # Raise an error for any extra environment variables (strict mode).
        extra="ignore",
        # Allow case-insensitive environment variable names.
        case_sensitive=False,
    )

    # ── Gemini ────────────────────────────────────────────────────────────────

    gemini_api_key: SecretStr = Field(
        ...,
        description="Google Gemini API key.  Required.  Never hardcode this.",
    )

    gemini_model: str = Field(
        default="gemini-2.5-flash-lite",
        description=(
            "Gemini model identifier for text generation. "
            "Use 'gemini-2.5-flash-lite' (stable, all accounts) or "
            "'gemini-2.5-flash' / 'gemini-3.5-flash' if your account supports them. "
            "Override via the GEMINI_MODEL environment variable."
        ),
    )

    gemini_max_output_tokens: int = Field(
        default=1024,
        ge=64,
        le=8192,
        description="Maximum tokens per model response.",
    )

    # ── Application security ────────────────────────────────────────────────────

    app_api_key: SecretStr = Field(
        ...,
        description=(
            "Application API key sent by clients in the 'x-api-key' header. "
            "Required.  Must start with 'KM_' and be at least 20 characters. "
            "Never hardcode this value."
        ),
    )

    # ── Server ────────────────────────────────────────────────────────────────

    app_host: str = Field(default="0.0.0.0", description="Uvicorn bind host.")
    app_port: int = Field(default=8000, ge=1, le=65535, description="Uvicorn bind port.")
    app_env: str = Field(default="development", description="Runtime environment tag.")
    app_debug: bool = Field(
        default=False,
        description="Enable debug mode (verbose error details, relaxed validation).",
    )
    log_level: str = Field(
        default="INFO",
        description=(
            "Python root logger level name. "
            "One of: DEBUG, INFO, WARNING, ERROR, CRITICAL."
        ),
    )

    # ── Application identity ─────────────────────────────────────────────────────

    app_name: str = Field(
        default="KisanMitra AI Farming Assistant",
        description="Human-readable application name returned by /version and / endpoints.",
    )
    app_version: str = Field(
        default="4.0.0",
        description="Semantic version string (e.g. '4.0.0').",
    )

    # ── CORS ──────────────────────────────────────────────────────────────────

    allowed_origins: str = Field(
        default="*",
        description=(
            "Comma-separated list of allowed CORS origins. "
            "Use '*' in development. "
            "Set explicit origins in production, e.g. "
            "'https://app.kisanmitra.in,https://web.kisanmitra.in'."
        ),
    )

    # ── Validators ────────────────────────────────────────────────────────────

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _api_key_must_not_be_placeholder(cls, value: str) -> str:
        """Reject placeholder values; accept both legacy and current key formats.

        Google AI Studio issues API keys in two formats:

        - **Legacy format** — starts with ``AIza`` (e.g. ``AIzaSy...``).
        - **Current format** — starts with ``AQ.`` (e.g. ``AQ.Ab8RN6KT...``).

        Both formats are accepted.  Only empty strings and the known
        placeholder shipped in ``.env.example`` are rejected.

        Args:
            value: The raw ``GEMINI_API_KEY`` environment variable value.

        Returns:
            The validated key string, unchanged.

        Raises:
            ValueError: If the value is empty or the example placeholder.
        """
        stripped = str(value).strip()
        if not stripped or stripped == "your_gemini_api_key_here":
            raise ValueError(
                "GEMINI_API_KEY is not set. "
                "Copy .env.example to .env and add your real API key. "
                "Google AI Studio issues keys starting with 'AIza' or 'AQ.' — "
                "both formats are accepted. "
                "Get a key at https://aistudio.google.com/app/apikey"
            )
        return stripped

    @field_validator("app_api_key", mode="before")
    @classmethod
    def _app_api_key_must_be_valid(cls, value: str) -> str:
        """Validate the application API key.

        The key must:

        - Not be the placeholder value from ``.env.example``.
        - Start with the ``KM_`` prefix to be easily identifiable.
        - Be at least 20 characters long to provide sufficient entropy.

        Args:
            value: The raw environment variable value.

        Returns:
            The validated key string.

        Raises:
            ValueError: If the key is a placeholder, missing the ``KM_``
                prefix, or shorter than 20 characters.
        """
        stripped = str(value).strip()
        placeholder = "KM_your_application_api_key_here"
        if not stripped or stripped == placeholder:
            raise ValueError(
                "APP_API_KEY is not set. "
                "Copy .env.example to .env and generate a secure key "
                "starting with 'KM_' (minimum 20 characters)."
            )
        if not stripped.startswith("KM_"):
            raise ValueError(
                "APP_API_KEY must start with 'KM_' (e.g. KM_abc123...). "
                "This prefix makes the key clearly identifiable as a "
                "KisanMitra application key."
            )
        if len(stripped) < 20:
            raise ValueError(
                f"APP_API_KEY must be at least 20 characters long "
                f"(got {len(stripped)}).  Generate a longer key for security."
            )
        return stripped

    @field_validator("log_level", mode="before")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        """Ensure LOG_LEVEL is a recognised Python logging level name.

        Args:
            value: The raw environment variable value.

        Returns:
            The upper-cased level name.

        Raises:
            ValueError: If the value is not a valid Python logging level.
        """
        import logging as _logging
        normalised = str(value).strip().upper()
        if not hasattr(_logging, normalised):
            raise ValueError(
                f"LOG_LEVEL must be one of: DEBUG, INFO, WARNING, ERROR, "
                f"CRITICAL.  Got: {value!r}"
            )
        return normalised

    @field_validator("app_env", mode="before")
    @classmethod
    def _validate_app_env(cls, value: str) -> str:
        """Ensure APP_ENV is one of the accepted values."""
        allowed = {"development", "production", "staging"}
        normalized = str(value).lower().strip()
        if normalized not in allowed:
            raise ValueError(
                f"APP_ENV must be one of {allowed!r}, got {value!r}."
            )
        return normalized

    @property
    def is_development(self) -> bool:
        """Return ``True`` when running in the development environment."""
        return self.app_env == "development"

    @property
    def cors_origins(self) -> list[str]:
        """Return the parsed CORS origin list.

        Splits :attr:`allowed_origins` on commas, strips surrounding whitespace
        from each entry, and filters out empty strings.

        Returns:
            A list of allowed origin strings.  Returns ``["*"]`` when
            :attr:`allowed_origins` is ``"*"`` or empty.

        Example::

            # .env: ALLOWED_ORIGINS=https://app.kisanmitra.in,https://web.kisanmitra.in
            settings.cors_origins
            # ['https://app.kisanmitra.in', 'https://web.kisanmitra.in']
        """
        if self.allowed_origins.strip() == "*":
            return ["*"]
        parsed = [o.strip() for o in self.allowed_origins.split(",") if o.strip()]
        return parsed if parsed else ["*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings singleton.

    Using :func:`functools.lru_cache` ensures that ``Settings`` (and the
    accompanying ``.env`` file parse) is executed exactly once per process,
    making repeated calls to ``get_settings()`` free.

    Returns:
        The application :class:`Settings` instance.

    Raises:
        pydantic.ValidationError: If any required environment variable is
            missing or fails validation.
    """
    return Settings()


#: Module-level convenience alias.  Import ``settings`` directly instead of
#: calling ``get_settings()`` every time.
settings: Settings = get_settings()
