"""Provider-independent LLM interface and error taxonomy.

The agent talks to an :class:`LLMProvider`. A provider takes a system prompt, the message
history (Messages-API shaped dicts) and tool definitions, and returns an
:class:`LLMResponse`. Provider-specific errors are translated into :class:`LLMError`
subclasses with stable ``code`` values, so the agent and API never depend on one SDK.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from ..errors import AgentError


class LLMError(AgentError):
    code = "llm_error"
    http_status = 502

    def __init__(self, message: str, *, retry_after: float | None = None,
                 request_id: str | None = None):
        super().__init__(message)
        self.retry_after = retry_after
        self.request_id = request_id


class LLMUnavailable(LLMError):
    code, http_status = "llm_unavailable", 503


class LLMAuthError(LLMError):
    code, http_status = "llm_auth_error", 502


class LLMPermissionDenied(LLMError):
    code, http_status = "llm_permission_denied", 502


class LLMCreditsExhausted(LLMError):
    code, http_status = "llm_credits_exhausted", 402


class LLMRateLimited(LLMError):
    code, http_status = "llm_rate_limited", 429


class LLMTimeout(LLMError):
    code, http_status = "llm_timeout", 504


class LLMNetworkError(LLMError):
    code, http_status = "llm_network_error", 502


class LLMOverloaded(LLMError):
    code, http_status = "llm_overloaded", 503


class LLMBadRequest(LLMError):
    code, http_status = "llm_bad_request", 502


class LLMModelNotFound(LLMError):
    code, http_status = "llm_model_not_found", 502


class LLMRequestTooLarge(LLMError):
    code, http_status = "llm_request_too_large", 413


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: Any


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    @property
    def total(self) -> int:
        return (self.input_tokens + self.output_tokens + self.cache_creation_input_tokens
                + self.cache_read_input_tokens)

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_creation_input_tokens += other.cache_creation_input_tokens
        self.cache_read_input_tokens += other.cache_read_input_tokens

    def as_dict(self) -> dict[str, int]:
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "cache_creation_input_tokens": self.cache_creation_input_tokens,
                "cache_read_input_tokens": self.cache_read_input_tokens,
                "total_tokens": self.total}


@dataclass
class LLMResponse:
    content: list[dict[str, Any]]          # assistant blocks to append to history, unchanged
    text: str                              # concatenated text blocks (the visible answer)
    tool_calls: list[ToolCall]
    stop_reason: str
    usage: Usage
    requested_model: str
    served_model: str
    fell_back: bool = False
    request_id: str | None = None
    refusal_category: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    name: str
    model: str

    def available(self) -> bool: ...

    def status(self) -> dict[str, Any]: ...

    def complete(self, *, system: str, messages: list[dict[str, Any]],
                 tools: list[dict[str, Any]], allow_tools: bool = True) -> LLMResponse: ...
