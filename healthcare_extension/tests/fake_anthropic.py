"""A scripted, in-process stand-in for the Anthropic Messages API.

The REAL ``anthropic`` SDK client is used; only its HTTP transport is replaced by
``httpx2.MockTransport``. So request building, response parsing and the SDK's typed
errors are exercised exactly as in production, without network access or cost.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2

_ids = itertools.count(1)


def text(t: str) -> dict:
    return {"type": "text", "text": t}


def tool_use(name: str, input_: dict, id_: str | None = None) -> dict:
    return {"type": "tool_use", "id": id_ or f"toolu_{next(_ids):04d}", "name": name,
            "input": input_}


def thinking(signature: str = "sig") -> dict:
    return {"type": "thinking", "thinking": "", "signature": signature}


def message(*content: dict, stop_reason: str | None = None, model: str = "claude-opus-5-5",
            usage: dict | None = None, **extra: Any) -> dict:
    if stop_reason is None:
        stop_reason = "tool_use" if any(c["type"] == "tool_use" for c in content) else "end_turn"
    return {"id": f"msg_{next(_ids):04d}", "type": "message", "role": "assistant",
            "model": model, "content": list(content), "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": usage or {"input_tokens": 1200, "output_tokens": 80,
                               "cache_creation_input_tokens": 0,
                               "cache_read_input_tokens": 1000},
            **extra}


def error(status: int, type_: str, msg: str = "error", headers: dict | None = None,
          details: dict | None = None) -> tuple[int, dict, dict]:
    body: dict[str, Any] = {"type": "error", "error": {"type": type_, "message": msg},
                            "request_id": "req_test"}
    if details:
        body["error"]["details"] = details
    return status, body, headers or {}


class FakeAnthropic:
    """Queue of responses; every request body is recorded in ``requests``."""

    def __init__(self, *responses: Any):
        self.queue: list[Any] = list(responses)
        self.requests: list[dict] = []
        self.headers: list[dict] = []

    def push(self, *responses: Any) -> None:
        self.queue.extend(responses)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content or b"{}")
        self.requests.append({"path": request.url.path, "body": body})
        self.headers.append(dict(request.headers))
        if not self.queue:
            raise AssertionError(f"unexpected extra API request to {request.url.path}")
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(body)
        if isinstance(item, tuple):
            status, payload, headers = item
        else:
            status, payload, headers = 200, item, {}
        return httpx2.Response(status, json=payload,
                               headers={"request-id": "req_test", **headers})

    def client(self, api_key: str = "sk-ant-test-0000000000000000", **kw: Any):
        http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self._handle))
        return anthropic.Anthropic(api_key=api_key, http_client=http,
                                   max_retries=kw.pop("max_retries", 0), **kw)


Responder = Callable[[dict], Any]
