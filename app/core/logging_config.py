"""
KisanMitra Chatbot Backend — Logging Configuration.

Configures Python's standard :mod:`logging` framework for the entire
application.  All log records are written to ``stdout`` in a structured,
human-readable format suited for both local development and cloud log
aggregators.

Design decisions
----------------
- Uses Python's built-in :mod:`logging` — no external dependencies.
- A single root handler is registered so every ``getLogger(__name__)``
  call in any module automatically inherits the same format and level.
- API keys, user data, and PII are never logged.  The Gemini
  ``SecretStr`` key is kept inside :class:`~app.core.config.Settings`
  and is never passed to any log call.

Usage::

    # In any module:
    import logging
    logger = logging.getLogger(__name__)

    logger.info("Request received", extra={"conversation_id": cid})
    logger.error("Gemini call failed: %s", exc)

Functions
---------
:func:`setup_logging`
    Call once at application startup (inside :func:`~app.main.create_app`)
    to configure the root logger.

:func:`get_logger`
    Convenience wrapper around :func:`logging.getLogger` that returns a
    logger namespaced to the calling module.
"""

from __future__ import annotations

import logging
import sys
from typing import Final

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

_LOG_FORMAT: Final[str] = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)
"""Log record format.

Fields
------
asctime   – UTC timestamp (YYYY-MM-DD HH:MM:SS,mmm)
levelname – padded to 8 chars (DEBUG, INFO, WARNING, ERROR, CRITICAL)
name      – logger name, typically the module's ``__name__``
message   – the formatted log message
"""

_DATE_FORMAT: Final[str] = "%Y-%m-%d %H:%M:%S"
"""Timestamp format used by the log formatter."""


# ─────────────────────────────────────────────────────────────────────────────
# Public functions
# ─────────────────────────────────────────────────────────────────────────────


def setup_logging(level: int = logging.INFO) -> None:
    """Configure the root logger for the entire application.

    This function should be called **exactly once**, at application startup
    inside :func:`~app.main.create_app`, before any module-level loggers are
    used.  Calling it multiple times is harmless — subsequent calls are
    no-ops if a handler is already registered on the root logger.

    The handler writes to :data:`sys.stdout` so that log output is captured
    by process supervisors (e.g. systemd, Docker) without mixing with stderr.

    Args:
        level: The minimum logging level.  Defaults to :data:`logging.INFO`.
            Pass :data:`logging.DEBUG` in development for verbose output.

    Example::

        from app.core.logging_config import setup_logging
        setup_logging(level=logging.DEBUG)
    """
    root_logger = logging.getLogger()

    # Guard: do not add duplicate handlers if called more than once.
    if root_logger.handlers:
        return

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(
        logging.Formatter(fmt=_LOG_FORMAT, datefmt=_DATE_FORMAT)
    )

    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    # Suppress noisy third-party loggers that pollute output.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("google").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a :class:`logging.Logger` namespaced to ``name``.

    This is a thin wrapper around :func:`logging.getLogger` provided for
    consistency.  The idiomatic usage pattern is::

        import logging
        logger = logging.getLogger(__name__)

    or equivalently::

        from app.core.logging_config import get_logger
        logger = get_logger(__name__)

    Args:
        name: The logger name.  Use ``__name__`` to namespace the logger to
            the current module automatically.

    Returns:
        A :class:`logging.Logger` configured to inherit from the root logger
        set up by :func:`setup_logging`.
    """
    return logging.getLogger(name)
