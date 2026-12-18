"""RAG configuration (validated). Default file: healthcare_extension/config/rag.json."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..config import EXTENSION_ROOT

DEFAULT_CONFIG_PATH = EXTENSION_ROOT / "config" / "rag.json"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelFile(_Strict):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(gt=0)


class EmbeddingModelSpec(_Strict):
    provider: Literal["onnx-bge"]
    name: str = Field(pattern=r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+$")
    license: str
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    base_url: str = Field(pattern=r"^https://")
    files: dict[str, ModelFile]
    dimension: int = Field(gt=0)
    pooling: Literal["cls"]
    normalize: bool
    max_tokens: int = Field(gt=8, le=8192)
    query_instruction: str
    batch_size: int = Field(default=16, ge=1, le=256)

    @field_validator("files")
    @classmethod
    def _required_files(cls, files: dict[str, ModelFile]) -> dict[str, ModelFile]:
        for required in ("onnx/model.onnx", "tokenizer.json"):
            if required not in files:
                raise ValueError(f"model files must include {required}")
        for name in files:
            parts = name.split("/")
            if any(p in ("", ".", "..") for p in parts) or "\\" in name or ":" in name:
                raise ValueError(f"unsafe model file path {name!r}")
        return files

    def fingerprint(self) -> str:
        """Identity of everything that changes the vectors (not batch size)."""
        payload = self.model_dump(exclude={"batch_size", "license", "base_url"})
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


class ChunkingConfig(_Strict):
    chunk_size_chars: int = Field(ge=200, le=8000)
    chunk_overlap_chars: int = Field(ge=0, le=4000)
    min_chunk_chars: int = Field(ge=1, le=500)

    @model_validator(mode="after")
    def _overlap_smaller(self) -> ChunkingConfig:
        if self.chunk_overlap_chars >= self.chunk_size_chars:
            raise ValueError("chunk_overlap_chars must be smaller than chunk_size_chars")
        return self

    def fingerprint(self) -> str:
        from .chunking import CHUNKER_VERSION

        payload = {"version": CHUNKER_VERSION, **self.model_dump()}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


class RetrievalConfig(_Strict):
    default_top_k: int = Field(ge=1, le=50)
    max_top_k: int = Field(ge=1, le=50)
    candidates_per_retriever: int = Field(ge=5, le=500)
    rrf_k: int = Field(ge=1, le=1000)
    vector_weight: float = Field(ge=0, le=10)
    bm25_weight: float = Field(ge=0, le=10)
    min_similarity: float = Field(ge=-1, le=1)
    min_bm25_score: float = Field(ge=0)
    near_duplicate_similarity: float = Field(gt=0, le=1)
    max_results_per_source: int = Field(default=2, ge=1, le=50)
    identifier_match_bonus: float = Field(default=1.0, ge=0, le=10)


class RagConfig(_Strict):
    embedding_model: EmbeddingModelSpec
    chunking: ChunkingConfig
    retrieval: RetrievalConfig


def load_rag_config(path: Path | None = None) -> RagConfig:
    path = Path(path or DEFAULT_CONFIG_PATH)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw.pop("_comment", None)
    return RagConfig.model_validate(raw)
