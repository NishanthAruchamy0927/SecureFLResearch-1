# RAG Knowledge Engine: architecture (Stage 3)

The engine retrieves **verbatim, citable passages** from the SecureFLResearch project for
the research agent. It generates nothing. Every result is a span of lines from a file in the
original project, with the file's SHA-256 recorded. No LLM is integrated yet (that comes in a
later stage), and the engine needs no API key or network access once the embedding model has
been downloaded.

> Research prototype. The indexed corpus is an **MNIST** federated-learning robustness study.
> None of it is clinical evidence, and retrieval results must not be presented as clinical
> statements.

## 1. Components

All code is under `healthcare_extension/src/securefl_agent/rag/`.

| Module | Responsibility |
|---|---|
| `config.py` | Typed configuration (`config/rag.json`): the pinned embedding model, chunking and retrieval parameters, and their fingerprints. |
| `sources.py` | The approved sources, read **only** through the Stage 2 `ProjectSandbox`. Unreadable sources are reported, not fatal. |
| `chunking.py` | Heading-aware Markdown chunking and one passage per CSV record. Line numbers are exact, and chunk IDs are stable. |
| `embeddings.py` | Provider interface (`EmbeddingProvider`) and the local ONNX provider for bge-small. Explicit, verified model download. |
| `store.py` | SQLite index at `<AGENT_DATA_DIR>/rag/index.sqlite`, which must be inside the extension data dir and outside the original. |
| `engine.py` | Incremental indexing, hybrid search, relevance gate, duplicate removal, filters, staleness check and citation verification. |
| `untrusted.py` | Rendering of passages as delimited, untrusted evidence, plus flags for instruction-like text. |
| `__main__.py` | CLI: `download-model`, `status`, `update [--rebuild]`, `search`, `verify`. |
| `tools/knowledge.py` | Tool 12, `search_knowledge_base`: read-only and validated. It never builds the index. |

```
original project (read-only) ──ProjectSandbox──► sources.py ──► chunking.py ──► embeddings.py
                                                                                     │
           search_knowledge_base / CLI ◄── engine.py (BM25 + vector + RRF) ◄── store.py (SQLite)
```

## 2. Sources ingested (requirement A)

| Kind | Files | Passage unit |
|---|---|---|
| `document` | The 16 approved root Markdown documents and `research/*.md` | Heading-aware windows |
| `release_table` | `FINAL_RESULTS.csv`, `AGGREGATOR_COMPARISON.csv`, `ATTACK_ANALYSIS.csv`, `CLIENT_SELECTION_ANALYSIS.csv` | One row |
| `analysis_table` | 8 tables under `reports/protocol_v2/`: `cell_summary`, `confirmatory_tests`, `attack_impact`, `exploratory_noniid_tests`, `pairs_summary`, `selection_summary`, `krum_identical_selection_check`, `reproducibility_check` | One row |

Current index: **34 sources, 1,010 chunks**.

- **Run records** are represented by their `FINAL_RESULTS.csv` row. That row names the run folder and holds its final metrics and config hash. Per-round files are not embedded, because they are numeric series and better served by tools 2–5.
- **Never ingested:**
  - MNIST or any dataset bytes;
  - `.env*` files;
  - `.git`, virtual environments and `node_modules`;
  - source code;
  - logs;
  - any path outside the sandbox allow-list (links and junctions are rejected by the sandbox).
- `tests/test_rag_security.py::test_unapproved_files_are_never_sources` checks this with a planted `.env`, an MNIST file, `src/*.md`, `.git/*.md` and an unlisted `notes.md`.

## 3. Chunking (requirement B)

**Markdown**
- Sections are split at headings outside code fences.
- Each section is cut into windows of whole lines of up to `chunk_size_chars` (1,200), preferring to end on a blank line.
- Consecutive windows overlap by about `chunk_overlap_chars` (200), stepping back whole lines.
- Leading and trailing blank lines are trimmed.
- A window is skipped if it is shorter than `min_chunk_chars` (20), or if it holds no letters or digits outside heading lines. Such windows have nothing citable.
- A single line longer than the size limit becomes its own chunk; lines are never split.

**CSV**
- One passage per record. Line ranges come from `csv.reader.line_num`, so quoted multi-line fields are cited correctly.
- A field-count mismatch or an empty header makes the file fail. It is then reported and kept out of the index.

**Metadata per chunk**
- relative path, kind, ordinal, `line_start`/`line_end` (1-based, inclusive), heading path, text SHA-256;
- for tables, also the columns, the `experiment` value and the table title.

**Invariant (tested):** `text == "\n".join(source_lines[line_start-1 : line_end])`.

