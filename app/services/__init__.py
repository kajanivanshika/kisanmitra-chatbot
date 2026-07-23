"""
KisanMitra Chatbot Backend — Services Package.

Re-exports all service classes for convenient single-path imports::

    from app.services import ChatService
"""

from app.services.chat_service import ChatService

__all__ = ["ChatService"]
