# Stage 3 report: RAG Knowledge Engine

**Status:** complete; awaiting approval before Stage 4.

**Scope respected:**
- no Claude or other LLM API integrated;
- no frontend;
- no experiments executed;
- nothing written into the original project.

The design is described in `RAG_ARCHITECTURE.md`. Real retrieval output is in `RAG_EXAMPLE_RESULTS.md`.

## 1. Files

All files are in `D:\SecureFLResearch-healthcare\`.

**New: source**

| File | Purpose |
|---|---|
| `healthcare_extension/config/rag.json` | Pinned model (name, revision, file SHA-256s and sizes), chunking and retrieval parameters |
| `healthcare_extension/src/securefl_agent/rag/__init__.py`, `__main__.py` | Package exports; CLI with `download-model`, `status`, `update [--rebuild]`, `search`, `verify` |
| `…/rag/config.py` | Typed config and fingerprints |
| `…/rag/sources.py` | Approved sources, read through the sandbox |
| `…/rag/chunking.py` | Heading-aware Markdown chunking and CSV row passages (chunker v3) |
| `…/rag/embeddings.py` | Provider interface, local ONNX bge-small provider, verified download |
| `…/rag/store.py` | SQLite index with path restrictions |
| `…/rag/engine.py` | Incremental indexing, hybrid retrieval, citation verification |
| `…/rag/untrusted.py` | Evidence rendering, instruction flags, delimiter neutralising |
| `…/tools/knowledge.py` | Tool 12, `search_knowledge_base` |
| `healthcare_extension/scripts/rag_examples.py` | Regenerates `RAG_EXAMPLE_RESULTS.md` from real searches |

**New: tests**

| File | Purpose |
|---|---|
| `healthcare_extension/tests/rag_questions.py` | Gold set: 8 questions, 9 paraphrases, 4 off-topic queries |
| `tests/test_rag_chunking.py` | 12 tests |
| `tests/test_rag_embeddings.py` | 8 tests |
| `tests/test_rag_index.py` | 11 tests |
| `tests/test_rag_retrieval.py` | 22 tests |
| `tests/test_rag_security.py` | 4 tests |

**New: docs:** `healthcare_docs/RAG_ARCHITECTURE.md`, `RAG_EXAMPLE_RESULTS.md` and `STAGE_3_REPORT.md`.

**Changed (extension only):**

| File | Change |
|---|---|
| `healthcare_extension/pyproject.toml` | Added `onnxruntime`, `tokenizers` and `numpy` |
| `requirements-dev.lock.txt` | Re-frozen |
| `src/securefl_agent/tools/base.py` | `ToolContext.services` and `ToolRegistry(services=…)` |
| `src/securefl_agent/tools/__init__.py` | Tool 12 registered; registry receives a `RagEngine` |
| `tests/conftest.py` | RAG fixtures |
| `tests/test_tools_real.py` | Registry test now expects 12 tools |
| `README.md` | Stage 3 status and index commands |
| `healthcare_docs/README.md`, `ENVIRONMENT.md`, `TOOLS.md` | Stage 3 entries |

**Runtime state (git-ignored, `healthcare_extension/var/`):**
- `models/BAAI--bge-small-en-v1.5/5c38ec7c…/`: 128 MB, verified;
- `rag/index.sqlite`: 4.5 MB; 34 sources, 1,010 chunks.

## 2. Dependencies added

The extension venv only; nothing was installed in the original project.

| Package | Version | Licence | Why |
|---|---|---|---|
| onnxruntime | 1.32.0 | MIT | Runs the embedding model on CPU |
| tokenizers | 0.23.3 | Apache-2.0 | bge tokenizer |
| numpy | 2.5.5 | BSD | Vectors and scores |
| huggingface_hub (+ httpx2, tqdm, fsspec, …) | 2.8.0 | Apache-2.0 | Required by `tokenizers`; **never called** |
| flatbuffers, protobuf | | | Required by onnxruntime |

No torch, no sentence-transformers and no network client of our own: the model download uses `urllib`.

## 3. Model

| | |
|---|---|
| Model | `BAAI/bge-small-en-v1.5`, MIT licence, ONNX export |
| Revision | `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` |
| Files | `onnx/model.onnx` sha256 `828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35`; `tokenizer.json` `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66`; `1_Pooling/config.json` `d1caf60c96f5fba2157c0c26b76d80818fad6cf0b8eb5e73ec372ff9818eba5c` |
| Output | 384-d, CLS pooling, L2-normalised, 512-token truncation, bge query instruction |
| Fingerprint stored in index | `be3dd3ac94d5c7fd904a7a6dd57d3504125517b53b20ab216b72a1383b76d03e` |
| Alternative evaluated | `bge-base-en-v1.5`: same hit@5, 3× build time and size. Rejected. |

Model handling:
- **Download** happens only on explicit command and is SHA-256 verified.
- **Verification** runs before every load.
- **Offline operation** works once the model is present.
- **No silent switching:** a model or chunking change raises `IndexMismatch` until `update --rebuild` is run.

## 4. Test results

| Suite | Result |
|---|---|
| Extension, full (`pytest -q`) | **204 passed, 1 skipped** in 5 min 22 s. The skip is the Stage 2 symlink test, which needs admin rights; junctions are tested. |
| RAG tests | 57: chunking 12, embeddings 8, index 11, retrieval 22, security 4 |
| `ruff check .` | All checks passed |

### Coverage of the requirement I items

| Requirement | Tests |
|---|---|
| Ingestion, approved sources only | `test_real_index_built_from_approved_sources_only`, `test_unapproved_files_are_never_sources` (planted `.env`, MNIST file, `src/`, `.git/`, unlisted file) |
| Chunk boundaries, line numbers | Exact-line invariant over real and synthetic documents; heading paths; code fences; size and overlap; long single line; multi-line quoted CSV fields cited as `L5-L6` |
| Embedding consistency | Identical vectors on repeat; batch result equals single result; unit norm; 384-d; query prefix applied |
| Semantic retrieval | Paraphrase similarity above the unrelated-text similarity; gold paraphrases |
| Hybrid ranking | Hybrid outperforms BM25-only on the gold set; identifier query ranks its row first |
| Incremental re-indexing | Unchanged sources: 0 embedding calls; changed: only that file; deleted: removed |
| Missing and corrupt documents | Malformed CSV and invalid UTF-8 are reported as failed and dropped from the index; stale sources are flagged at search time |
| Missing and corrupt model | `ModelUnavailable`; a tampered tokenizer gives `ModelIntegrityError`; a failed download leaves no `.part` file; a hash-mismatched download is rejected |
| Offline behaviour | Sockets blocked during embedding, build and search |
| Filesystem restrictions | Index outside the data dir, `..` escape, or inside the original: refused; project file mtimes unchanged by indexing and search |
| Filter validation | 11 invalid request shapes rejected; unknown paths; `top_k` above the maximum; tool-level `invalid_arguments` |
| Untrusted content | Injection document flagged; fake `<<<END EVIDENCE>>>` neutralised; real delimiters appear exactly once per passage |
| Reproducibility | Two independent builds give identical chunk IDs, with vectors within 1e-6 |
| Fingerprints | Model and chunker mismatch refused; explicit rebuild succeeds; outdated-chunking warning |
| Original integrity | `test_original_integrity.py`, plus the full check in §6 |

## 5. Retrieval quality and citation verification

**Gold-set evaluation** on the real index, top-5. A hit requires that the cited text contains the supporting fact:

| Mode | 8 questions | 9 paraphrases | hit@3 (17) | hit@1 (17) |
|---|---|---|---|---|
| hybrid (default) | **8/8** | **7/9** | 13 | 8 |
| vector | 8/8 | 8/9 | 14 | 8 |
| BM25 | 4/8 | 5/9 | 8 | 6 |

- **Off-topic:** 4/4 queries return `evidence_found: false` with the no-evidence message. One of them is a clinical question, "Which antibiotic should I give a patient with pneumonia?".
- **Citation check (`python -m securefl_agent.rag verify`):** **1,010/1,010 chunks re-read from the original files; 0 failures.** Text equals the cited lines and source hashes match.
- **Citation check in tests:** every result of all 17 gold queries at top-10 was checked independently against the raw file bytes (SHA-256, line slice and text hash).

## 6. Original project integrity

Command: `scripts/verify_original_integrity.py --provenance --tests`, run after all Stage 3 work. Result: **ok**.

| Check | Result |
|---|---|
| Files vs Stage 0 manifest | 2,688 / 2,688; aggregate `8fa604eb…ad345138` unchanged; 0 added, removed or changed |
| Git | Status clean; HEAD `2ec1c713f784ee848fd23cfa7819625c3908165e` unchanged |
| Provenance gate (original code, verify-only) | Valid, 567 files |
| Original test suite (original venv, no cache or bytecode) | 385 passed |
| Original `.venv` and `src/**/__pycache__` | No file newer than the baseline manifest |

## 7. Issues found and fixed during Stage 3

1. **BM25 false positive.** "How do I renew my passport?" scored BM25 9.35, because of one-letter tokens from `w_i` and `Δ_i`. Fixed by adding stopwords, a minimum token length of 2, and by counting lexical-only relevance in hybrid mode only for exact identifiers.
2. **Long document titles diluted chunk embeddings.** Fixed by using a short "path | section" prefix and dropping the H1 (chunker v2).
3. **Table rows crowded out narrative evidence.** Fixed with a cap of 2 passages per source and an exact-identifier bonus.
4. **Heading-only chunks.** A window containing only headings was indexed as noise. These are now skipped (chunker v3). The index refused a plain `update` with `IndexMismatch` until the explicit `--rebuild`, as designed.
5. **Outdated chunking went unflagged at query time.** Only the model fingerprint was checked at search time. Search now warns when the index's chunking differs from the configuration.

## 8. Limitations

These are reported, not tuned away.

- **Gold set:** 17 queries written by the developer. It is evidence of behaviour, not a benchmark.
- **Missed paraphrases.** Hybrid search misses 2 paraphrases (the "easy to sabotage" Q1 paraphrase and the Q5 class-balance paraphrase); bge-base misses the same two. Vector-only search finds one of them, so hybrid scores 1/9 lower on paraphrases. Hybrid is kept as the default for identifier and table queries; `mode` can be set per request.
- **Q7 (degradation)** is answered mainly by `ATTACK_ANALYSIS.csv` rows. The narrative sections rank lower, because bge-small similarities are compressed on this corpus.
- **Relevance threshold.** The 0.55 threshold is 0.014 above the highest off-topic score measured. A near-domain query the corpus does not support can still return weakly related passages, so retrieval is not verification.
- **Instruction flags** are pattern-based. The structural defences (data fields, delimiters, notice) are the primary protection.
- **Corpus.** It is MNIST research material only; there is no medical data, and the engine makes no clinical claim.
- **Test runtime.** The RAG tests need the downloaded model (they are skipped otherwise) and add about 5 minutes, mostly index builds.

## 9. Not done (out of scope, awaiting approval)

- LLM provider adapters and integration;
- the conversational agent loop;
- the HTTP API;
- the frontend;
- any experiment execution.

**Housekeeping:** the temporary bge-base copy used for the model comparison (436 MB, kept outside both projects) has been deleted.
