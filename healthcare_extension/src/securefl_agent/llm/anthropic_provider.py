"""Claude through the official Anthropic Python SDK.

* The client is built explicitly from the configured key (``AGENT_ANTHROPIC_AUTH=api_key``,
  the default), so a missing key always means offline mode. ``profile`` lets the SDK use
  an ``ant auth login`` profile instead.
* One non-streaming ``messages.create`` per agent round. The SDK's own retry (``max_retries``)
  is the only retry; this module never loops on errors.
* Thinking is left to the model's default (adaptive on current models); depth is set with
  ``output_config.effort``. The frozen system prompt and tool list are cached
  (top-level ``cache_control``).
* With ``AGENT_LLM_FALLBACKS`` on, requests use server-side refusal fallback
  (``fallbacks="default"``). The model that actually served the turn is always reported.
"""

from __future__ import annotations

import time
from typing import Any

import anthropic

from ..config import AgentConfig, Secret
from .base import (
    LLMAuthError,
    LLMBadRequest,
    LLMCreditsExhausted,
    LLMError,
    LLMModelNotFound,
    LLMNetworkError,
    LLMOverloaded,
    LLMPermissionDenied,
    LLMRateLimited,
    LLMRequestTooLarge,
    LLMResponse,
    LLMTimeout,
    LLMUnavailable,
    ToolCall,
    Usage,
)
from .redaction import redact, register_secret

FALLBACK_BETA = "server-side-fallback-2026-07-01"
_DROP_BEFORE_FALLBACK = {"thinking", "redacted_thinking", "tool_use", "server_tool_use"}


def _retry_after(exc: anthropic.APIStatusError) -> float | None:
    try:
        value = exc.response.headers.get("retry-after")
        return float(value) if value is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def _request_id(exc: Exception) -> str | None:
    rid = getattr(exc, "request_id", None)
    if rid:
        return str(rid)
    try:
        return exc.response.headers.get("request-id")  # type: ignore[attr-defined]
    except AttributeError:
        return None


def map_error(exc: Exception) -> LLMError:
    """Translate an SDK exception into the agent's error taxonomy (most specific first)."""
    rid = _request_id(exc)
    api_message = redact(getattr(exc, "message", "") or str(exc))[:300]
    if isinstance(exc, (anthropic.EnforcedSpendLimitReachedError,
                        anthropic.ContractSpendLimitReachedError,
                        anthropic.LinkedOrganizationSpendLimitReachedError,
                        anthropic.PaymentRequiredError)):
        return LLMCreditsExhausted(
            "Anthropic API credits or the organisation's spend limit are exhausted. Add credits "
            "or raise the limit in the Anthropic Console; this agent never purchases credits.",
            request_id=rid)
    if isinstance(exc, anthropic.AuthenticationError):
        return LLMAuthError("The Anthropic API rejected the credentials (401). Check "
                            "ANTHROPIC_API_KEY in healthcare_extension/.env.", request_id=rid)
    if isinstance(exc, anthropic.PermissionDeniedError):
        return LLMPermissionDenied(f"The API key is not permitted to do this (403): "
                                   f"{api_message}", request_id=rid)
    if isinstance(exc, anthropic.RateLimitError):
        retry = _retry_after(exc)
        hint = f" Retry after about {retry:g} s." if retry is not None else " Retry later."
        return LLMRateLimited("The Anthropic API rate limit was reached (429)." + hint,
                              retry_after=retry, request_id=rid)
    if isinstance(exc, anthropic.NotFoundError):
        return LLMModelNotFound("The configured model was not found or is not available to "
                                "this organisation (404). Check AGENT_LLM_MODEL.", request_id=rid)
    if isinstance(exc, anthropic.RequestTooLargeError):
        return LLMRequestTooLarge("The request to the Anthropic API was too large (413). Reset "
                                  "the conversation.", request_id=rid)
    if isinstance(exc, anthropic.BadRequestError):
        return LLMBadRequest(f"The Anthropic API rejected the request (400): {api_message}",
                             request_id=rid)
    if isinstance(exc, anthropic.InternalServerError):
        return LLMOverloaded("The Anthropic API is overloaded or had a server error "
                             f"({getattr(exc, 'status_code', '5xx')}). Retry later.",
                             retry_after=_retry_after(exc), request_id=rid)
    if isinstance(exc, anthropic.APIStatusError):
        if getattr(exc, "type", None) == "billing_error" or exc.status_code == 402:
            return LLMCreditsExhausted("Anthropic API billing problem (402): add credits in the "
                                       "Anthropic Console.", request_id=rid)
        return LLMError(f"Anthropic API error ({exc.status_code}): {api_message}",
                        request_id=rid)
    if isinstance(exc, anthropic.APITimeoutError):
        return LLMTimeout("The request to the Anthropic API timed out.")
    if isinstance(exc, anthropic.APIConnectionError):
        return LLMNetworkError("Could not reach the Anthropic API (network error).")
    return LLMError(f"Unexpected error from the Anthropic SDK: {type(exc).__name__}")


