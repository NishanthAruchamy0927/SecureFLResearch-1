"""Tool 12: hybrid search over the local RAG index (read-only; never builds the index)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from ..errors import DataUnavailable
from .base import ToolContext, ToolInput
from .types import Experiment


class KnowledgeSearchInput(ToolInput):
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "vector", "bm25"] = "hybrid"
    source_types: list[Literal["document", "release_table", "analysis_table"]] | None = Field(
        default=None, max_length=3)
    experiment: Experiment | None = None
    path_prefix: Literal["research/", "reports/protocol_v2/"] | None = None
    allow_lexical_fallback: bool = False


def search_knowledge_base(ctx: ToolContext, p: KnowledgeSearchInput) -> dict[str, Any]:
    engine = ctx.services.get("rag")
    if engine is None:
        raise DataUnavailable("The RAG knowledge engine is not configured for this registry")
    filters = {k: v for k, v in {"source_types": p.source_types, "experiment": p.experiment,
                                 "path_prefix": p.path_prefix}.items() if v is not None}
    response = engine.search({"query": p.query, "top_k": p.top_k, "mode": p.mode,
                              "filters": filters,
                              "allow_lexical_fallback": p.allow_lexical_fallback})
    ctx.warnings.extend(response["warnings"])
    if not response["evidence_found"]:
        ctx.notes.append(response["message"])
    return response
