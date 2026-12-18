"""Independent FastAPI backend for the research agent (port 8100, localhost only).

The original project's backend (port 8000) is not touched. The Anthropic key is read only
here, on the server, and is never returned, logged or sent to a browser. Every error is a
structured ``{"error": {"type", "message", ...}}`` body without tracebacks.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import Body, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse as _StarletteJSON
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..agent import ResearchAgent, build_agent
from ..config import Settings, load_settings
from ..errors import AgentError
from ..llm.base import LLMError
from ..llm.redaction import install_log_redaction, redact, redact_obj

MAX_BODY_BYTES = 64 * 1024
STATUS_BY_CODE = {
    "invalid_request": 400, "invalid_arguments": 422, "patient_data_rejected": 422,
    "conversation_not_found": 404, "evidence_not_found": 404, "unknown_tool": 404, "conversation_busy": 409,
    "conversation_limit": 409, "too_many_conversations": 429, "access_denied": 403,
    "data_unavailable": 404, "data_invalid": 422, "index_mismatch": 409, "tool_timeout": 504,
    "request_too_large": 413, "not_found": 404, "method_not_allowed": 405,
}



class JSONResponse(_StarletteJSON):
    """JSON with an explicit charset: clients such as Windows PowerShell 5.1 otherwise
    decode the UTF-8 body as Latin-1 and show "Krum\u00e2\u0080\u0099s" for "Krum's"."""

    media_type = "application/json; charset=utf-8"


def error_body(code: str, message: str, **extra: Any) -> dict[str, Any]:
    err = {"type": code, "message": redact(message)[:1000]}
    err.update({k: v for k, v in extra.items() if v is not None})
    return {"error": err}


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Rejects request bodies over ``max_bytes`` (by header and by counting the stream)."""

    def __init__(self, app, max_bytes: int = MAX_BODY_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        try:
            declared = int(headers.get(b"content-length", b"0") or 0)
        except ValueError:
            declared = 0
        if declared > self.max_bytes:
            return await self._reject(send)
        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not started:
                await self._reject(send)

    async def _reject(self, send):
        body = json.dumps(error_body("request_too_large",
                                     f"Request body exceeds {self.max_bytes} bytes")).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=32000)
    conversation_id: str | None = Field(default=None, max_length=64,
                                        pattern=r"^[A-Za-z0-9_\-]{16,64}$")


class KnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "vector", "bm25"] = "hybrid"
    source_types: list[Literal["document", "release_table", "analysis_table"]] | None = None
    experiment: str | None = Field(default=None, max_length=40)
    path_prefix: Literal["research/", "reports/protocol_v2/"] | None = None