def _block_dict(block: Any) -> dict[str, Any]:
    return block.model_dump(mode="json", exclude_none=True)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, cfg: AgentConfig, api_key: Secret, *, client: Any = None):
        self.cfg = cfg
        self.model = cfg.model
        self._reason: str | None = None
        self._key_configured = bool(api_key)
        register_secret(api_key.get())
        if client is not None:
            self._client = client
        elif cfg.anthropic_auth == "api_key":
            if not api_key:
                self._client = None
                self._reason = ("ANTHROPIC_API_KEY is not set in healthcare_extension/.env "
                                "(or the environment); running offline.")
            else:
                self._client = anthropic.Anthropic(api_key=api_key.get(),
                                                   timeout=cfg.request_timeout_s,
                                                   max_retries=cfg.max_retries)
        else:
            try:
                self._client = anthropic.Anthropic(timeout=cfg.request_timeout_s,
                                                   max_retries=cfg.max_retries)
            except anthropic.AnthropicError as exc:
                self._client = None
                self._reason = f"No usable Anthropic credentials: {redact(exc)[:200]}"

    def available(self) -> bool:
        return self._client is not None

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "mode": "online" if self.available() else "offline",
            "model": self.model,
            "effort": self.cfg.effort,
            "max_output_tokens": self.cfg.max_output_tokens,
            "auth": self.cfg.anthropic_auth,
            "api_key_configured": self._key_configured,
            "server_side_fallbacks": self.cfg.fallbacks,
            "reason": self._reason,
        }

    def check(self) -> dict[str, Any]:
        """Cheap connectivity check (Models API, no tokens). Only on explicit request."""
        if not self.available():
            raise LLMUnavailable(self._reason or "Anthropic provider not configured")
        try:
            info = self._client.models.retrieve(self.model)
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise map_error(exc) from None
        return {"reachable": True, "model": getattr(info, "id", self.model),
                "display_name": getattr(info, "display_name", None)}

    def complete(self, *, system: str, messages: list[dict[str, Any]],
                 tools: list[dict[str, Any]], allow_tools: bool = True) -> LLMResponse:
        if not self.available():
            raise LLMUnavailable(self._reason or "Anthropic provider not configured")
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.cfg.max_output_tokens,
            "system": system,
            "messages": messages,
            "tools": tools,
            "cache_control": {"type": "ephemeral"},
        }
        if not allow_tools:
            # same tool list (stable cached prefix), but no further calls this round
            kwargs["tool_choice"] = {"type": "none"}
        if self.cfg.effort != "none":
            kwargs["output_config"] = {"effort": self.cfg.effort}
        started = time.perf_counter()
        try:
            if self.cfg.fallbacks:
                msg = self._client.beta.messages.create(betas=[FALLBACK_BETA],
                                                        fallbacks="default", **kwargs)
            else:
                msg = self._client.messages.create(**kwargs)
        except Exception as exc:  # noqa: BLE001 - every SDK error is mapped, never leaked
            raise map_error(exc) from None
        return self._convert(msg, time.perf_counter() - started)

    def _convert(self, msg: Any, seconds: float) -> LLMResponse:
        blocks = list(msg.content or [])
        last_fallback = max((i for i, b in enumerate(blocks) if b.type == "fallback"),
                            default=-1)
        content: list[dict[str, Any]] = []
        for i, block in enumerate(blocks):
            # after a mid-output fallback, blocks of the declined attempt before the final
            # fallback marker are not echoed back (the marker itself stays in place)
            if i < last_fallback and block.type in _DROP_BEFORE_FALLBACK:
                continue
            content.append(_block_dict(block))
        tool_calls = [ToolCall(b.id, b.name, b.input) for i, b in enumerate(blocks)
                      if b.type == "tool_use" and i > last_fallback]
        text = "\n\n".join(b.text for i, b in enumerate(blocks)
                           if b.type == "text" and i >= last_fallback and b.text)
        u = msg.usage
        usage = Usage(input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                      cache_creation_input_tokens=getattr(u, "cache_creation_input_tokens", 0)
                      or 0,
                      cache_read_input_tokens=getattr(u, "cache_read_input_tokens", 0) or 0)
        iterations = getattr(u, "iterations", None) or []
        fell_back = any(getattr(it, "type", None) == "fallback_message" for it in iterations)
        details = getattr(msg, "stop_details", None)
        category = getattr(details, "category", None) if msg.stop_reason == "refusal" else None
        return LLMResponse(
            content=content, text=text, tool_calls=tool_calls,
            stop_reason=msg.stop_reason or "unknown", usage=usage,
            requested_model=self.model, served_model=msg.model or self.model,
            fell_back=fell_back or (msg.model not in (None, self.model)),
            request_id=getattr(msg, "_request_id", None), refusal_category=category,
            extra={"seconds": round(seconds, 2)},
        )
