"""Document retrieval (lexical BM25, no embeddings) and literal log search.

Retrieval returns verbatim excerpts with file, heading and line range, so every
retrieved fact can be cited. It is a Stage 2 lexical baseline; embedding-based
retrieval is a later stage.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import Field, field_validator

from ..errors import DataUnavailable, InvalidRequest
from ..sandbox import LOG_FILES, ProjectSandbox
from .base import ToolContext, ToolInput
from .types import RunName, SearchText

_TOKEN = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_STOP = frozenset(
    ["a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was", "were", "with", "which", "what", "how", "why", "does", "do", "not", "no", "can"]
)
MAX_CHUNK_CHARS = 2000


def tokenize(text: str) -> list[str]:
    tokens = []
    for token in _TOKEN.findall(text.lower()):
        if token in _STOP:
            continue
        tokens.append(token)
        if "-" in token or "_" in token:
            tokens.extend(t for t in re.split(r"[-_]", token) if t and t not in _STOP)
    return tokens


@dataclass(frozen=True)
class Chunk:
    path: str
    heading: str
    line_start: int
    line_end: int
    text: str


def chunk_markdown(path: str, text: str) -> list[Chunk]:
    """Split by headings (outside code fences), then by paragraphs if a section is long."""
    lines = text.splitlines()
    sections: list[tuple[list[str], int, int]] = []
    stack: list[str] = []
    start, in_fence = 0, False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else _HEADING.match(line)
        if match and i > start:
            sections.append((list(stack), start, i - 1))
            start = i
        if match:
            level = len(match.group(1))
            stack = stack[: level - 1] + [match.group(2).strip()]
    sections.append((list(stack), start, len(lines) - 1))

    chunks = []
    for heads, s, e in sections:
        heading = " > ".join(heads) or "(document start)"
        block: list[str] = []
        block_start = s
        size = 0
        for j in range(s, e + 1):
            line = lines[j]
            if size + len(line) > MAX_CHUNK_CHARS and block and not line.strip():
                chunks.append(Chunk(path, heading, block_start + 1, j, "\n".join(block).strip()))
                block, size, block_start = [], 0, j + 1
                continue
            block.append(line)
            size += len(line) + 1
        if "\n".join(block).strip():
            chunks.append(Chunk(path, heading, block_start + 1, e + 1, "\n".join(block).strip()))
    return chunks


class LexicalIndex:
    """BM25 (k1=1.5, b=0.75) over document chunks; heading words count twice."""

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.docs = [Counter(tokenize(c.heading) * 2 + tokenize(c.text)) for c in chunks]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, top_k: int) -> list[tuple[float, Chunk]]:
        terms = tokenize(query)
        scored = []
        for doc, length, chunk in zip(self.docs, self.lengths, self.chunks, strict=True):
            score = 0.0
            for t in terms:
                tf = doc.get(t, 0)
                if tf:
                    score += self.idf[t] * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length / self.avg))
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda sc: (-sc[0], sc[1].path, sc[1].line_start))
        return scored[:top_k]


_INDEX_CACHE: dict[tuple, LexicalIndex] = {}


def document_index(sandbox: ProjectSandbox, paths: list[str]) -> LexicalIndex:
    texts = {p: sandbox.read_text(p) for p in paths}
    key = (str(sandbox.root), tuple((p, sandbox.sha256(p)) for p in paths))
    if key not in _INDEX_CACHE:
        if len(_INDEX_CACHE) > 8:
            _INDEX_CACHE.clear()
        chunks = [c for p in paths for c in chunk_markdown(p, texts[p])]
        _INDEX_CACHE[key] = LexicalIndex(chunks)
    return _INDEX_CACHE[key]


# ===================================================================== tool 6
class RetrieveInput(ToolInput):
    query: str = Field(min_length=2, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)
    documents: list[str] | None = Field(default=None, max_length=30,
                                        description="Restrict to these approved documents")

    @field_validator("query")
    @classmethod
    def _has_terms(cls, v: str) -> str:
        if not tokenize(v):
            raise ValueError("query has no searchable words")
        return v


def retrieve_research_documents(ctx: ToolContext, p: RetrieveInput) -> dict[str, Any]:
    available = ctx.sandbox.list_documents()
    if not available:
        raise DataUnavailable("No approved research documents were found")
    paths = available
    if p.documents is not None:
        unknown = [d for d in p.documents if d not in available]
        if unknown:
            raise InvalidRequest(f"Not approved or not present: {', '.join(unknown[:5])}. "
                                 f"Approved documents: {', '.join(available)}")
        paths = list(dict.fromkeys(p.documents))
    index = document_index(ctx.sandbox, paths)
    hits = index.search(p.query, p.top_k)
    if not hits:
        ctx.notes.append("No document section matched the query terms.")
    return {
        "query": p.query,
        "method": "lexical BM25 over heading-delimited sections (Stage 2 baseline; no embeddings)",
        "documents_searched": len(paths),
        "results": [
            {"rank": i + 1, "path": c.path, "heading": c.heading,
             "lines": [c.line_start, c.line_end], "citation": f"{c.path}#L{c.line_start}-L{c.line_end}",
             "score": round(score, 4), "excerpt": c.text[:1500],
             "excerpt_truncated": len(c.text) > 1500}
            for i, (score, c) in enumerate(hits)
        ],
        "kind": "retrieved verbatim text; not generated",
    }


# ===================================================================== tool 7
LogName = Literal["run_log", "campaign_console", "runs_not_completed", "reproducibility_check"]


class LogSearchInput(ToolInput):
    query: SearchText = Field(description="Literal text (not a regular expression)")
    logs: list[LogName] = Field(default_factory=lambda: list(LOG_FILES), min_length=1,
                                max_length=4)
    run: RunName | None = Field(default=None, description="Only lines that mention this run")
    case_sensitive: bool = False
    max_results: int = Field(default=50, ge=1, le=200)


def search_experiment_logs(ctx: ToolContext, p: LogSearchInput) -> dict[str, Any]:
    needle = p.query if p.case_sensitive else p.query.lower()
    matches, per_file, missing = [], {}, []
    total = 0
    for name in dict.fromkeys(p.logs):
        path = LOG_FILES[name]
        if not ctx.sandbox.exists(path):
            missing.append(path)
            continue
        count = 0
        lines = ctx.sandbox.read_text(path).splitlines()
        header = lines[0] if path.endswith(".csv") and lines else None
        for number, line in enumerate(lines, start=1):
            hay = line if p.case_sensitive else line.lower()
            if needle not in hay or (p.run and p.run not in line):
                continue
            count += 1
            total += 1
            if len(matches) < p.max_results:
                matches.append({"log": name, "file": path, "line": number,
                                "citation": f"{path}#L{number}", "text": line[:500],
                                **({"csv_header": header} if header and number > 1 else {})})
        per_file[path] = count
    if missing:
        ctx.warnings.append(f"Log file(s) not found: {', '.join(missing)}")
    if total > len(matches):
        ctx.warnings.append(f"{total - len(matches)} further matches not returned (max_results).")
    if len(missing) == len(set(p.logs)):
        raise DataUnavailable("None of the requested log files exist")
    return {"query": p.query, "match_type": "literal substring", "total_matches": total,
            "matches_per_file": per_file, "matches": matches}