def create_app(settings: Settings | None = None, agent: ResearchAgent | None = None) -> FastAPI:
    install_log_redaction()
    settings = settings or (agent.settings if agent else load_settings())
    agent = agent or build_agent(settings)
    app = FastAPI(title="SecureFL Research Agent (healthcare extension)", version=__version__,
                  default_response_class=JSONResponse,
                  docs_url="/docs", redoc_url=None)
    app.state.agent = agent
    origins = [f"http://localhost:{settings.frontend_port}",
               f"http://127.0.0.1:{settings.frontend_port}"]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["content-type"])
    app.add_middleware(BodyLimitMiddleware, max_bytes=MAX_BODY_BYTES)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    # ------------------------------------------------------------------ errors
    @app.exception_handler(LLMError)
    async def llm_error(_: Request, exc: LLMError):
        headers = {"Retry-After": str(int(exc.retry_after))} if exc.retry_after else None
        return JSONResponse(error_body(exc.code, str(exc), retry_after=exc.retry_after,
                                       request_id=exc.request_id),
                            status_code=exc.http_status, headers=headers)

    @app.exception_handler(AgentError)
    async def agent_error(_: Request, exc: AgentError):
        return JSONResponse(error_body(exc.code, str(exc)),
                            status_code=STATUS_BY_CODE.get(exc.code, 500))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # never echo the submitted values back (they may contain the user's text)
        details = "; ".join(
            f"{'.'.join(str(p) for p in e.get('loc', ())[1:]) or 'body'}: {e.get('msg')}"
            for e in exc.errors()[:10])
        return JSONResponse(error_body("invalid_request", details or "Invalid request"),
                            status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse(error_body(code, str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        return JSONResponse(error_body("internal_error",
                                       f"{type(exc).__name__} while handling the request"),
                            status_code=500)

    # ------------------------------------------------------------------ health / status
    @app.get("/health")
    def health() -> dict[str, Any]:
        rag = agent.registry.services.get("rag")
        try:
            index_built = bool(rag and rag.store.path.exists())
        except Exception:  # noqa: BLE001
            index_built = False
        return {"status": "ok", "service": "securefl-agent", "version": __version__,
                "llm_mode": "online" if agent.provider.available() else "offline",
                "knowledge_index_built": index_built,
                "notice": "Research prototype on MNIST; not a clinical system."}

    @app.get("/provider/status")
    def provider_status(check: bool = Query(False, description=(
            "Also contact the provider (Models API, no tokens used)"))) -> dict[str, Any]:
        status = agent.status()
        if check:
            checker = getattr(agent.provider, "check", None)
            if checker is None or not agent.provider.available():
                status["connectivity"] = {"reachable": False, "reason": "offline"}
            else:
                try:
                    status["connectivity"] = checker()
                except LLMError as exc:
                    status["connectivity"] = {"reachable": False, "error": exc.code,
                                              "message": redact(str(exc))}
        return redact_obj(status)

    # ------------------------------------------------------------------ agent chat
    @app.post("/agent/chat")
    def chat(req: ChatRequest) -> dict[str, Any]:
        return agent.chat(req.message, req.conversation_id)

    # ------------------------------------------------------------------ conversations
    @app.post("/conversations", status_code=201)
    def new_conversation() -> dict[str, Any]:
        return agent.store.create().summary()

    @app.get("/conversations/{conversation_id}")
    def get_conversation(conversation_id: str) -> dict[str, Any]:
        conv = agent.store.get(conversation_id)
        return {**conv.summary(), "history": conv.turns}

    @app.get("/conversations/{conversation_id}/activity")
    def conversation_activity(conversation_id: str) -> dict[str, Any]:
        conv = agent.store.get(conversation_id)
        activity = [{"turn": i // 2 + 1, **a} for i, t in enumerate(conv.turns)
                    for a in t.get("tool_activity", [])]
        return {"conversation_id": conv.id, "tool_activity": activity,
                "usage": conv.usage.as_dict()}

    @app.get("/conversations/{conversation_id}/evidence")
    def conversation_evidence(conversation_id: str,
                              cite: Annotated[str, Query(min_length=2, max_length=300)]
                              ) -> dict[str, Any]:
        return agent.quote_evidence(conversation_id, cite)

    @app.post("/conversations/{conversation_id}/reset")
    def reset_conversation(conversation_id: str) -> dict[str, Any]:
        conv = agent.store.get(conversation_id)
        if not conv.lock.acquire(blocking=False):
            return JSONResponse(error_body("conversation_busy", "A request is running."), 409)
        try:
            conv.reset()
        finally:
            conv.lock.release()
        return conv.summary()

    @app.delete("/conversations/{conversation_id}", status_code=204)
    def delete_conversation(conversation_id: str) -> Response:
        agent.store.delete(conversation_id)
        return Response(status_code=204)

    # ------------------------------------------------------------------ tools (work offline)
    @app.get("/tools")
    def list_tools() -> dict[str, Any]:
        return {"tools": agent.registry.schemas(), "auto_executable": sorted(agent.auto_tools)}

    def _invoke(name: str, arguments: Any):
        result = agent.registry.invoke(name, arguments, actor="api",
                                       timeout_s=agent.cfg.tool_timeout_s)
        status = 200 if result.ok else STATUS_BY_CODE.get(result.error["type"], 500)
        return JSONResponse(json.loads(result.model_dump_json()), status_code=status)

    @app.post("/tools/{name}")
    def call_tool(name: str, arguments: Annotated[dict[str, Any], Body()] = None):  # noqa: RUF013
        arguments = arguments or {}
        return _invoke(name, arguments)

    @app.post("/knowledge/search")
    def knowledge_search(req: KnowledgeSearchRequest):
        return _invoke("search_knowledge_base", req.model_dump(exclude_none=True))

    return app
