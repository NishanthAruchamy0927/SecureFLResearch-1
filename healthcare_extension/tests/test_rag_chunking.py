"""Chunker invariants on synthetic inputs (no model needed)."""

import itertools

import pytest

from securefl_agent.errors import DataInvalid
from securefl_agent.rag.chunking import chunk_csv, chunk_markdown, doc_id
from securefl_agent.rag.config import ChunkingConfig, load_rag_config
from securefl_agent.rag.sources import SourceFile

CFG = ChunkingConfig(chunk_size_chars=300, chunk_overlap_chars=80, min_chunk_chars=5)


def src(text: str, path: str = "DOC.md", kind: str = "document") -> SourceFile:
    return SourceFile(path, kind, "0" * 64, text)


def assert_exact_lines(source: SourceFile, chunks):
    lines = source.text.splitlines()
    for c in chunks:
        assert c.text == "\n".join(lines[c.line_start - 1: c.line_end]), c.chunk_id
        assert 1 <= c.line_start <= c.line_end <= len(lines)
        assert lines[c.line_start - 1].strip() and lines[c.line_end - 1].strip()  # trimmed


DOC = """# Title

Intro paragraph about federated learning.

## Section A

""" + "\n".join(f"Line {i} of section A with some words to fill the chunk." for i in range(1, 20)) + """

## Section B

```python
# not a heading inside a fence
x = 1
```

Text of B.
### Sub B1
Deep text.
"""


def test_line_numbers_exact_and_headings_respected():
    source = src(DOC)
    chunks = chunk_markdown(source, CFG)
    assert_exact_lines(source, chunks)
    lines = DOC.splitlines()
    for c in chunks:
        body = lines[c.line_start - 1: c.line_end]
        headings = [ln for ln in body if ln.startswith("#") and not ln.startswith("# not")]
        assert len(headings) <= 1 and (not headings or body[0] == headings[0]), c.heading


def test_heading_paths_and_fence_handling():
    chunks = chunk_markdown(src(DOC), CFG)
    headings = {c.heading for c in chunks}
    assert "Section A" in headings and "Section B > Sub B1" in headings
    assert not any("not a heading" in h for h in headings)
    fenced = next(c for c in chunks if "x = 1" in c.text)
    assert fenced.heading == "Section B"


def test_chunk_size_and_overlap():
    chunks = [c for c in chunk_markdown(src(DOC), CFG) if c.heading == "Section A"]
    assert len(chunks) >= 3
    for c in chunks:
        assert len(c.text) <= CFG.chunk_size_chars + 60  # whole lines, never split
    for a, b in itertools.pairwise(chunks):
        assert b.line_start <= a.line_end, "consecutive chunks must overlap"
        assert b.line_start > a.line_start


def test_long_single_line_is_kept_whole():
    text = "# T\n\n" + "word " * 400 + "\n\nshort tail line here\n"
    chunks = chunk_markdown(src(text), CFG)
    assert any(len(c.text) > CFG.chunk_size_chars for c in chunks)
    assert_exact_lines(src(text), chunks)


def test_ids_are_deterministic_and_content_addressed():
    a = chunk_markdown(src(DOC), CFG)
    b = chunk_markdown(src(DOC), CFG)
    assert [c.chunk_id for c in a] == [c.chunk_id for c in b]
    assert all(c.chunk_id.startswith(doc_id("DOC.md") + ":") for c in a)
    changed = chunk_markdown(src(DOC.replace("Deep text.", "Changed text.")), CFG)
    assert {c.chunk_id for c in a} != {c.chunk_id for c in changed}
    unchanged_ids = {c.chunk_id for c in a if "Deep text" not in c.text}
    assert unchanged_ids <= {c.chunk_id for c in changed}


def test_empty_and_symbol_only_sections_are_skipped():
    chunks = chunk_markdown(src("# T\n\n---\n\n## Empty\n\n## Real\nSome content here.\n"), CFG)
    assert [c.heading for c in chunks] == ["Real"]


def test_embed_text_has_short_prefix_not_body_change():
    chunks = chunk_markdown(src(DOC), CFG)
    for c in chunks:
        assert c.embed_text.startswith("DOC.md | ")
        assert c.embed_text.endswith(c.text)


def test_csv_rows_cite_their_own_line():
    text = 'experiment,attack,value\nE1,scale,1.5\nE2,"sign, flip",2.5\n\nE3,"multi\nline",3\n'
    source = src(text, "ATTACK_ANALYSIS.csv", "release_table")
    chunks = chunk_csv(source)
    assert [(c.line_start, c.line_end) for c in chunks] == [(2, 2), (3, 3), (5, 6)]
    assert_exact_lines(source, chunks)
    assert chunks[1].metadata["experiment"] == "E2"
    assert "attack: sign, flip" in chunks[1].embed_text


@pytest.mark.parametrize("text", ["a,b\n1,2,3\n", ",b\n1,2\n", ""])
def test_malformed_csv_rejected(text):
    with pytest.raises(DataInvalid):
        chunk_csv(src(text, "X.csv", "release_table"))


def test_config_validation():
    with pytest.raises(ValueError):
        ChunkingConfig(chunk_size_chars=300, chunk_overlap_chars=300, min_chunk_chars=5)
    cfg = load_rag_config()
    spec = cfg.embedding_model
    with pytest.raises(ValueError):
        spec.model_validate({**spec.model_dump(), "files": {"../x": {"sha256": "0" * 64, "bytes": 1}}})
    with pytest.raises(ValueError):
        spec.model_validate({**spec.model_dump(), "revision": "main"})
    other = spec.model_validate({**spec.model_dump(), "revision": "1" * 40})
    assert other.fingerprint() != spec.fingerprint()
    assert spec.model_validate({**spec.model_dump(), "batch_size": 4}).fingerprint() == spec.fingerprint()
