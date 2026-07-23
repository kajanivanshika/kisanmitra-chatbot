"""
KisanMitra Chatbot Backend — API Package.

Re-exports the chat router for registration in :mod:`app.main`.
"""

from app.api.routes.chat import router as chat_router

__all__ = ["chat_router"]
