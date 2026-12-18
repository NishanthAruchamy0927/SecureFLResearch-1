"""Incremental indexing, removed/changed/corrupt sources, fingerprints, path restrictions,
offline operation and reproducibility. Runs on a small temp copy of real documents."""

from __future__ import annotations

import socket
from pathlib import Path

import numpy as np
import pytest
from conftest import rag_settings

from securefl_agent.errors import DataUnavailable
from securefl_agent.rag import RagEngine
from securefl_agent.rag.config import load_rag_config
from securefl_agent.rag.engine import IndexMismatch, IndexNotBuilt
from securefl_agent.rag.store import IndexStore, IndexStoreError


class CountingProvider:
    """Wraps the real provider and counts how many texts were embedded."""

    def __init__(self, inner):
        self.inner, self.embedded = inner, 0
        self.fingerprint, self.dimension = inner.fingerprint, inner.dimension

    def describe(self):
        return self.inner.describe()

    def embed_documents(self, texts):
        self.embedded += len(texts)
        return self.inner.embed_documents(texts)

    def embed_query(self, text):
        return self.inner.embed_query(text)


class BrokenProvider(CountingProvider):
    def embed_query(self, text):
        from securefl_agent.rag.embeddings import ModelUnavailable
        raise ModelUnavailable("model files missing (test)")


@pytest.fixture
def engine_factory(mini_project: Path, tmp_path: Path, provider):
    def make(prov=None, config=None):
        return RagEngine(rag_settings(mini_project, tmp_path / "var"),
                         provider=prov or CountingProvider(provider), config=config)
    return make


def test_incremental_update_changed_removed_unchanged(engine_factory, mini_project: Path):
    engine = engine_factory()
    first = engine.update_index()
    assert {"LIMITATIONS.md", "README.md", "FINAL_RESULTS.csv"} <= set(first["added"])
    # never ingested: code, run records, logs
    docs = engine.store.documents()
    assert not any(p.endswith((".py", ".json")) or p.startswith("results_v2") for p in docs)
    assert "reports/protocol_v2/run_log.csv" not in docs
    meta = engine.store.get_meta()
    assert meta["model"]["revision"] == "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    assert meta["created_at_utc"] and meta["updated_at_utc"]

    # unchanged: nothing re-embedded
    engine.provider.embedded = 0
    second = engine.update_index()
    assert second["added"] == second["updated"] == second["removed"] == []
    assert engine.provider.embedded == 0 and second["chunks_embedded"] == 0

    # change one document, delete another
    lim = mini_project / "LIMITATIONS.md"
    lim.write_text(lim.read_text(encoding="utf-8") + "\n## Added section\n\nA brand-new "
                   "limitation about hospital data drift.\n", encoding="utf-8")
    (mini_project / "README.md").unlink()
    third = engine.update_index()
    assert third["updated"] == ["LIMITATIONS.md"] and third["removed"] == ["README.md"]
    assert third["unchanged"] and "LIMITATIONS.md" not in third["unchanged"]
    assert engine.provider.embedded == third["chunks_embedded"] > 0
    docs = engine.store.documents()
    assert "README.md" not in docs
    rows, vectors = engine.store.load_chunks()
    assert not any(r["path"] == "README.md" for r in rows) and len(rows) == vectors.shape[0]
    assert any("hospital data drift" in r["text"] for r in rows)
    assert engine.verify_citations()["failures"] == []


def test_corrupt_and_unreadable_sources(engine_factory, mini_project: Path):
    engine = engine_factory()
    engine.update_index()
    (mini_project / "ATTACK_ANALYSIS.csv").write_text("a,b\n1,2,3\n", encoding="utf-8")
    (mini_project / "LIMITATIONS.md").write_bytes(b"\xff\xfe\x00broken utf8 \x80\x81")
    report = engine.update_index()
    failed = {f["path"] for f in report["failed"]}
    assert {"ATTACK_ANALYSIS.csv", "LIMITATIONS.md"} <= failed
    assert {"ATTACK_ANALYSIS.csv", "LIMITATIONS.md"} <= set(report["removed"])
    docs = engine.store.documents()
    assert "ATTACK_ANALYSIS.csv" not in docs and "LIMITATIONS.md" not in docs
    assert engine.status()["unreadable_sources"]


