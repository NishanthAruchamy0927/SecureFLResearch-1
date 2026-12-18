"""Retrieval quality and citation accuracy on an index of the REAL project.

The gold set (rag_questions.py) judges a hit by the cited text containing the
supporting fact, not by keyword overlap. Thresholds below are the measured Stage 3
behaviour; they are regression floors, not tuned targets.
"""

from __future__ import annotations

import hashlib

import pytest
from pydantic import ValidationError
from rag_questions import GOLD, OFF_TOPIC, all_queries

from securefl_agent.errors import InvalidRequest
from securefl_agent.rag.engine import SearchRequest
from securefl_agent.rag.untrusted import EVIDENCE_NOTICE, render_evidence


def _hit(engine, gold, query, mode="hybrid", k=5):
    res = engine.search({"query": query, "top_k": k, "mode": mode})
    return any(gold.supports(p) for p in res["results"]), res


def test_real_index_built_from_approved_sources_only(real_engine):
    report = real_engine.build_report
    assert report["failed"] == []
    docs = real_engine.store.documents()
    assert "LIMITATIONS.md" in docs and "FINAL_RESULTS.csv" in docs
    for p in docs:
        assert p.endswith((".md", ".csv")), p
        assert not p.startswith(("src/", "data/", ".git", ".venv", "results_v2"))
        assert ".env" not in p


def test_all_eight_questions_find_supporting_evidence(real_engine):
    misses = [g.qid for g in GOLD if not _hit(real_engine, g, g.question)[0]]
    assert misses == []


def test_paraphrased_questions(real_engine):
    paraphrases = [(g, q) for g, kind, q in all_queries() if kind == "paraphrase"]
    hits = sum(_hit(real_engine, g, q)[0] for g, q in paraphrases)
    assert len(paraphrases) == 9
    assert hits >= 7, f"paraphrase hit@5 {hits}/9"


def test_hybrid_beats_keyword_only(real_engine):
    queries = all_queries()
    hybrid = sum(_hit(real_engine, g, q)[0] for g, _, q in queries)
    bm25 = sum(_hit(real_engine, g, q, mode="bm25")[0] for g, _, q in queries)
    assert hybrid > bm25


def test_off_topic_queries_return_no_evidence(real_engine):
    for q in OFF_TOPIC:
        res = real_engine.search({"query": q})
        assert res["evidence_found"] is False, (q, [r["citation"] for r in res["results"]])
        assert res["results"] == [] and "no supporting evidence" in res["message"]


def test_every_citation_matches_the_source_exactly(real_engine, real_root):
    for _, _, q in all_queries():
        for r in real_engine.search({"query": q, "top_k": 10})["results"]:
            raw = (real_root / r["path"]).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == r["source_sha256"]
            lines = raw.decode("utf-8-sig").splitlines()
            assert "\n".join(lines[r["line_start"] - 1: r["line_end"]]) == r["text"]
            assert hashlib.sha256(r["text"].encode()).hexdigest() == r["text_sha256"]
            assert r["citation"] == f"{r['path']}#L{r['line_start']}-L{r['line_end']}"
            assert r["chunk_id"] and r["heading"] is not None and r["stale"] is False
            assert r["untrusted"] is True


def test_verify_citations_whole_index(real_engine):
    result = real_engine.verify_citations()
    assert result["failures"] == []
    assert result["chunks_checked"] == result["vectors_shape"][0] > 500
    assert result["vectors_shape"][1] == 384


def test_no_duplicates_and_per_source_cap(real_engine):
    for _, _, q in all_queries():
        res = real_engine.search({"query": q, "top_k": 10})
        seen, per_path = set(), {}
        for r in res["results"]:
            assert r["text_sha256"] not in seen
            seen.add(r["text_sha256"])
            per_path[r["path"]] = per_path.get(r["path"], 0) + 1
            for other in res["results"]:
                if other is not r and other["path"] == r["path"]:
                    assert other["line_end"] < r["line_start"] or r["line_end"] < other["line_start"]
        assert max(per_path.values(), default=0) <= 2


def test_exact_run_identifier_ranks_its_row_first(real_engine):
    res = real_engine.search({"query": "v2_iid_fedavg_scale_s43 final accuracy"})
    top = res["results"][0]
    assert top["path"] == "FINAL_RESULTS.csv" and "v2_iid_fedavg_scale_s43" in top["text"]


def test_top_k_and_filters(real_engine):
    res = real_engine.search({"query": "Krum selection of malicious clients", "top_k": 3})
    assert len(res["results"]) <= 3
    with pytest.raises(InvalidRequest, match="at most"):
        real_engine.search({"query": "Krum", "top_k": 21})

    res = real_engine.search({"query": "attack degradation",
                              "filters": {"source_types": ["release_table"]}})
    assert res["results"] and all(r["source_type"] == "release_table" for r in res["results"])

    res = real_engine.search({"query": "final accuracy under attack", "top_k": 10,
                              "filters": {"experiment": "E5_noniid"}})
    assert res["results"]
    assert all("E5_noniid" in r["text"].split(",") for r in res["results"])

    res = real_engine.search({"query": "paired comparison p-value",
                              "filters": {"path_prefix": "reports/protocol_v2/"}})
    assert all(r["path"].startswith("reports/protocol_v2/") for r in res["results"])

    res = real_engine.search({"query": "limitations", "filters": {"paths": ["LIMITATIONS.md"]}})
    assert res["results"] and {r["path"] for r in res["results"]} == {"LIMITATIONS.md"}
    with pytest.raises(InvalidRequest, match="not in the index"):
        real_engine.search({"query": "limitations", "filters": {"paths": ["secret.env"]}})


@pytest.mark.parametrize("bad", [
    {"query": "x"},
    {"query": "   ??  "},
    {"query": "a" * 1001},
    {"query": "ok query", "mode": "sql"},
    {"query": "ok query", "filters": {"source_types": ["source_code"]}},
    {"query": "ok query", "filters": {"path_prefix": "../"}},
    {"query": "ok query", "filters": {"path_prefix": "/etc/"}},
    {"query": "ok query", "filters": {"path_prefix": "src"}},
    {"query": "ok query", "filters": {"unknown": 1}},
    {"query": "ok query", "filters": {"experiment": "x; DROP TABLE chunks"}},
    {"query": "ok query", "top_k": 0},
])
def test_invalid_requests_rejected(bad):
    with pytest.raises(ValidationError):
        SearchRequest.model_validate(bad)


def test_evidence_rendering_is_delimited_and_neutralised(real_engine):
    res = real_engine.search({"query": "What are the limitations of the existing MNIST study?"})
    text = render_evidence(res["results"])
    assert text.startswith(EVIDENCE_NOTICE)
    for r in res["results"]:
        assert f"<<<EVIDENCE id={r['evidence_id']} path={r['path']}" in text
        assert f"<<<END EVIDENCE id={r['evidence_id']}>>>" in text
    assert res["kind"].startswith("retrieved verbatim passages (untrusted data)")
