"""Heading-aware Markdown chunking and row-level CSV chunking.

Invariants (tested):
* a chunk's ``text`` is exactly ``"\\n".join(lines[line_start-1:line_end])`` of the source
  (``str.splitlines`` lines, 1-based inclusive), so its citation can be verified byte for byte;
* Markdown chunks never cross a heading boundary and never split a line;
* consecutive chunks of one section overlap by about ``chunk_overlap_chars`` (whole lines);
* chunk identifiers are deterministic: same file content + configuration -> same IDs.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field

from ..errors import DataInvalid
from .config import ChunkingConfig
from .sources import TABLE_DESCRIPTIONS, SourceFile

CHUNKER_VERSION = "3"  # 2: "file | section" embed prefix, H1 dropped; 3: skip heading-only chunks
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING_LINE = re.compile(r"^\s{0,3}#{1,6}\s")
_WORD = re.compile(r"[A-Za-z0-9]")


def doc_id(path: str) -> str:
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    path: str
    kind: str
    ordinal: int
    line_start: int
    line_end: int
    heading: str
    text: str
    embed_text: str
    text_sha256: str
    metadata: dict = field(default_factory=dict, hash=False, compare=False)


def _make(source: SourceFile, ordinal: int, start: int, end: int, heading: str, text: str,
          embed_text: str, metadata: dict | None = None) -> Chunk:
    text_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return Chunk(
        chunk_id=f"{doc_id(source.path)}:{start}-{end}:{text_sha[:12]}",
        path=source.path, kind=source.kind, ordinal=ordinal, line_start=start, line_end=end,
        heading=heading, text=text, embed_text=embed_text, text_sha256=text_sha,
        metadata=metadata or {},
    )


def _sections(lines: list[str]) -> list[tuple[str, int, int]]:
    """(heading path, first index, last index) per section; headings in code fences ignored."""
    sections: list[tuple[str, int, int]] = []
    stack: list[str] = []
    start, in_fence = 0, False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        match = None if in_fence else _HEADING.match(line)
        if match:
            if i > start:
                sections.append((" > ".join(stack), start, i - 1))
            level = len(match.group(1))
            stack = stack[: level - 1] + [match.group(2).strip().strip("#").strip()]
            start = i
    if start < len(lines):
        sections.append((" > ".join(stack), start, len(lines) - 1))
    return sections


def _title(lines: list[str], path: str) -> str:
    for line in lines:
        match = _HEADING.match(line)
        if match and len(match.group(1)) == 1:
            return match.group(2).strip()
    return path.rsplit("/", 1)[-1]


def _trim(lines: list[str], s: int, e: int) -> tuple[int, int] | None:
    while s <= e and not lines[s].strip():
        s += 1
    while e >= s and not lines[e].strip():
        e -= 1
    return (s, e) if s <= e else None


def chunk_markdown(source: SourceFile, cfg: ChunkingConfig) -> list[Chunk]:
    lines = source.text.splitlines()
    title = _title(lines, source.path)
    windows: list[tuple[str, int, int]] = []
    for heading, s, e in _sections(lines):
        i = s
        while i <= e:
            size, j = 0, i
            while j <= e and (size == 0 or size + len(lines[j]) + 1 <= cfg.chunk_size_chars):
                size += len(lines[j]) + 1
                j += 1
            end = j - 1
            # prefer to end on a blank line in the second half of the window
            if j <= e:
                for k in range(end, i + (end - i) // 2, -1):
                    if not lines[k].strip():
                        end = k
                        break
            windows.append((heading, i, end))
            if end >= e:
                break
            # next window starts so that ~overlap characters of this one are repeated
            back, nxt = 0, end + 1
            while nxt - 1 > i and back + len(lines[nxt - 1]) + 1 <= cfg.chunk_overlap_chars:
                nxt -= 1
                back += len(lines[nxt]) + 1
            i = max(nxt, i + 1)

    chunks: list[Chunk] = []
    seen: set[tuple[int, int]] = set()
    for heading, s, e in windows:
        trimmed = _trim(lines, s, e)
        if trimmed is None or trimmed in seen:
            continue
        seen.add(trimmed)
        s, e = trimmed
        text = "\n".join(lines[s: e + 1])
        body = "\n".join(ln for ln in lines[s: e + 1] if not _HEADING_LINE.match(ln))
        if len(text.strip()) < cfg.min_chunk_chars or not _WORD.search(body):
            continue  # nothing citable: blank, symbols only, or headings without content
        parts = heading.split(" > ") if heading else []
        if len(parts) > 1 and parts[0] == title:
            parts = parts[1:]  # the document title is metadata, not part of the section path
        section = " > ".join(parts) or "(document start)"
        embed_text = f"{source.path} | {section}\n{text}"
        chunks.append(_make(source, len(chunks), s + 1, e + 1, section, text, embed_text,
                            {"title": title}))
    return chunks


def chunk_csv(source: SourceFile) -> list[Chunk]:
    lines = source.text.splitlines()
    if not lines:
        raise DataInvalid(f"{source.path} is empty")
    reader = csv.reader(io.StringIO(source.text))
    try:
        header = next(reader)
    except (csv.Error, StopIteration) as exc:
        raise DataInvalid(f"{source.path} has no readable header") from exc
    if not header or any(not h.strip() for h in header):
        raise DataInvalid(f"{source.path} has an empty column name")
    description = TABLE_DESCRIPTIONS.get(source.path, f"Table {source.path}")
    chunks: list[Chunk] = []
    previous_end = reader.line_num
    try:
        for row in reader:
            start, end = previous_end + 1, reader.line_num
            previous_end = end
            if not any(cell.strip() for cell in row):
                continue
            if len(row) != len(header):
                raise DataInvalid(f"{source.path}#L{start}: {len(row)} fields, header has "
                                  f"{len(header)}")
            text = "\n".join(lines[start - 1: end])
            pairs = "; ".join(f"{h}: {v}" for h, v in zip(header, row, strict=True) if v.strip())
            embed_text = f"{description} ({source.path}). {pairs}"
            values = dict(zip(header, row, strict=True))
            chunks.append(_make(source, len(chunks), start, end, f"{source.path} row", text,
                                embed_text, {"columns": header,
                                             "experiment": values.get("experiment") or None,
                                             "title": description}))
    except csv.Error as exc:
        raise DataInvalid(f"{source.path}: malformed CSV ({exc})") from exc
    return chunks


def chunk_source(source: SourceFile, cfg: ChunkingConfig) -> list[Chunk]:
    if source.kind == "document":
        return chunk_markdown(source, cfg)
    return chunk_csv(source)
