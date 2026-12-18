"""Google Gemini through the official ``google-genai`` SDK.

* The client is built explicitly from ``GEMINI_API_KEY``; a missing key or model means
  offline mode. The model comes from ``GEMINI_MODEL`` (or ``AGENT_LLM_MODEL``); there is no
  built-in default, so the model is always the one you chose.
* History is kept in the agent's neutral (Messages-style) format. Each Gemini reply is
  stored verbatim as serialized ``Part`` objects inside one ``gemini_content`` block, so
  thought signatures that Gemini requires for multi-step function calling are sent back
  unchanged. Tool results are converted to ``function_response`` parts.
* One ``generate_content`` call per agent round; the SDK's retry options (bounded by
  ``AGENT_LLM_MAX_RETRIES``) are the only retry.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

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

BLOCK = "gemini_content"
# The Gemini API surface that documents function calling with thought signatures.
API_VERSION = "v1beta"
_REFUSAL_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION",
                    "IMAGE_SAFETY", "MODEL_ARMOR"}


def _retry_delay(exc: genai_errors.APIError) -> float | None:
    """Seconds from a ``google.rpc.RetryInfo`` detail such as ``{"retryDelay": "17s"}``."""
    body = exc.details if isinstance(exc.details, dict) else {}
    error = body.get("error", body)
    for detail in error.get("details", []) if isinstance(error, dict) else []:
        delay = detail.get("retryDelay") if isinstance(detail, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                return None
    return None


def map_error(exc: Exception) -> LLMError:
    """Translate a google-genai / HTTP exception into the agent's error taxonomy."""
    if isinstance(exc, genai_errors.APIError):
        code = exc.code or 0
        status = (exc.status or "").upper()
        message = redact(exc.message or "")[:300]
        blob = json.dumps(exc.details, default=str) if exc.details else ""
        lowered = (message + " " + blob).lower()
        if "api_key_invalid" in lowered or "api key not valid" in lowered or code == 401:
            return LLMAuthError("The Gemini API rejected the key. Check GEMINI_API_KEY in "
                                "healthcare_extension/.env.")
        if code == 403 or status == "PERMISSION_DENIED":
            return LLMPermissionDenied(f"The Gemini API key is not permitted to do this (403): "
                                       f"{message}")
        if code == 404 or status == "NOT_FOUND":
            return LLMModelNotFound("The configured Gemini model was not found or is not "
                                    "available to this key (404). Check GEMINI_MODEL.")
        if code == 429 or status == "RESOURCE_EXHAUSTED":
            if "quota" in lowered or "billing" in lowered or "credit" in lowered:
                return LLMCreditsExhausted(
                    "The Gemini API quota or billing limit is exhausted (429). Check the plan "
                    "and billing for this key in Google AI Studio; this agent never purchases "
                    "credits or raises limits.", retry_after=_retry_delay(exc))
            retry = _retry_delay(exc)
            hint = f" Retry after about {retry:g} s." if retry is not None else " Retry later."
            return LLMRateLimited("The Gemini API rate limit was reached (429)." + hint,
                                  retry_after=retry)
        if code == 413:
            return LLMRequestTooLarge("The request to the Gemini API was too large (413). "
                                      "Reset the conversation.")
        if 400 <= code < 500:
            return LLMBadRequest(f"The Gemini API rejected the request ({code}): {message}")
        if code >= 500:
            return LLMOverloaded(f"The Gemini API is overloaded or had a server error ({code}). "
                                 "Retry later.", retry_after=_retry_delay(exc))
        return LLMError(f"Gemini API error ({code}): {message}")
    name = type(exc).__name__
    if "Timeout" in name:
        return LLMTimeout("The request to the Gemini API timed out.")
    if any(k in name for k in ("Connect", "Network", "Transport", "Protocol", "Read",
                               "Write", "Remote")):
        return LLMNetworkError("Could not reach the Gemini API (network error).")
    return LLMError(f"Unexpected error from the Gemini SDK: {name}")


def _tool_declarations(tools: list[dict[str, Any]]) -> list[types.Tool]:
    if not tools:
        return []
    return [types.Tool(function_declarations=[
        types.FunctionDeclaration(name=t["name"], description=t["description"],
                                  parameters_json_schema=t["input_schema"])
        for t in tools])]


def to_contents(messages: list[dict[str, Any]]) -> list[types.Content]:
    """Convert the agent's neutral history to Gemini ``Content`` objects."""
    calls: dict[str, dict[str, Any]] = {}
    contents: list[types.Content] = []
    for msg in messages:
        blocks = msg["content"]
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        if msg["role"] == "assistant":
            parts: list[types.Part] = []
            for block in blocks:
                if block.get("type") == BLOCK:
                    parts.extend(types.Part.model_validate_json(p) for p in block["parts"])
                    calls.update(block.get("calls", {}))
                elif block.get("type") == "text" and block.get("text"):
                    parts.append(types.Part(text=block["text"]))
            if parts:
                contents.append(types.Content(role="model", parts=parts))
            continue
        parts, texts = [], []
        for block in blocks:
            kind = block.get("type")
            if kind == "text" and block.get("text"):
                texts.append(types.Part(text=block["text"]))
            elif kind == "tool_result":
                call = calls.get(block["tool_use_id"], {})
                key = "error" if block.get("is_error") else "result"
                parts.append(types.Part(function_response=types.FunctionResponse(
                    id=call.get("gemini_id"), name=call.get("name", "unknown_tool"),
                    response={key: block.get("content", "")})))
        parts.extend(texts)
        if parts:
            contents.append(types.Content(role="user", parts=parts))
    return contents