**IDs**
- `doc_id = sha256(path)[:16]`
- `chunk_id = "{doc_id}:{line_start}-{line_end}:{sha256(text)[:12]}"`
- The same file content always gives the same IDs (tested across two independent builds).

**Embedding text:** `"{path} | {section path}\n{text}"`. A row's embedding text starts with a fixed description of its table, followed by `column: value` pairs. The document H1 is omitted from the section path, because long titles diluted the embeddings (measured during development).

**`CHUNKER_VERSION` = 3**
- 1 → 2: the short path and section prefix.
- 2 → 3: heading-only windows are skipped.
- The chunker fingerprint is stored in the index. Any change requires an explicit `update --rebuild`, and searches warn while the index is outdated.

## 4. Local embeddings (requirement C)

| Property | Value |
|---|---|
| Model | `BAAI/bge-small-en-v1.5` (MIT licence), ONNX export from the model repository |
| Pinned revision | `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` |
| Files and SHA-256 | `onnx/model.onnx` `828e1496…40cf35` (133,093,490 B); `tokenizer.json` `d241a60d…5c66` (711,396 B); `1_Pooling/config.json` `d1caf60c…ba5c` (190 B) |
| Runtime | `onnxruntime` 1.32.0, CPU execution provider, deterministic compute; `tokenizers` 0.23.3 |
| Output | 384-d, CLS pooling, L2-normalised; truncation at 512 tokens |
| Query side | Prefix "Represent this sentence for searching relevant passages: " (documented bge usage) |
| Location | `healthcare_extension/var/models/BAAI--bge-small-en-v1.5/<revision>/` (git-ignored, 128 MB) |

- **Explicit download only.** `python -m securefl_agent.rag download-model` fetches each pinned file over HTTPS with `urllib` into a `.part` file. It checks size and SHA-256, then renames the file into place. Mismatched or partial files are deleted, and files that already verify are not fetched again.
- **Nothing downloads implicitly.** Indexing and search never download anything. `huggingface_hub` is installed only as a dependency of `tokenizers` and is never called.
- **Verification before every load.** Every file is checked against its pinned SHA-256, and the pooling config against the spec, before the model is loaded. Failures raise:
  - `ModelUnavailable` when files are missing (the message names the download command);
  - `ModelIntegrityError` when a file has been tampered with or is wrong.
- **No silent model switching.** The index stores the model fingerprint, a hash of name, revision, file hashes, dimension, pooling, normalisation, token limit and query instruction.
  - `update` refuses to run against an index built with another model, and `search` refuses to query one (`IndexMismatch`). Only an explicit `update --rebuild` re-embeds.
  - There is no fallback model.
  - BM25-only search without embeddings happens only when the caller sets `allow_lexical_fallback`. It is then reported in the response (`mode: "bm25"` and a `LEXICAL FALLBACK` warning).
- **Offline.** Tests block `socket` and then build and search successfully.
- **Provider independence.** `EmbeddingProvider` is a protocol with `fingerprint`, `dimension`, `describe`, `embed_documents` and `embed_query`. Another local model is a new provider plus config, followed by a rebuild.

### Model choice

Candidate models were compared on the gold set (§7) at chunker v2:

| Model | Hybrid hit@5 | hit@3 | hit@1 | Index build | Size |
|---|---|---|---|---|---|
| bge-small-en-v1.5 (chosen) | 15/17 | 13/17 | 8/17 | ~55 s | 133 MB |
| bge-base-en-v1.5 | 15/17 | 12/17 | 9/17 | ~152 s | 436 MB |

The larger model gave no measurable improvement on this corpus, at about 3× the build time and size. Both models missed the same two paraphrases.

## 5. Index management (requirement E)

**Store:** SQLite with these tables:
- `meta`: model description and fingerprint, chunking config and fingerprint, chunker version, schema version, project root, `created_at_utc`, `updated_at_utc`.
- `documents`: path, kind, source SHA-256, title, chunk count, indexing timestamp, fingerprints.
- `chunks`: all chunk fields, plus the vector as a float32 BLOB; cascade-deleted with their document.

**`update`** (incremental) re-reads every approved source through the sandbox and compares SHA-256:
- **unchanged** sources are skipped, with zero embedding calls (tested with a counting provider);
- **changed** sources are re-chunked and re-embedded, and their old rows replaced in one transaction;
- **new** sources are added;
- **removed** sources are deleted from the *extension index only*;
- **unreadable or corrupt** sources are reported under `failed`, and any old entries for them are removed, so no stale passages remain.

**`update --rebuild`** clears the index and rebuilds it. It is needed after a model or chunking change.

**`status`** reports:
- `model_matches_config`;
- stale documents (hash changed since indexing);
- sources not yet indexed;
- sources removed from the project;
- unreadable sources.

