"""A scripted, in-process stand-in for the Gemini ``generateContent`` REST API.

The REAL ``google-genai`` SDK client is used; only its HTTP client is replaced by an
``httpx2.Client`` over ``httpx2.MockTransport`` (passed through ``HttpOptions.httpx_client``).
Request building, response parsing and the SDK's typed errors are exercised as in
production, without network access or cost.
"""

from __future__ import annotations

import base64
import itertools
import json
from typing import Any

import httpx2

_ids = itertools.count(1)


def text(t: str, *, thought: bool = False, signature: bytes | None = None) -> dict:
    part: dict[str, Any] = {"text": t}
    if thought:
        part["thought"] = True
    if signature is not None:
        part["thoughtSignature"] = base64.b64encode(signature).decode()
    return part


def call(name: str, args: dict, *, id_: str | None = None,
         signature: bytes | None = None) -> dict:
    part: dict[str, Any] = {"functionCall": {"name": name, "args": args}}
    if id_:
        part["functionCall"]["id"] = id_
    if signature is not None:
        part["thoughtSignature"] = base64.b64encode(signature).decode()
    return part


def reply(*parts: dict, finish: str = "STOP", usage: dict | None = None,
          model: str = "gemini-test-model") -> dict:
    return {
        "candidates": [{"content": {"role": "model", "parts": list(parts)},
                        "finishReason": finish, "index": 0}],
        "usageMetadata": usage or {"promptTokenCount": 100, "candidatesTokenCount": 20,
                                   "totalTokenCount": 120},
        "modelVersion": model,
        "responseId": f"resp_{next(_ids):04d}",
    }


def error(code: int, status: str, message: str, details: list | None = None) -> tuple:
    return ("error", code, {"error": {"code": code, "message": message, "status": status,
                                      "details": details or []}})


class FakeGemini:
    """Queue of scripted replies; every request body is recorded in ``requests``."""

    def __init__(self, *replies: Any):
        self.replies = list(replies)
        self.requests: list[dict] = []
        self.headers: list[dict] = []
        self.urls: list[str] = []

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.urls.append(str(request.url))
        self.headers.append(dict(request.headers))
        body = json.loads(request.content or b"{}")
        self.requests.append(body)
        if not self.replies:
            return httpx2.Response(500, json={"error": {"code": 500, "message": "script empty",
                                                        "status": "INTERNAL"}})
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, tuple) and item[0] == "error":
            return httpx2.Response(item[1], json=item[2])
        return httpx2.Response(200, json=item)

    def http_client(self) -> httpx2.Client:
        return httpx2.Client(transport=httpx2.MockTransport(self._handle))
