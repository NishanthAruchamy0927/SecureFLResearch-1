"""LLM providers behind one interface (Stage 4): Google Gemini, Anthropic Claude or offline."""

from __future__ import annotations

from typing import Any

from ..config import Settings
from .base import LLMError, LLMProvider, LLMResponse, LLMUnavailable, ToolCall, Usage
from .offline import OFFLINE_MESSAGE, OfflineProvider


def build_provider(settings: Settings, *, client: Any = None,
                   http_client: Any = None) -> LLMProvider:
    """Offline unless AGENT_LLM_PROVIDER is gemini or anthropic; a missing key means offline."""
    if settings.llm_provider == "gemini":
        from .gemini_provider import GeminiProvider

        return GeminiProvider(settings.agent, settings.gemini_api_key, client=client,
                              http_client=http_client)
    if settings.llm_provider == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(settings.agent, settings.anthropic_api_key, client=client)
    return OfflineProvider()


__all__ = ["OFFLINE_MESSAGE", "LLMError", "LLMProvider", "LLMResponse", "LLMUnavailable",
           "OfflineProvider", "ToolCall", "Usage", "build_provider"]