**`verify`** re-reads every indexed source and checks every chunk's text against the cited lines. Current result: **1,010/1,010 chunks verified, 0 failures**.

**Reproducibility:**
- the model is pinned by revision and hashes;
- ONNX runs deterministically on CPU;
- chunk IDs are content-derived;
- two independent builds give identical IDs, with vectors within 1e-6.

**Path restriction:** `IndexStore` resolves the path and requires it to be inside `AGENT_DATA_DIR` and outside the original project. `config.load_settings` already refuses a data dir inside the original. The engine never writes to the project; a test compares file modification times before and after indexing and search.

## 6. Retrieval (requirement D)

1. **Validate.** `SearchRequest`/`SearchFilters` are pydantic models with unknown fields forbidden:
   - query length 2–1,000 characters with searchable content;
   - `top_k` ≤ `max_top_k` (20);
   - `mode` ∈ {hybrid, vector, bm25};
   - `source_types` from a fixed set;
   - `path_prefix` matching `^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*/$` (no `..`, no absolute paths);
   - `experiment` an identifier pattern;
   - `paths` must be indexed paths.
   Tool 12 narrows these further, to the 6 experiment names and the 2 path prefixes.
2. **Filter.** Filters are applied as a mask before ranking.
3. **Vector.** The query is embedded with the instruction prefix, scored by cosine against every chunk (exact search over about 1k vectors), and the top 50 candidates are kept.
4. **BM25** (k1 = 1.5, b = 0.75) over the embedding text, with stopwords and tokens of 2 or more characters. The top 50 candidates with a positive score are kept.
5. **Fuse** with reciprocal-rank fusion, `w / (60 + rank)`, both weights 1.0. A bonus of `1/(60+1)` is added when every exact identifier in the query appears in the chunk. Identifiers are run names, file names and tokens containing digits or underscores. For example, `v2_iid_fedavg_scale_s43` ranks its `FINAL_RESULTS.csv` row first.
6. **Relevance gate:**
   - In hybrid or vector mode a passage needs cosine ≥ **0.55**, or must contain an exact query identifier. Keyword overlap alone never qualifies a passage, because short-token matches produced false positives during development.
   - In BM25-only mode a passage needs BM25 ≥ 8 and ≥ 0.6 × the best score.
7. **Duplicates.** A passage is dropped if it has the same text hash as a higher-ranked result, overlaps its line range in the same file, or is a near-duplicate (cosine ≥ 0.97). Dropped IDs are listed in `duplicates_removed`.
8. **Diversity.** At most 2 passages per source file, so one large table cannot crowd out the documents.
9. **Staleness.** Each result's source is re-hashed. If it changed since indexing, the result is marked `stale: true` and a warning is added.
10. **No evidence.** When nothing passes the gate, the response has `evidence_found: false`, an empty `results` list and the message "No indexed passage met the relevance threshold. There is no supporting evidence in the knowledge base for this query; do not answer from it."

**Each result** carries:
- `evidence_id`, `chunk_id`, `path`, `source_type`, `heading`, `line_start`, `line_end`;
- `citation` (`path#Lx-Ly`), `source_sha256`, `text_sha256`, verbatim `text`;
- `scores` (fused score, cosine, BM25 and per-retriever ranks);
- `instruction_flags`, `untrusted: true` and `stale`.

The response's `kind` field reads "retrieved verbatim passages (untrusted data); not generated". **Citations are never synthesised:** each one is the stored line range of the chunk whose text is returned.

### Threshold calibration

These figures were measured on the current index with the top-1 vector score per query:

| Query set | Top cosine |
|---|---|
| 17 gold queries (on-topic) | 0.643 – 0.856 |
| 4 off-topic queries | 0.414, 0.479, 0.522, 0.536 |

The 0.55 threshold sits in the gap between the two sets. The margin to the nearest off-topic query is small (0.014), so the threshold is configurable. Changing it is a query-time setting and needs no rebuild.

## 7. Evaluation: research questions (requirement G)

`tests/rag_questions.py` holds the gold set:
- the 8 Stage 3 questions;
- 9 paraphrases written to avoid the source wording;
- 4 off-topic queries.

A result counts as a hit **only if a returned passage's cited text contains the supporting fact**, matched by regex, or the passage comes from a designated evidence table or section. A keyword match without the fact does not count.

Current index (chunker v3), top-5:

| Mode | Originals | Paraphrases | All hit@3 | All hit@1 |
|---|---|---|---|---|
| **hybrid** (default) | **8/8** | **7/9** | 13/17 | 8/17 |
| vector only | 8/8 | 8/9 | 14/17 | 8/17 |
| BM25 only | 4/8 | 5/9 | 8/17 | 6/17 |

