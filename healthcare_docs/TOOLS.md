# Research tools (Stages 2–3)

All tools are **read-only**. They read the original project only through the sandbox
(`securefl_agent/sandbox.py`), make no network calls, run no subprocesses, write nothing
into the original project and never execute experiments. Every call goes through
`ToolRegistry.invoke(name, arguments)`, which validates arguments (unknown fields rejected),
records the call in the audit log and returns a `ToolResult`:

```json
{"tool": "...", "call_id": "...", "ok": true, "data": {...},
 "sources": [{"path": "FINAL_RESULTS.csv", "sha256": "..."}],
 "warnings": [], "notes": [], "error": null}
```

Error types: `invalid_arguments`, `unknown_tool`, `access_denied`, `data_unavailable`,
`data_invalid`, `invalid_request`, `tool_timeout` (Stage 4: a call given a timeout did not finish), `index_mismatch` (Stage 3: the knowledge index was built with a
different embedding model or chunking; an explicit rebuild is required), `internal_error` (no
traceback or internal detail exposed).
Row-level citations use `FILE#L<line>`; document citations use `FILE#L<start>-L<end>`.

| # | Tool | Main arguments | What it returns |
|---|---|---|---|
| 1 | `get_project_status` | `include_provenance_check` | Release run counts by experiment, dataset name, independent-verification results, campaign log status, reproducibility re-runs, and the original provenance gate (run read-only in-process) |
| 2 | `get_experiment_results` | `experiment`, `aggregator`, `attack`, `partition`, `seed`, `run`, `include_run_record`, `limit` | Per-run final metrics from `FINAL_RESULTS.csv` with line citations; optionally the run's `summary.json` / `run_status.json` (attacker identities omitted) |
| 3 | `compare_aggregation_algorithms` | `experiment`, `attack`, `metric` (accuracy / macro_f1), `n_malicious`, `condition` | Per-arm statistics and all seed-paired contrasts (mean diff in pp, SD, Cohen's d_z, exact sign-flip p). For E1-4 accuracy: recomputes the 12 confirmatory contrasts and Holm, and cross-checks `AGGREGATOR_COMPARISON.csv` |
| 4 | `analyse_model_metrics` | `run`, `drop_threshold_pp`, `compare_to_clean` | Per-round metrics, final and best round, accuracy drops, convergence heuristics, anomalies (near-chance, final far below best, F1 gap, inconsistency with the release table), degradation vs the matched clean run |
| 5 | `analyse_malicious_client_impact` | `experiment`, `attack`, `aggregator`, `evaluation_only_ground_truth`, `run` | Attack parameters from the run config, impact vs clean per arm (cross-checked with `ATTACK_ANALYSIS.csv`), targeted flip rate; selection of malicious clients **only** when `evaluation_only_ground_truth=true`, labelled as such |
| 6 | `retrieve_research_documents` | `query`, `top_k`, `documents` | Verbatim document sections ranked by lexical BM25, with file, heading path and exact line range |
| 7 | `search_experiment_logs` | `query` (literal), `logs`, `run`, `case_sensitive`, `max_results` | Matching log lines with file and line number |
| 8 | `generate_experiment_summary` | `experiment` | Cell table, descriptive findings, variability flags, identical-outcome flags, and a consistency check against `reports/protocol_v2/cell_summary.csv` |
| 9 | `propose_experiment_configuration` | `aggregator`, `attack`, `partition`, `malicious_fraction`, `f_assumed`, `multi_krum_m`, `seed`, `rounds`, `num_clients`, `dirichlet_alpha`, `run_name` | A config built from a release template, its diff, validation result, expected metrics and related release evidence. **Returned only; never saved or run** |
| 10 | `validate_experiment_configuration` | `config` (≤ 32 KiB, depth ≤ 6) | Original `validate_config`, Krum/Multi-Krum feasibility, missing `f_assumed` (oracle-f) error, attackers > f warning, frozen/unsafe output folders, existing run names, protocol-v2 comparability |
| 11 | `generate_research_report` | `experiments`, `sections`, `include_client_selection`, `format` (markdown / json), `title` | Report with a clinical-use disclaimer, tables, findings, verbatim limitations and a sources table with SHA-256 of every file used. **Returned only; not written** |
| 12 | `search_knowledge_base` (Stage 3) | `query` (2–1000 chars), `top_k` (1–20), `mode` (hybrid / vector / bm25), `source_types`, `experiment`, `path_prefix` (`research/` or `reports/protocol_v2/`), `allow_lexical_fallback` | Verbatim passages from the local RAG index with `path#Lx-Ly` citations, source SHA-256, heading, chunk id, scores, `stale` and `instruction_flags`; `evidence_found=false` with a no-evidence message when nothing passes the relevance threshold. Passages are **untrusted data**. Never builds the index (`data_unavailable` if not built). See `RAG_ARCHITECTURE.md` |

## Approved files (sandbox allow-list)

Matched segment by segment (`*` never crosses `/`), case-sensitive, regular files only,
no links or junctions, ≤ 25 MB:

- Release tables: `FINAL_RESULTS.csv`, `AGGREGATOR_COMPARISON.csv`, `ATTACK_ANALYSIS.csv`,
  `CLIENT_SELECTION_ANALYSIS.csv`
- Documents: 16 root Markdown files (README, METHODOLOGY, EXPERIMENTAL_PROTOCOL,
  FINAL_RESEARCH_PAPER, RESEARCH_FINDINGS, RESULTS_ANALYSIS, FINAL_STATISTICAL_ANALYSIS,
  LIMITATIONS, SYSTEM_ARCHITECTURE, REPRODUCIBILITY, REPRODUCIBILITY_GUIDE,
  MULTI_KRUM_PARAMETER_DECISION, FINAL_VERIFICATION_REPORT, PROJECT_COMPLETION_AUDIT,
  API_DOCUMENTATION, CHANGELOG), `research/*.md`, `research/REFERENCES.bib`
- Analysis: `reports/protocol_v2/*.csv`, `reports/protocol_v2/analysis_overview.json`,
  `reports/protocol_v2/campaign_console.log`, `reports/FINAL_INDEPENDENT_VERIFICATION.json`,
  `reports/SOURCE_REVISION_MANIFEST.json`, `configs/protocol_v2/manifest.json`
- Run records: `{results_v2, results_v2_pairs, results_v2_sensitivity, results_v2_repro}/<run>/`
  `{config.json, summary.json, metrics.csv, round_diagnostics.jsonl, run_status.json}`

Not readable: dataset bytes (`data/`), source code (except the two modules below), `.git`,
`.env*`, historical `results/` and every other path.

## Original code used

`src/securefl/validation.py` and `src/securefl/provenance.py` (both standard-library only) are
loaded from their file paths with bytecode writing disabled. No other original module is
imported. The Krum feasibility rule is re-implemented (the original module imports torch) and
tested against the same inequalities.

## Audit log

`<AGENT_DATA_DIR>/audit/tool_calls.jsonl` (default `healthcare_extension/var/`, git-ignored),
one JSON line per call: `ts_utc`, `call_id`, `actor`, `tool`, `arguments` (strings truncated to
300 characters), `ok`, `error_type`, `duration_ms`, `sources`.

## Use by the agent (Stage 4)

The Claude agent calls these tools through the same `ToolRegistry.invoke` path, with a per-call
timeout and the actor `agent:<hashed conversation id>`. See `AGENT_TOOLS.md`.
