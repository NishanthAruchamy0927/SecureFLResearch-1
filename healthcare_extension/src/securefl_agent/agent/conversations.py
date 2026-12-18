"""In-memory, per-session conversation store.

* Conversation ids are random (``secrets.token_urlsafe``); a conversation is reachable
  only by its id, so sessions are isolated from each other.
* Nothing is written to disk: message text exists only in this process and disappears on
  reset, delete, idle expiry or restart. Logs carry only token counts and tool names.
* History is append-only. Turns are committed only when complete, so an interrupted turn
  never leaves a dangling tool call. Claude's earlier reasoning blocks are kept unchanged,
  which current models require; when a conversation reaches its limits the user resets it
  instead of the history being silently trimmed.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from ..errors import AgentError
from ..llm.base import Usage
from .evidence import CitationLedger

_ID = re.compile(r"^[A-Za-z0-9_\-]{16,64}$")


class ConversationNotFound(AgentError):
    code = "conversation_not_found"


class ConversationBusy(AgentError):
    code = "conversation_busy"


class ConversationLimit(AgentError):
    code = "conversation_limit"


class TooManyConversations(AgentError):
    code = "too_many_conversations"


@dataclass
class Conversation:
    id: str
    created: float
    last_active: float
    messages: list[dict[str, Any]] = field(default_factory=list)   # API history
    turns: list[dict[str, Any]] = field(default_factory=list)      # display records
    usage: Usage = field(default_factory=Usage)
    ledger: CitationLedger = field(default_factory=CitationLedger)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def log_id(self) -> str:
        """Non-reversible id for logs: the real id is a bearer capability."""
        return hashlib.sha256(self.id.encode()).hexdigest()[:12]

    def reset(self) -> None:
        self.messages.clear()
        self.turns.clear()
        self.usage = Usage()
        self.ledger = CitationLedger()

    def summary(self) -> dict[str, Any]:
        return {"conversation_id": self.id, "turns": len(self.turns) // 2,
                "created_unix": round(self.created), "last_active_unix": round(self.last_active),
                "usage": self.usage.as_dict(), "evidence": self.ledger.summary()}


class ConversationStore:
    def __init__(self, *, max_conversations: int = 100, ttl_min: int = 120):
        self.max_conversations = max_conversations
        self.ttl_s = ttl_min * 60
        self._items: dict[str, Conversation] = {}
        self._lock = threading.Lock()

    def _purge(self, now: float) -> None:
        for cid in [c.id for c in self._items.values()
                    if now - c.last_active > self.ttl_s and not c.lock.locked()]:
            del self._items[cid]

    def create(self) -> Conversation:
        now = time.time()
        with self._lock:
            self._purge(now)
            if len(self._items) >= self.max_conversations:
                raise TooManyConversations("Too many open conversations; delete or reset one.")
            conv = Conversation(id=secrets.token_urlsafe(24), created=now, last_active=now)
            self._items[conv.id] = conv
            return conv

    def get(self, cid: str) -> Conversation:
        if not isinstance(cid, str) or not _ID.fullmatch(cid):
            raise ConversationNotFound("Unknown conversation id")
        with self._lock:
            self._purge(time.time())
            conv = self._items.get(cid)
        if conv is None:
            raise ConversationNotFound("Unknown or expired conversation id")
        return conv

    def delete(self, cid: str) -> None:
        conv = self.get(cid)
        with self._lock:
            self._items.pop(conv.id, None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