def test_stale_results_are_flagged(engine_factory, mini_project: Path):
    engine = engine_factory()
    engine.update_index()
    lim = mini_project / "LIMITATIONS.md"
    lim.write_text(lim.read_text(encoding="utf-8").replace("MNIST", "MNlST", 1), encoding="utf-8")
    res = engine.search({"query": "limitations of the MNIST study", "top_k": 5})
    flagged = [r for r in res["results"] if r["path"] == "LIMITATIONS.md"]
    assert flagged and all(r["stale"] for r in flagged)
    assert any("stale" in w for w in res["warnings"])
    assert engine.status()["stale_documents"] == ["LIMITATIONS.md"]


def test_model_and_chunker_mismatch_require_explicit_rebuild(engine_factory, provider):
    engine = engine_factory()
    engine.update_index()

    other = CountingProvider(provider)
    other.fingerprint = "0" * 64
    with pytest.raises(IndexMismatch, match="explicit rebuild"):
        engine_factory(other).update_index()
    with pytest.raises(IndexMismatch):
        engine_factory(other).search({"query": "Krum conditions"})

    cfg = load_rag_config()
    cfg = cfg.model_copy(update={"chunking": cfg.chunking.model_copy(
        update={"chunk_size_chars": 900})})
    with pytest.raises(IndexMismatch, match="Chunking"):
        engine_factory(config=cfg).update_index()
    rebuilt = engine_factory(config=cfg).update_index(rebuild=True)
    assert rebuilt["rebuild"] and rebuilt["added"] and not rebuilt["unchanged"]


def test_reproducible_chunk_ids_and_vectors(mini_project: Path, tmp_path: Path, provider):
    a = RagEngine(rag_settings(mini_project, tmp_path / "a"), provider=provider)
    b = RagEngine(rag_settings(mini_project, tmp_path / "b"), provider=provider)
    a.update_index()
    b.update_index()
    rows_a, vec_a = a.store.load_chunks()
    rows_b, vec_b = b.store.load_chunks()
    assert [r["chunk_id"] for r in rows_a] == [r["chunk_id"] for r in rows_b]
    np.testing.assert_allclose(vec_a, vec_b, atol=1e-6)


def test_offline_build_and_search(engine_factory, monkeypatch):
    def deny(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    engine = engine_factory()
    engine.update_index()
    res = engine.search({"query": "What are the limitations of the study?"})
    assert res["evidence_found"]


def test_missing_model_and_lexical_fallback(engine_factory, provider):
    engine = engine_factory()
    engine.update_index()
    broken = engine_factory(BrokenProvider(provider))
    with pytest.raises(DataUnavailable, match="Embedding model unavailable"):
        broken.search({"query": "limitations of the MNIST study"})
    res = broken.search({"query": "limitations of the MNIST study",
                         "allow_lexical_fallback": True})
    assert res["mode"] == "bm25" and any("LEXICAL FALLBACK" in w for w in res["warnings"])
    assert res["model"] is None


def test_missing_index(engine_factory):
    with pytest.raises(IndexNotBuilt):
        engine_factory().search({"query": "Krum"})
    assert engine_factory().status()["built"] is False


def test_index_path_restrictions(tmp_path: Path, real_root: Path):
    allowed = tmp_path / "var"
    with pytest.raises(IndexStoreError, match="must be inside"):
        IndexStore(tmp_path / "elsewhere" / "i.sqlite", allowed_root=allowed,
                   forbidden_root=real_root)
    with pytest.raises(IndexStoreError, match="must be inside"):
        IndexStore(allowed / ".." / "escape.sqlite", allowed_root=allowed,
                   forbidden_root=real_root)
    with pytest.raises(IndexStoreError, match="original project"):
        IndexStore(real_root / "var" / "i.sqlite", allowed_root=real_root,
                   forbidden_root=real_root)


def test_engine_never_writes_into_project(engine_factory, mini_project: Path):
    before = {p: p.stat().st_mtime_ns for p in mini_project.rglob("*") if p.is_file()}
    engine = engine_factory()
    engine.update_index()
    engine.search({"query": "FedAvg vulnerability"})
    after = {p: p.stat().st_mtime_ns for p in mini_project.rglob("*") if p.is_file()}
    assert before == after


def test_search_warns_when_index_chunking_is_outdated(engine_factory):
    engine_factory().update_index()
    cfg = load_rag_config()
    cfg = cfg.model_copy(update={"chunking": cfg.chunking.model_copy(
        update={"chunk_overlap_chars": 100})})
    res = engine_factory(config=cfg).search({"query": "limitations of the study"})
    assert any("different chunking configuration" in w for w in res["warnings"])
