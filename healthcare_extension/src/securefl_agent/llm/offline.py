"""Offline mode: no LLM. Never produces an answer, so nothing can pass as Claude's."""

from __future__ import annotations

from typing import Any

from .base import LLMResponse, LLMUnavailable

OFFLINE_MESSAGE = (
    "Conversational LLM reasoning is unavailable: the agent is running in offline mode "
    "(AGENT_LLM_PROVIDER=offline, or no API key configured). The 12 research tools and the "
    "knowledge search still work through /tools and /knowledge/search."
)


class OfflineProvider:
    name = "offline"
    model = "none"

    def __init__(self, reason: str | None = None):
        self.reason = reason or "AGENT_LLM_PROVIDER=offline"

    def available(self) -> bool:
        return False

    def status(self) -> dict[str, Any]:
        return {"provider": self.name, "mode": "offline", "model": None,
                "api_key_configured": False, "reason": self.reason}

    def complete(self, *, system: str, messages: list[dict[str, Any]],
                 tools: list[dict[str, Any]], allow_tools: bool = True) -> LLMResponse:
        raise LLMUnavailable(OFFLINE_MESSAGE)
