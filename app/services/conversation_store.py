"""
KisanMitra Chatbot Backend — In-Memory Conversation Store.

Provides lightweight, in-process conversation history for the chatbot.
No external storage (Redis, database) is used — all history lives in a
Python dict in the same process and is lost when the server restarts.

Design
------
Each conversation is identified by a UUID string (:data:`ConversationId`).
History is stored as a :class:`collections.deque` of
:class:`HistoryEntry` dicts, capped at :data:`MAX_EXCHANGES` question–answer
pairs (i.e. at most ``2 × MAX_EXCHANGES`` individual messages).

Thread safety
-------------
The store uses a :class:`threading.Lock` around all mutating operations.
Although FastAPI is async, :class:`~app.services.chat_service.ChatService`
calls Gemini via :func:`asyncio.to_thread`, which runs code on a real OS
thread.  The lock ensures that concurrent requests cannot corrupt the
``deque`` state.

Singleton
---------
A module-level singleton instance :data:`conversation_store` is exported so
that all parts of the application share one store.  Import it directly::

    from app.services.conversation_store import conversation_store

Classes / Types
---------------
:class:`HistoryEntry`
    A typed dict representing a single turn (user or assistant).
:class:`ConversationStore`
    The main store class.  Provides :meth:`get_or_create` and
    :meth:`append`.

Constants
---------
:data:`MAX_EXCHANGES`
    Maximum number of Q–A pairs retained per conversation (default: 5).
"""

from __future__ import annotations

import threading
import uuid
from collections import deque
from typing import TypedDict

# ─────────────────────────────────────────────────────────────────────────────
# Types
# ─────────────────────────────────────────────────────────────────────────────

#: Type alias for a conversation identifier (UUID string).
ConversationId = str

MAX_EXCHANGES: int = 5
"""Maximum question–answer pairs stored per conversation.

When this limit is reached the oldest pair is automatically discarded
(FIFO — first in, first out) by the underlying :class:`~collections.deque`.
"""


class HistoryEntry(TypedDict):
    """A single turn in the conversation history.

    Attributes:
        role: Either ``"user"`` (the farmer) or ``"assistant"``
            (KisanMitra AI).
        content: The text of the turn.
    """

    role: str
    content: str


# ─────────────────────────────────────────────────────────────────────────────
# ConversationStore
# ─────────────────────────────────────────────────────────────────────────────


class ConversationStore:
    """Thread-safe, in-memory store for per-conversation chat history.

    Each conversation is identified by a UUID string.  History is capped at
    :data:`MAX_EXCHANGES` Q–A pairs to prevent unbounded memory growth and
    to keep Gemini prompts a manageable size.

    Attributes:
        _store: Maps :data:`ConversationId` to a fixed-capacity
            :class:`~collections.deque` of :class:`HistoryEntry` objects.
        _lock: Guards all read-modify-write operations on :attr:`_store`.

    Example::

        store = ConversationStore()

        # First message — no conversation_id yet
        cid, history = store.get_or_create(None)
        # history == []

        # After Gemini responds, persist the exchange
        store.append(cid, question="How to treat blight?", answer="Use copper...")

        # Second message — reuse the same conversation
        cid, history = store.get_or_create(cid)
        # history == [{"role": "user", "content": "How to treat blight?"},
        #             {"role": "assistant", "content": "Use copper..."}]
    """

    def __init__(self) -> None:
        """Initialise an empty conversation store."""
        # Each value is a deque of HistoryEntry.  maxlen is set to
        # 2 × MAX_EXCHANGES because each exchange adds TWO entries
        # (one user, one assistant).
        self._store: dict[ConversationId, deque[HistoryEntry]] = {}
        self._lock = threading.Lock()

    def get_or_create(
        self, conversation_id: ConversationId | None
    ) -> tuple[ConversationId, list[HistoryEntry]]:
        """Retrieve an existing conversation or create a new one.

        If ``conversation_id`` is ``None`` or unknown, a new UUID is
        generated and an empty history list is returned.  If the ID is
        known, the existing history is returned as a plain list (a snapshot
        copy so the caller sees a stable view even under concurrent writes).

        Args:
            conversation_id: The client-supplied conversation ID, or ``None``
                if this is the first message in a new conversation.

        Returns:
            A tuple ``(conversation_id, history)`` where:

            - ``conversation_id`` is always a non-empty string.
            - ``history`` is a list of :class:`HistoryEntry` dicts ordered
              oldest-first.  The list may be empty for a new conversation.
        """
        if not conversation_id:
            conversation_id = str(uuid.uuid4())

        with self._lock:
            history_deque = self._store.get(conversation_id)
            history_snapshot = list(history_deque) if history_deque else []

        return conversation_id, history_snapshot

    def append(
        self,
        conversation_id: ConversationId,
        question: str,
        answer: str,
    ) -> None:
        """Append a completed Q–A exchange to the conversation history.

        Both the user turn and the assistant turn are added atomically.
        If the deque is full (has reached ``2 × MAX_EXCHANGES`` entries),
        the oldest pair is automatically discarded.

        Args:
            conversation_id: The identifier of the conversation to update.
                Must have been obtained from a prior call to
                :meth:`get_or_create`.
            question: The farmer's question (the user turn).
            answer: KisanMitra AI's response (the assistant turn).
        """
        with self._lock:
            if conversation_id not in self._store:
                self._store[conversation_id] = deque(
                    maxlen=MAX_EXCHANGES * 2  # 2 entries per exchange
                )
            self._store[conversation_id].append(
                HistoryEntry(role="user", content=question)
            )
            self._store[conversation_id].append(
                HistoryEntry(role="assistant", content=answer)
            )

    def size(self, conversation_id: ConversationId) -> int:
        """Return the number of individual turns (messages) stored for a conversation.

        Useful for debugging and unit tests.

        Args:
            conversation_id: The conversation to inspect.

        Returns:
            The number of :class:`HistoryEntry` objects stored, or ``0`` if
            the conversation does not exist.
        """
        with self._lock:
            deq = self._store.get(conversation_id)
            return len(deq) if deq else 0

    def clear(self, conversation_id: ConversationId) -> None:
        """Remove all history for a specific conversation.

        Args:
            conversation_id: The conversation to clear.  No-op if the
                conversation does not exist.
        """
        with self._lock:
            self._store.pop(conversation_id, None)


# ─────────────────────────────────────────────────────────────────────────────
# Module-level singleton
# ─────────────────────────────────────────────────────────────────────────────

#: Application-wide singleton.  Import this directly instead of instantiating
#: :class:`ConversationStore` in individual modules.
conversation_store: ConversationStore = ConversationStore()
