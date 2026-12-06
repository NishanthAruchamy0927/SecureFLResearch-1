# Changelog

All notable changes since the published baseline. Dates are in UTC. The branch is `completion/research-release`.

## [0.3.0] — 2026-12-06 — research-completion release (not yet pushed)

### Fixed
- **Provenance gate failed on every checkout.** The source manifest now uses schema 2 and hashes text files with CRLF normalised to LF. `.gitattributes` was added. The stale baseline manifest is archived as `reports/SOURCE_REVISION_MANIFEST_PRE_PROTOCOL_V2_2026-12-06.json`, not deleted. (`f322b4b`, `1ace30f`)
- **36 tests failed in a fresh checkout**, although the baseline reported 299/299. The cause was the provenance gate above. (`f322b4b`)
- **C1/C2 counterfactual audit findings M-1 to M-5 and L-1:**
  - pair records are now bound to an execution id;
  - pair verification checks the chain of round hashes and the summary;
  - interrupted pairs are marked, and a reconcile step was added;
  - negative tests, real-trainer tests and order-invariance tests were added;
  - the pair manifest now checks that it owns the bytes it lists. (`f322b4b`)
- **Client RNG depended on client order.** Each client now has its own seeded stream (`run.rng_scheme: per_client_stream`). (`f322b4b`)
- **API: cancelled runs were reported as completed or failed, and a cancelled queued run still started.** Both are fixed and tested. (`239307d`)
- **Dashboard: the Provenance page crashed** when the API returned changed-file records as objects. The API now returns paths as strings, and every page has an error boundary. (`54d9b15`)

### Added
- **Protocol v2.0** (`EXPERIMENTAL_PROTOCOL.md`), frozen before any run. It defines:
  - 10 rounds, 10 clients and full participation;
  - `f_assumed = 2` and Multi-Krum `m = 6` in every arm, clean or attacked;
  - a 55k/5k/10k train/validation/test split;
  - hypotheses, primary metric, statistical tests and Holm correction, all fixed in advance;
  - 314 generated configs with a SHA-256 manifest (`configs/protocol_v2/`), and the campaign runner `scripts/run_protocol_v2.py`, which resumes after interruptions and never overwrites results. (`d3f4304`)
- **Validation split** and per-round validation metrics, plus one consolidated per-round metrics row. (`f322b4b`)
- **`round_diagnostics.jsonl`** for every run: Krum scores, client update norms, selections, malicious participation, and global-state hashes. (`f322b4b`)
- **Explicit `federation.f_assumed`**, validated in the config. C1/C2 pairs require it. (`f322b4b`)
- **Analysis pipeline** `scripts/analyze_protocol_v2.py`:
  - exact paired sign-flip permutation tests with Holm correction over 12 confirmatory comparisons;
  - bootstrap and t confidence intervals, and Cohen's d_z;
  - attack impact, selection analysis, pair summary and a reproducibility check;
  - 10 figures as PNG and PDF. (`239307d`, `900bb16`)
- **API endpoints:**
  - `POST /api/runs/custom` (parameterised runs, validated, config written outside the manifest scope);
  - `GET /api/runs/{id}/log`;
  - `GET /api/experiments/{name}/rounds`, `/files` and `/files/{filename}`;
  - `GET /api/provenance`, `/api/analysis`, `/api/analysis/rounds`, `/api/figures/{filename}`, `/api/campaign` and `/api/algorithms`. See `API_DOCUMENTATION.md`. (`239307d`)
- **Dashboard rebuilt as nine pages:** Overview, Architecture, Configuration, Simulation, Attacks, Comparison, Results, Provenance and Documentation. Every number comes from the API, there is a dark navy theme and a light theme, and the chart colours were checked for colour-vision deficiency. (`54d9b15`)
- **Tests:** `tests/test_protocol_v2_units.py`, `tests/test_simulation_integration.py`, `tests/test_api_v2.py` and `tests/test_analysis_v2.py`.
- **`requirements.lock.protocol_v2.txt`**, the exact environment the campaign ran in (torch 2.11.0+cu128). (`900bb16`)
- **`scripts/capture_ui_screenshots.sh`**, which captures every dashboard page with headless Chrome.
- **Documents:**
  - `PROJECT_COMPLETION_AUDIT.md`
  - `API_DOCUMENTATION.md`
  - `REPRODUCIBILITY_GUIDE.md`
  - `RESULTS_ANALYSIS.md`
  - `FINAL_TEST_REPORT.md`
  - `FINAL_RESEARCH_PAPER.md`
  - this changelog

### Changed
- Frontend dependencies are pinned to exact versions, and the package version is 0.3.0. The Vite `/api` proxy also applies to `vite preview`.
- `pyproject.toml` has a new `analysis` extra (matplotlib).
- `research/EXPERIMENTAL_PROTOCOL.md` (v1.1) is marked as superseded by v2.0.

### Documented, not changed
- Historical runs in `results/` (3 rounds, f set from the true attacker count, no validation split) are kept as they are. They are labelled as historical and no claim relies on them.
- The baseline lock file pins torch 2.15.0. The campaign used 2.11.0+cu128, and both lock files are kept.
- `EXPERIMENTAL_PROTOCOL.md` states 312 configs; there are 314. A dated erratum was appended.
- Ruff reports 50 findings on the baseline and 56 now. The new ones are style-only, in source files frozen for the experiment, and were left unchanged so the code stays byte-identical to the revision that produced the results.

## [0.1.0] — baseline `6f74a1c`
The initial published project: the simulator, FedAvg, FedProx, Krum and Multi-Krum, the attacks, the C0–C3 counterfactual framework, the FastAPI backend, a single-page dashboard, and 3-round historical experiments.