class GeminiProvider:
    name = "gemini"

    def __init__(self, cfg: AgentConfig, api_key: Secret, *, client: Any = None,
                 http_client: Any = None):
        self.cfg = cfg
        self.model = cfg.model
        self._reason: str | None = None
        self._key_configured = bool(api_key)
        register_secret(api_key.get())
        if client is not None:
            self._client = client
        elif not api_key:
            self._client = None
            self._reason = ("GEMINI_API_KEY is not set in healthcare_extension/.env (or the "
                            "environment); running offline.")
        elif not self.model:
            self._client = None
            self._reason = "GEMINI_MODEL is not set in healthcare_extension/.env; running offline."
        else:
            options = types.HttpOptions(
                api_version=API_VERSION,
                timeout=int(cfg.request_timeout_s * 1000),
                retry_options=types.HttpRetryOptions(
                    attempts=cfg.max_retries + 1, http_status_codes=[429, 500, 502, 503, 504]),
                httpx_client=http_client)
            self._client = genai.Client(api_key=api_key.get(), http_options=options)

    def available(self) -> bool:
        return self._client is not None

    def status(self) -> dict[str, Any]:
        return {"provider": self.name, "mode": "online" if self.available() else "offline",
                "model": self.model or None, "max_output_tokens": self.cfg.max_output_tokens,
                "api_key_configured": self._key_configured, "reason": self._reason}

    def check(self) -> dict[str, Any]:
        """Cheap connectivity check (model metadata, no tokens). Only on explicit request."""
        if not self.available():
            raise LLMUnavailable(self._reason or "Gemini provider not configured")
        try:
            info = self._client.models.get(model=self.model)
        except Exception as exc:  # noqa: BLE001 - mapped below
            raise map_error(exc) from None
        return {"reachable": True, "model": getattr(info, "name", self.model),
                "display_name": getattr(info, "display_name", None)}

    def complete(self, *, system: str, messages: list[dict[str, Any]],
                 tools: list[dict[str, Any]], allow_tools: bool = True) -> LLMResponse:
        if not self.available():
            raise LLMUnavailable(self._reason or "Gemini provider not configured")
        config = types.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=self.cfg.max_output_tokens,
            tools=_tool_declarations(tools) or None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(
                mode="AUTO" if allow_tools else "NONE")) if tools else None,
        )
        started = time.perf_counter()
        try:
            resp = self._client.models.generate_content(
                model=self.model, contents=to_contents(messages), config=config)
        except Exception as exc:  # noqa: BLE001 - every SDK error is mapped, never leaked
            raise map_error(exc) from None
        return self._convert(resp, time.perf_counter() - started)

    def _convert(self, resp: Any, seconds: float) -> LLMResponse:
        u = getattr(resp, "usage_metadata", None)
        cached = (getattr(u, "cached_content_token_count", 0) or 0) if u else 0
        usage = Usage(
            input_tokens=max(((getattr(u, "prompt_token_count", 0) or 0) - cached), 0) if u else 0,
            output_tokens=((getattr(u, "candidates_token_count", 0) or 0)
                           + (getattr(u, "thoughts_token_count", 0) or 0)) if u else 0,
            cache_read_input_tokens=cached)
        served = getattr(resp, "model_version", None) or self.model
        rid = getattr(resp, "response_id", None)
        candidates = getattr(resp, "candidates", None) or []
        if not candidates:
            feedback = getattr(resp, "prompt_feedback", None)
            reason = getattr(getattr(feedback, "block_reason", None), "value", None)
            return LLMResponse(content=[], text="", tool_calls=[], stop_reason="refusal",
                               usage=usage, requested_model=self.model, served_model=served,
                               request_id=rid, refusal_category=reason or "blocked",
                               extra={"seconds": round(seconds, 2)})
        cand = candidates[0]
        parts = list(getattr(getattr(cand, "content", None), "parts", None) or [])
        finish = getattr(getattr(cand, "finish_reason", None), "value", None) or "STOP"
        tool_calls, calls = [], {}
        for part in parts:
            fc = getattr(part, "function_call", None)
            if fc is not None and fc.name:
                our_id = f"gcall_{uuid.uuid4().hex[:16]}"
                calls[our_id] = {"name": fc.name, "gemini_id": fc.id}
                tool_calls.append(ToolCall(our_id, fc.name, dict(fc.args or {})))
        text = "\n\n".join(p.text for p in parts
                           if getattr(p, "text", None) and not getattr(p, "thought", False))
        content = [{"type": BLOCK, "parts": [p.model_dump_json(exclude_none=True)
                                             for p in parts], "calls": calls}] if parts else []
        if finish in _REFUSAL_REASONS:
            stop, category = "refusal", finish
        elif finish == "MAX_TOKENS":
            stop, category = "max_tokens", None
        elif tool_calls:
            stop, category = "tool_use", None
        else:
            stop, category = ("end_turn" if finish == "STOP" else finish.lower()), None
        return LLMResponse(content=content, text=text, tool_calls=tool_calls, stop_reason=stop,
                           usage=usage, requested_model=self.model, served_model=served,
                           request_id=rid, refusal_category=category,
                           extra={"seconds": round(seconds, 2), "finish_reason": finish})
