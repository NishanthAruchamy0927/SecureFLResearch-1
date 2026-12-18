"""SQLite index store (inside the extension's data directory only)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np

from .chunking import Chunk

SCHEMA_VERSION = 1
_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
    path TEXT PRIMARY KEY, kind TEXT NOT NULL, sha256 TEXT NOT NULL, title TEXT,
    n_chunks INTEGER NOT NULL, indexed_at_utc TEXT NOT NULL,
    chunker_fingerprint TEXT NOT NULL, model_fingerprint TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY, path TEXT NOT NULL REFERENCES documents(path) ON DELETE CASCADE,
    kind TEXT NOT NULL, ordinal INTEGER NOT NULL, line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL, heading TEXT NOT NULL, text TEXT NOT NULL,
    embed_text TEXT NOT NULL, text_sha256 TEXT NOT NULL, metadata TEXT NOT NULL,
    vector BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_path ON chunks(path);
"""


class IndexStoreError(RuntimeError):
    pass


def now_utc() -> str:
    return datetime.now(UTC).isoformat()


class IndexStore:
    def __init__(self, path: Path, *, allowed_root: Path, forbidden_root: Path):
        path = Path(path).resolve()
        allowed_root = Path(allowed_root).resolve()
        forbidden_root = Path(forbidden_root).resolve()
        if allowed_root not in path.parents:
            raise IndexStoreError(f"Index path {path} must be inside {allowed_root}")
        if forbidden_root == path or forbidden_root in path.parents:
            raise IndexStoreError("Index path must not be inside the original project")
        self.path = path

    @contextmanager
    def connect(self, *, write: bool = False):
        if not write and not self.path.exists():
            raise IndexStoreError("Index has not been built yet")
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = f"file:///{quote(self.path.as_posix())}{'' if write else '?mode=ro'}"
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            if write:
                conn.executescript(_SCHEMA)
            yield conn
            if write:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------ meta
    def get_meta(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        with self.connect() as conn:
            return {k: json.loads(v) for k, v in conn.execute("SELECT key, value FROM meta")}

    def set_meta(self, conn: sqlite3.Connection, **values: Any) -> None:
        for key, value in values.items():
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                         (key, json.dumps(value, sort_keys=True)))

    # ------------------------------------------------------------------ documents
    def documents(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        with self.connect() as conn:
            cur = conn.execute("SELECT path, kind, sha256, title, n_chunks, indexed_at_utc, "
                               "chunker_fingerprint, model_fingerprint FROM documents")
            cols = [d[0] for d in cur.description]
            return {row[0]: dict(zip(cols, row, strict=True)) for row in cur}

    def replace_document(self, conn: sqlite3.Connection, *, path: str, kind: str, sha256: str,
                         title: str, chunks: list[Chunk], vectors: np.ndarray,
                         chunker_fp: str, model_fp: str) -> None:
        conn.execute("DELETE FROM documents WHERE path = ?", (path,))
        conn.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (path, kind, sha256, title, len(chunks), now_utc(), chunker_fp, model_fp))
        conn.executemany(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(c.chunk_id, c.path, c.kind, c.ordinal, c.line_start, c.line_end, c.heading,
              c.text, c.embed_text, c.text_sha256, json.dumps(c.metadata, sort_keys=True),
              np.asarray(v, dtype=np.float32).tobytes())
             for c, v in zip(chunks, vectors, strict=True)])

    def remove_document(self, conn: sqlite3.Connection, path: str) -> None:
        conn.execute("DELETE FROM documents WHERE path = ?", (path,))

    # ------------------------------------------------------------------ chunks
    def load_chunks(self) -> tuple[list[dict[str, Any]], np.ndarray]:
        with self.connect() as conn:
            cur = conn.execute(
                "SELECT c.chunk_id, c.path, c.kind, c.ordinal, c.line_start, c.line_end, "
                "c.heading, c.text, c.embed_text, c.text_sha256, c.metadata, c.vector, "
                "d.sha256 FROM chunks c JOIN documents d ON d.path = c.path "
                "ORDER BY c.path, c.ordinal")
            rows, vectors = [], []
            for r in cur:
                rows.append({"chunk_id": r[0], "path": r[1], "kind": r[2], "ordinal": r[3],
                             "line_start": r[4], "line_end": r[5], "heading": r[6],
                             "text": r[7], "embed_text": r[8], "text_sha256": r[9],
                             "metadata": json.loads(r[10]), "source_sha256": r[12]})
                vectors.append(np.frombuffer(r[11], dtype=np.float32))
        matrix = np.vstack(vectors) if vectors else np.zeros((0, 0), dtype=np.float32)
        return rows, matrix
