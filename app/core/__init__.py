"""
KisanMitra Chatbot Backend — Core Package.

Exports the public surface of the core layer so that other layers can import
from a single, stable path::

    from app.core import settings, ConfigurationError, GeminiServiceError
    from app.core import verify_api_key, is_public_path
"""

from app.core.config import Settings, get_settings, settings
from app.core.exceptions import (
    ConfigurationError,
    GeminiServiceError,
    InvalidRequestError,
    KisanMitraBaseError,
)
from app.core.security import is_public_path, verify_api_key

__all__ = [
    # Config
    "Settings",
    "get_settings",
    "settings",
    # Exceptions
    "KisanMitraBaseError",
    "ConfigurationError",
    "GeminiServiceError",
    "InvalidRequestError",
    # Security
    "verify_api_key",
    "is_public_path",
]
