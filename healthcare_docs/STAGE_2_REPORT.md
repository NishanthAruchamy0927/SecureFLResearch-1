# Stage 2 report: read-only research intelligence foundation

Date: 2026-12-17. Scope approved: read-only data layer, filesystem sandbox, the 11 research
tools, audit log, tests; separate Git repository. Out of scope (not done): external LLM,
RAG embeddings, API server, frontend, experiment execution.

## Git
`git init -b main` in `D:\SecureFLResearch-healthcare\` only. The original repository was not
touched (working tree clean, HEAD `2ec1c713…` unchanged). Nothing has been committed yet.

## Created (Stage 2)
```
healthcare_extension/src/securefl_agent/
  errors.py            error types with stable codes
  sandbox.py           read-only allow-list sandbox, source recorder (path -> sha256)
  data.py              typed, validated loaders for release tables and run records
  stats.py             pure-Python statistics matching scripts/analyze_protocol_v2.py
  original.py          loads src/securefl/{validation,provenance}.py read-only, no bytecode
  audit.py             append-only JSONL audit log
  tools/__init__.py    the 11 tool specs + build_registry()
  tools/base.py        ToolInput/ToolResult/ToolRegistry: validation, auditing, error mapping
  tools/types.py       allowed argument values, evidence levels
  tools/analysis.py    tools 2, 3, 4, 5, 8
  tools/documents.py   tools 6, 7 (BM25 lexical retrieval, literal log search)
  tools/configs.py     tools 9, 10
  tools/status.py      tool 1
  tools/report.py      tool 11
healthcare_extension/tests/
  conftest.py, test_sandbox.py, test_stats.py, test_tools_real.py,
  test_tools_inputs_and_failures.py, test_security.py, test_original_integrity.py
healthcare_docs/TOOLS.md, healthcare_docs/STAGE_2_REPORT.md
```
Changed (extension files only): `pyproject.toml` (adds `pydantic>=2.7,<3`),
`requirements-dev.lock.txt`, `README.md`, `healthcare_docs/ENVIRONMENT.md`, `healthcare_docs/README.md`.

## Results the tools reproduce from raw records
| Check | Result |
|---|---|
| 12 confirmatory contrasts incl. Holm (`AGGREGATOR_COMPARISON.csv`) | 12 / 12 match |
| Cell means vs `reports/protocol_v2/cell_summary.csv` | 0 mismatches (E1-4: 12, E5: 12, E7a: 18, E7b: 8 cells checked; E6 pairs and repro skipped: that table has no condition column) |
| Attack degradation vs `ATTACK_ANALYSIS.csv` (E1-4) | all match, e.g. FedAvg under scaling 29.914 % mean, 64.666 pp degradation |
| Identical-outcome flags | Krum and Multi-Krum identical across attacks in E1-4 (the documented case, FINAL_STATISTICAL_ANALYSIS.md §6), also flagged in E7a and E7b |

## Tests
`pytest -q` in `healthcare_extension`: **147 passed, 1 skipped** (symlink creation needs admin
rights on Windows; the equivalent junction test runs and passes). `ruff check .`: all passed.

| Area | Tests |
|---|---|
| All 11 tools on real data, numerical accuracy vs published tables and raw CSV rows | test_tools_real.py |
| Statistics vs hand-computed values | test_stats.py |
| Sandbox: traversal, absolute/drive/UNC/backslash paths, NUL, non-approved files, case, `*` scope, size limit, links and junctions, no mutating API | test_sandbox.py |
| Malformed input (23 cases), non-object args, unknown tool, oversize args, missing files, corrupt CSV/JSON, injected inconsistency, no traceback leakage | test_tools_inputs_and_failures.py |
| No network, no subprocess, no writes to the original, audit trail, no state-changing tools, no bytecode written to the original | test_security.py |
| Original project hashes = Stage 0 manifest | test_original_integrity.py |

## Original project integrity (after all Stage 2 work)
| Check | Result |
|---|---|
| File hashes | 2,688 / 2,688 match; aggregate `8fa604eb…ad345138`; 0 added / removed / changed |
| Git | clean; HEAD unchanged |
| Provenance gate | `valid: true`, 567 files |
| Original test suite | 385 passed (1 pre-existing deprecation warning) |
| Original `.venv` and `src/**/__pycache__` | 0 files modified |

## Issues found and fixed during the stage
- `get_experiment_results` initially returned `designated_malicious_clients` without the
  evaluation-only label: removed from that tool.
- Convergence measure was misleading for collapsing runs; redefined as "stays within 1 pp of
  final from round r", and a "final far below best round" anomaly added.
- Exact p-values were being rounded to 6 decimals: p-values are now kept exact.
- Output-folder check rejected every `results*` name: replaced by an explicit list of the frozen
  result trees, plus rejection of absolute and `..` paths.
- `list_run_dirs` listed Windows junctions (reads through them were already refused): junctions
  and symlinks are now skipped.
- `get_project_status` failed when a run summary was missing: now degrades with a warning.

## Known limitations
- Document retrieval is lexical (BM25). It misses paraphrases with no shared words; embeddings
  are a later stage. Relevance was tested on 3 known queries only.
- Tools take structured arguments; natural-language understanding comes with the LLM stage.
- Convergence and anomaly rules are heuristics with fixed thresholds (1 pp drop, 5 pp, near
  chance ≤ 15 %), not statistical tests.
- The Krum feasibility rule is re-implemented (the original module imports torch); it mirrors
  `check_krum_feasibility` but is not the same code.
- `get_project_status` with the provenance check hashes the original source tree in-process
  (read-only, about a second).
- The audit log is local and not tamper-evident; there is no user authentication yet
  (actor is always `local`).
- Only release runs (`FINAL_RESULTS.csv`) are analysed; historical `results/` runs and pilots are
  outside the allow-list.
- All data is MNIST; nothing here is clinical evidence.