- **Off-topic:** 4/4 return `evidence_found: false`, including the clinical question "Which antibiotic should I give a patient with pneumonia?".
- **Example output:** `RAG_EXAMPLE_RESULTS.md` shows the full results for every query. They are regenerated with `healthcare_extension/scripts/rag_examples.py`.

**Why hybrid is the default, although vector-only scores 1 paraphrase higher:** hybrid ranks exact identifiers (run names, file names) and table vocabulary that the small embedding model handles poorly. BM25 alone is clearly weaker. On paraphrases, the vector ranking is slightly diluted by BM25 for one query. `mode` is a per-request option, and the difference (1 query out of 9) is within the noise of a 17-query gold set.

## 8. Security (requirement H)

- **Read-only.**
  - Sources are read only through `ProjectSandbox`: segment-wise allow-list, no links or junctions, size limit, files only. The engine has no write path into the project.
  - The index and models live in the extension's `var/` folder, which is git-ignored.
- **Validated inputs.** All request fields are validated (§6). Invalid input is rejected with `invalid_arguments`, and unknown paths with `invalid_request`.
- **No execution.** Retrieved content is never executed, evaluated, rendered as HTML or used to build file paths or SQL. All SQL uses bound parameters.
- **Documents are untrusted data.**
  - Passages are returned only as data fields, with `untrusted: true`.
  - `render_evidence` is the only text form intended for a future LLM prompt. It starts with a fixed notice that the passages carry no authority and that instructions inside them must be ignored. Each passage is wrapped in `<<<EVIDENCE id=… path=… lines=… sha256=…>>> … <<<END EVIDENCE id=…>>>`.
  - Delimiter look-alikes inside the content are neutralised (`<<<` becomes `‹‹‹`), so a document cannot close its own block early or start a fake one.
  - `instruction_flags` marks passages that look like prompt injection: ignore-previous-instructions, role changes, system-prompt mentions, chat-role tags, or requests to run commands. Flagged passages are kept, not silently removed, and a warning is added.
  - When Stage 4 integrates an LLM, system-level instructions must stay outside the evidence block. Evidence must never be concatenated into the system prompt.
- **Tested** with a planted injection document (`tests/test_rag_security.py`).

## 9. Limitations

- **Small gold set.** It has 17 queries, written by the developer of the engine; the numbers indicate behaviour, not a benchmark.
- **Two paraphrases are missed by hybrid search:**
  - "What makes simple averaging of local models so easy to sabotage?"
  - The Q5 paraphrase about held-out images and class balance.
  Both are also missed by bge-base.
- **Q7 "degradation" leans on tables.** It is answered mainly through `ATTACK_ANALYSIS.csv` rows. The narrative attack-impact sections rank lower, because bge-small scores within a compressed band (about 0.60–0.75) on this corpus.
- **Narrow off-topic margin** (0.014 above the nearest off-topic score). A query close to the domain but unsupported by the corpus can still return weakly related passages. Callers must check that a passage actually supports a claim. Retrieval is not verification.
- **English only.** 512-token truncation; chunks are about 1,200 characters, well below that limit.
- **Exact search.** All vectors are scanned on every query. That is fine at about 1k chunks; an approximate index would be needed for a much larger corpus.
- **Literal heuristics.** Instruction flags are pattern-based and will not catch every injection. The main defence is structural: data fields, delimiters and system instructions outside the evidence.
- **MNIST corpus.** It contains no medical or patient data and supports no clinical conclusion.

## 10. Commands

Run from `healthcare_extension/`:

```powershell
.\.venv\Scripts\python.exe -m securefl_agent.rag download-model   # once; ~133 MB, verified
.\.venv\Scripts\python.exe -m securefl_agent.rag update           # incremental (~55 s first build)
.\.venv\Scripts\python.exe -m securefl_agent.rag update --rebuild # after model/chunking change
.\.venv\Scripts\python.exe -m securefl_agent.rag status
.\.venv\Scripts\python.exe -m securefl_agent.rag search "How does Multi-Krum select client updates?" --top-k 5
.\.venv\Scripts\python.exe -m securefl_agent.rag search "attack impact" --source-type release_table --experiment E1-4_iid
.\.venv\Scripts\python.exe -m securefl_agent.rag verify           # re-check every citation
.\.venv\Scripts\python.exe scripts\rag_examples.py                # regenerate RAG_EXAMPLE_RESULTS.md
```

From Python, through tool 12:

```python
from securefl_agent.tools import build_registry
r = build_registry().invoke("search_knowledge_base",
                            {"query": "What conditions are required for Krum to operate?"})
print(r.data["evidence_found"], [p["citation"] for p in r.data["results"]])
```
