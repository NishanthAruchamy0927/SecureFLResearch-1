"""The LLM-powered (Gemini or Claude) research agent (Stage 4): orchestration, evidence checks, memory."""

from __future__ import annotations

from ..config import Settings, load_settings
from ..llm import build_provider
from ..tools import build_registry
from .conversations import ConversationStore
from .orchestrator import ResearchAgent


def build_agent(settings: Settings | None = None, *, client=None,
                http_client=None) -> ResearchAgent:
    settings = settings or load_settings()
    registry = build_registry(settings)
    provider = build_provider(settings, client=client, http_client=http_client)
    return ResearchAgent(settings, registry, provider)


__all__ = ["ConversationStore", "ResearchAgent", "build_agent"]
