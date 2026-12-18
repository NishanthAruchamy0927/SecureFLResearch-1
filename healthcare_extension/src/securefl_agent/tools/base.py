"""Tool contracts, the registry and the single, audited execution path."""

from __future__ import annotations

import contextvars
import json
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..audit import AuditLog
from ..data import ResearchData
from ..errors import AgentError
from ..sandbox import ProjectSandbox, record_sources

MAX_ARGUMENT_BYTES = 64 * 1024
# Worker threads for calls with a timeout. A timed-out (read-only) call is abandoned, not
# killed: Python cannot stop a thread, so its result is discarded when it finishes.
_TOOL_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="securefl-tool")


class ToolInput(BaseModel):
    """Base for tool arguments: unknown fields are rejected, strings are stripped."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class Source(BaseModel):
    path: str = Field(description="File in the original project, relative to its root")
    sha256: str = Field(description="SHA-256 of the exact bytes that were read")


class ToolResult(BaseModel):
    tool: str
    call_id: str
    ok: bool
    data: Any = None
    sources: list[Source] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    error: dict[str, str] | None = None


@dataclass
class ToolContext:
    sandbox: ProjectSandbox
    data: ResearchData
    services: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[ToolInput]
    func: Callable[[ToolContext, Any], Any]
    read_only: bool = True

    def schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
            "read_only": self.read_only,
        }


class ToolRegistry:
    def __init__(self, sandbox: ProjectSandbox, audit: AuditLog,
                 services: dict[str, Any] | None = None):
        self.sandbox = sandbox
        self.data = ResearchData(sandbox)
        self.audit = audit
        self.services = dict(services or {})
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if not spec.read_only:
            raise ValueError("Stage 2 allows read-only tools only")
        if spec.name in self._tools:
            raise ValueError(f"Tool {spec.name!r} already registered")
        self._tools[spec.name] = spec

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        return [spec.schema() for spec in self._tools.values()]

    def spec(self, name: str) -> ToolSpec | None:
        return self._tools.get(name) if isinstance(name, str) else None

    def invoke(self, name: str, arguments: Any = None, *, actor: str = "local",
               timeout_s: float | None = None) -> ToolResult:
        call_id = uuid.uuid4().hex
        started = time.perf_counter()
        arguments = {} if arguments is None else arguments
        spec = self._tools.get(name) if isinstance(name, str) else None
        result: ToolResult
        recorded: dict[str, str] = {}
        try:
            if spec is None:
                raise _CallError("unknown_tool", f"Unknown tool {str(name)[:80]!r}")
            if not isinstance(arguments, dict):
                raise _CallError("invalid_arguments", "Arguments must be a JSON object")
            try:
                size = len(json.dumps(arguments, default=str))
            except (TypeError, ValueError) as exc:
                raise _CallError("invalid_arguments", "Arguments are not JSON-serialisable") from exc
            if size > MAX_ARGUMENT_BYTES:
                raise _CallError("invalid_arguments", "Arguments exceed 64 KiB")
            try:
                params = spec.input_model.model_validate(arguments)
            except ValidationError as exc:
                details = "; ".join(
                    f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}"
                    for e in exc.errors()[:10]
                )
                raise _CallError("invalid_arguments", details) from exc
            context = ToolContext(self.sandbox, self.data, services=self.services)
            with record_sources() as recorder:
                if timeout_s is None:
                    data = spec.func(context, params)
                else:
                    # copy_context carries the source recorder into the worker thread
                    run = contextvars.copy_context().run
                    future = _TOOL_POOL.submit(run, spec.func, context, params)
                    try:
                        data = future.result(timeout=timeout_s)
                    except FutureTimeout as exc:
                        raise _CallError("tool_timeout",
                                         f"Tool did not finish within {timeout_s:g} s") from exc
                recorded = dict(recorder.files)
            result = ToolResult(
                tool=spec.name, call_id=call_id, ok=True, data=data,
                sources=[Source(path=p, sha256=h) for p, h in sorted(recorded.items())],
                warnings=list(dict.fromkeys(context.warnings)),
                notes=list(dict.fromkeys(context.notes)),
            )
        except _CallError as exc:
            result = ToolResult(tool=str(name)[:80], call_id=call_id, ok=False,
                                error={"type": exc.code, "message": str(exc)})
        except AgentError as exc:
            result = ToolResult(tool=str(name)[:80], call_id=call_id, ok=False,
                                error={"type": exc.code, "message": str(exc)})
        except Exception as exc:  # noqa: BLE001 - never leak a traceback to the caller
            result = ToolResult(
                tool=str(name)[:80], call_id=call_id, ok=False,
                error={"type": "internal_error",
                       "message": f"{type(exc).__name__} while running the tool"},
            )
        self.audit.record({
            "call_id": call_id,
            "actor": actor,
            "tool": str(name)[:80],
            "arguments": arguments if isinstance(arguments, dict) else repr(arguments),
            "ok": result.ok,
            "error_type": result.error["type"] if result.error else None,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            "sources": [s.path for s in result.sources],
        })
        return result


class _CallError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
