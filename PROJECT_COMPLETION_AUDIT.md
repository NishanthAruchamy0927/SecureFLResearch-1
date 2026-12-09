# Project Completion Audit — SecureFLResearch

**Date:** 2026-12-06
**Baseline audited:** commit `6f74a1c` ("Initial SecureFLResearch project baseline"), the published state of `samiksha006/SecureFLResearch`.
**Work branch:** `completion/research-release` (local only, not pushed).
**Scope:** MNIST; FedAvg, Krum and Multi-Krum; scaling, sign-flip and label-flip attacks.

This document records what was found **before** any change was made, how severe each problem is, and what happened to it. Every finding was reproduced in a fresh checkout of `6f74a1c` or read directly from its files. Findings that are still open are marked **OPEN**.

Status values: **Resolved** (fixed and covered by a test or a check), **Mitigated** (the problem stays in historical artefacts, but new work is not affected), **Documented** (cannot be fixed without rewriting history, so it is disclosed), **OPEN**.

---

## 1. Summary

| Severity | Count | Resolved | Mitigated / Documented | Open |
|---|---|---|---|---|
| Critical | 3 | 2 | 1 | 0 |
| High | 6 | 5 | 1 | 0 |
| Medium | 9 | 8 | 1 | 0 |
| Low | 6 | 4 | 1 | 1 |

The baseline's headline claims are **not reproducible as stated**:

- the test suite does not pass 299/299 in a fresh checkout;
- the source-provenance gate fails on every checkout;
- the historical experiment results come from a design with three confounds (3 rounds, f set from the true attacker count, no validation split).

The historical results are kept unchanged as evidence. The completed project's findings come from a new frozen protocol (`EXPERIMENTAL_PROTOCOL.md`, v2.0), run from a fixed commit.

---

## 2. Critical findings

### C-1. The claimed "299 passed" test result is not reproducible — **Resolved**
- **Evidence:** `reports/SOURCE_DATASET_REPRODUCIBILITY_REPORT.md:143` states `299 passed, 0 failed`. In a fresh clone of `6f74a1c`, `pytest -q` gave **263 passed, 36 failed** (299 collected).
- **Cause:** the failures come from the provenance gate (C-2). Every test that runs an experiment first checks the source manifest, and that check fails on a checkout whose line endings differ from the machine that created the manifest.
- **Resolution:** commit `f322b4b` adds `.gitattributes` and source-manifest schema 2, which hashes text files with CRLF normalised to LF. The current suite result is in `FINAL_VERIFICATION_REPORT.md` (see R-5 in §8). The historical report is **not** edited. This audit is the correction record.

### C-2. The source-provenance gate fails on every checkout (H-1 regression) — **Resolved**
- **Evidence:** the verifier found **171 changed hashes** and **1 unmanifested file** (`GITHUB_FINAL_STAGING_AUDIT.md`). Of the 171 hashes:
  - 30 match the LF bytes;
  - 101 match a CRLF re-encoding;
  - 70 match neither, meaning the file content changed after the manifest was created.
- **Impact:** the "stale manifest" finding H-1, which the baseline reported as fixed, was back in the published state. No run started from the published repository could prove its source revision.
- **Resolution:**
  - Schema-2 manifest with line-ending normalisation (`src/securefl/provenance.py`).
  - Manifest regenerated at commit `1ace30f`; the stale baseline manifest is archived, not deleted.
  - The protocol-v2 campaign runs from a separate frozen worktree at `1ace30f`, so its gate checks stay valid while this tree is edited.
  - The main tree's manifest is regenerated at release with `--preserve-existing`.

### C-3. Historical Krum/Multi-Krum runs set f from the true number of attackers — **Documented**
- **Evidence:**
  - Baseline `src/securefl/server/simulation.py` uses `assumed_count = len(participating_malicious) if f_assumed is None else f_assumed`.
  - No historical config sets `federation.f_assumed`. For example, `configs/mnist_multi_krum_clean_seed43.yaml` has only `aggregator: multi_krum` and `m: null`.
- **Impact:**
  - Under attack, the defence was told exactly how many attackers there were. That is oracle knowledge, so it inflates robustness.
  - In clean runs f = 0, so Krum and Multi-Krum ran with a different neighbourhood size and a different Multi-Krum m from the attacked runs.
  - Clean-versus-attacked contrasts for Krum and Multi-Krum therefore mix two changes: the attack and the aggregator parameters.
  - Historical `summary.json` files do not record `assumed_byzantine_count` or `m`, so the values used cannot be recovered from the artefacts alone.
- **Resolution:**
  - `f_assumed` is now a validated config key (`src/securefl/validation.py`). C1/C2 pair validation requires it to be set explicitly.
  - Protocol v2 fixes `f_assumed = 2` and `m = 6` for all arms, clean and attacked.
  - The historical results stay in `results/` unchanged. The dashboard labels them "historical — published 3-round baseline (pre-v2; f inferred)"; no claim relies on them.

---

## 3. High findings

### H-1. Only 3 training rounds in historical experiments — **Mitigated**
All historical configs use `training.rounds: 3`. Results after 3 rounds show early transients, not converged behaviour. Protocol v2 uses 10 rounds, fixed before any v2 run (`EXPERIMENTAL_PROTOCOL.md` §5). Historical runs are kept.

### H-2. No validation split; the test set was the only held-out data — **Resolved**
The baseline reported `validation_samples: 0`. Commit `f322b4b` adds a deterministic split of 55,000 training, 5,000 validation and 10,000 test samples (`src/securefl/data/splits.py`; `data.validation_size` and `data.validation_seed`). It also records validation loss and metrics every round.

### H-3. Dataset byte identity was not part of run provenance — **Resolved**
A baseline remediation report covered this. It is kept in v2: each run records the MNIST file hashes, and the runner refuses to start if they do not match (`reports/SOURCE_DATASET_REPRODUCIBILITY_REPORT.md`; dataset identity reuse in `d3f4304`).

### H-4. Client RNG depended on client order — **Resolved**
Clients drew from one shared generator, so a client's training randomness changed when another client was added, removed or reordered. `run.rng_scheme = per_client_stream` gives each client its own stream, which matched-seed comparisons require (`f322b4b`, `tests/test_protocol_v2_units.py`).

### H-5. Historical metrics files split one round across two rows — **Documented**
Historical `metrics.csv` writes the selection row and the evaluation row separately (for example `1,[3],,,` followed by `1,,0.6516,…`). Naive readers count rounds twice or see empty metrics. v2 writes one consolidated row per round plus `round_diagnostics.jsonl`. The API reads both formats.

### H-6. Protocol inventory count is off by two — **Resolved (erratum)**
`EXPERIMENTAL_PROTOCOL.md` says 312 generated YAML files. `configs/protocol_v2/` holds **314**: 60 main IID, 60 main IID extension, 60 non-IID, 54 pairs, 54 fraction sensitivity, 24 m sensitivity and 2 reproducibility checks. The two reproducibility configs were added after the count was written. A dated erratum is appended to the protocol. The original sentence is kept.

---

## 4. Medium findings

| ID | Finding | Status |
|---|---|---|
| M-1 | C1/C2 pair records were not bound to an execution id, so records from different executions could be combined | Resolved (`f322b4b`) |
| M-2 | Pair verification did not check the chain of round hashes or the summary against the records | Resolved (`f322b4b`) |
| M-3 | An interrupted pair left partial records with no reconcile step | Resolved: interruption marker plus `reconcile` (`f322b4b`) |
| M-4 | No negative tests for tampered pairs | Resolved (`tests/test_simulation_integration.py`) |
| M-5 | Pair tests used a stub trainer only | Resolved: real-trainer and order-invariance tests |
| M-6 | Baseline API: cancelling a running job was later overwritten as `completed`/`failed` by the worker thread, and a cancelled queued job still ran | Resolved (`239307d`, `tests/test_api_v2.py`) |
| M-7 | Baseline API offered no way to build a run from parameters, read logs incrementally, list run files, or check provenance | Resolved: new endpoints, see `API_DOCUMENTATION.md` |
| M-8 | The baseline dashboard was a single 951-line `App.tsx` with no page structure; much of it was descriptive text, not data | Resolved: nine pages backed by API data (`54d9b15`) |
| M-9 | `requirements.lock` pins torch 2.15.0; the machine that ran v2 uses torch 2.11.0+cu128 | Documented: the actual environment is frozen in `requirements.lock.protocol_v2.txt` |

M-1 to M-5 are the findings of `reports/COUNTERFACTUAL_INDEPENDENT_AUDIT.md`. A dated status note was added to `reports/COUNTERFACTUAL_REMEDIATION_PLAN.md`.

---

## 5. Low findings

| ID | Finding | Status |
|---|---|---|
| L-1 | The pair manifest did not check that it owned the bytes it listed | Resolved (`f322b4b`) |
| L-2 | A sentence overstated what the counterfactual shadow shows | Already corrected in the baseline; status note added |
| L-3 | The C2 shadow aggregate is hashed but never evaluated, so influence can be shown only as hash inequality or selection difference, not as an accuracy effect | Documented as a scope limit in the paper and the dashboard |
| L-4 | `ruff check` gives 50 findings on the baseline and 56 on the current tree; the 6 new ones are style-only, in frozen `src`/runner files | Documented: left unchanged so the code stays byte-identical to the experiment revision. CI does not run ruff |
| L-5 | Frontend dependencies used `^` ranges | Resolved: exact versions pinned (`frontend/package.json`) |
| L-6 | There is no external provenance anchor (signed tag or timestamp) for the frozen experiment commit | **OPEN**: needs the repository owner to sign and push a tag |

---

## 6. What was deliberately not changed

- `results/` (63 historical run directories) and every historical report under `reports/` are untouched.
- The published baseline commit and its manifest are preserved; the stale manifest is archived, not deleted.
- No research parameter was changed after v2 configs were generated (`configs/protocol_v2/manifest.json` holds SHA-256 values for all 314 files).
- Nothing has been pushed to GitHub.

## 7. Where each fix is verified

| Area | Verification |
|---|---|
| Tests | `FINAL_VERIFICATION_REPORT.md` |
| Provenance and dataset identity | `GET /api/provenance`; the Provenance page; `scripts/create_source_manifest.py --verify` |
| Statistics code | `tests/test_analysis_v2.py` |
| API | `tests/test_api_v2.py` |
| Experiments | `reports/protocol_v2/run_log.csv`; `RESULTS_ANALYSIS.md` |
| Campaign numbers (independent re-derivation) | `scripts/verify_final_results.py` |

---

## 8. Release-completion audit — 2026-12-09

A second, independent pass over the repository at `9331fac`. Every earlier finding above was re-checked against artefacts rather than taken from this document: the campaign claims by `scripts/verify_final_results.py` (15/15 checks, `reports/FINAL_INDEPENDENT_VERIFICATION.json`), the code findings by the test suite. All earlier statuses hold; L-6 remains open.

### 8.1 New findings

| ID | Severity | Location | Problem | Why it matters | Correction | Verification | Status |
|---|---|---|---|---|---|---|---|
| R-1 | High | `src/securefl/counterfactual_pair.py` (`_validate_run_artifacts`) | Dataset-root check resolved the configured relative root (`data/raw`) against the **current** working directory. Pairs produced in the frozen worktree `D:\SecureFLResearch-exp` therefore reconciled as `completed_but_artifacts_changed` from any other checkout. | All 27 E6 pairs looked tampered with when re-validated from the main repository; the C1/C2 evidence could not be re-verified independently. | `dataset_root_matches()`: absolute roots must match exactly; relative roots must match the tail of the recorded absolute root. Byte identity is still enforced by `dataset_manifest_sha256`. Artefact reports now record the root the run actually used. | `tests/test_release_regressions.py` (5 tests incl. a real pair); `reconcile-pair` on all 27 manifests → 27/27 `completed`; verifier V15 | Resolved |
| R-2 | Medium | `configs/pilot_mk_m6/manifest.json` | Manifest hashes were computed from CRLF bytes (generator used `Path.write_text` on Windows); `.gitattributes eol=lf` checks the YAML out as LF, so a byte-hash check fails for all 8 configs and the generator. | A careful runner would refuse to run the pilot; a careless one would skip the check. | Verified the configs are the generator's output (regenerated in a scratch directory: hashes match the manifest, YAML semantically identical). `scripts/run_pilot_mk_m6.py` accepts exactly the raw, CRLF or LF encoding of the same text and logs which matched. The manifest is left unchanged. | `tests/test_release_regressions.py::test_manifest_match_*`; run log column `manifest_match_encoding` | Resolved |
| R-3 | High | `configs/pilot_mk_m6/`, `results_pilot_mk_m6/` | The 8-run Multi-Krum *m* = 6 pilot was configured (`status: configured_not_executed`) but never run; its output root did not exist. | An unexecuted pilot had been carried in reports as pending evidence. | Executed all 8 runs through the provenance-gated CLI. | `reports/PILOT_MK_M6_RUN_LOG.csv`, `reports/PILOT_MK_M6_RESULTS.csv`, `FINAL_STATISTICAL_ANALYSIS.md` §8 | Resolved: 8/8 runs completed |
| R-4 | High | `README.md`, `CHANGELOG.md`, `src/securefl/api.py`, `research/REFERENCE_VERIFICATION_2026-12-06.md` | `FINAL_RESEARCH_PAPER.md` was referenced as the paper but did not exist; `research/MANUSCRIPT.md` is a 43-line outline of the superseded 3-round baseline. | The project's main research deliverable was missing while documents pointed to it. | Wrote the paper from verified results only; built DOCX and PDF with `scripts/build_paper.py`. `research/MANUSCRIPT.md` kept as a historical draft. | Every table value checked against `reports/protocol_v2/*.csv` and the release CSVs | Resolved |
| R-5 | Medium | `README.md`, `PROJECT_COMPLETION_AUDIT.md` §2/§7, `REPRODUCIBILITY_GUIDE.md`, `src/securefl/api.py` | `FINAL_TEST_REPORT.md` was referenced as the test record but did not exist. | Test claims could not be traced. | Created `FINAL_VERIFICATION_REPORT.md` (commands, counts, warnings, build results); references updated; the API document list points to it. | Link check; `/api/reports` lists it | Resolved |
| R-6 | Medium | `scripts/` | The analysis tables were the only source of every reported number; no independent re-derivation existed. | A bug in the analysis script would propagate unnoticed into every document. | `scripts/verify_final_results.py`: 15 checks from raw run records (provenance, dataset bytes, split, config hashes, attack activation, selection correctness, FedAvg weights, hash chains, finiteness, cell statistics, exact tests, Holm, selection counts, pair re-validation). | 15/15 pass | Resolved |
| R-7 | Medium | `frontend/src/` | The dashboard had 9 pages; Research Objectives, Client Analysis and Performance Dashboard were missing. | Required views of the research were absent. | Added three API-backed pages (verdicts recomputed from the confirmatory table; per-client selections, scores and norms from round diagnostics; performance heat table from `cell_summary`). | `npm run typecheck`, `npm run build`, browser check (`FINAL_VERIFICATION_REPORT.md`) | Resolved |
| R-8 | Low | `src/securefl/aggregators/aggregation.py` (`fedavg`) | No guard against NaN/inf **tensor values** (weights are validated). A non-finite client model propagates into the FedAvg average. | Robustness of the baseline aggregator to corrupted numerics. | Not changed: the hashed experiment source is kept byte-identical to the campaign revision. Behaviour pinned by characterisation tests; Krum/Multi-Krum shown to exclude a single non-finite update; every v2 run verified finite (V11). | `tests/test_release_regressions.py` | Documented (`LIMITATIONS.md` §13) |
| R-9 | Low | `research/REFERENCE_VERIFICATION_2026-12-06.md` | Yin et al. (ICML 2018) authors listed as "Yin, Chen, **Kannan**, Bartlett"; Kannan is the given name of Kannan Ramchandran. | Citation accuracy. | Paper cites D. Yin, Y. Chen, K. Ramchandran, P. Bartlett; a dated correction note is appended to the verification record. | — | Resolved |
| R-10 | Low | `PROJECT_COMPLETION_TRACKER.md` | Dated 2026-12-05; still reports 75.4% and "no full MNIST experiment", contradicted by the executed campaign. | Misleading status record. | Superseded banner added; content kept. | — | Resolved |
| R-11 | Low | repository root | The release tables `FINAL_RESULTS.csv`, `AGGREGATOR_COMPARISON.csv`, `ATTACK_ANALYSIS.csv`, `CLIENT_SELECTION_ANALYSIS.csv` did not exist. | Deliverables. | Written by the verifier from raw records. | V12–V14 | Resolved |
| R-12 | Low | `frontend/package.json` | No type-check script, no linter, no component or browser tests configured. | Frontend quality gates. | `typecheck` script added (TypeScript strict). A linter and component tests were **not** added (would need new dependencies); recorded as an open item. | `npm run typecheck` | Partly resolved |
| R-13 | Low | `.gitignore` | Separate tool environments (`.venv-docs/`) and generated paper intermediates were not ignored. | Accidental commits of environments. | Patterns added. | `git status` | Resolved |
| R-14 | Low | `tests/test_api.py` | Two API tests encoded the state "*m* = 6 pilot not executed" (only *m* = 8 pilot runs; *m* = 6 config runnable). After the pilot ran, both failed (first full run: 383 passed, 2 failed). | State-dependent tests would block the suite once the pilot evidence exists. | Tests assert the exact *m* = 6 run names and the exact overwrite-refusal message when the pilot output exists, and the original expectations when it does not. No assertion removed. | `python -m pytest -q` (`FINAL_VERIFICATION_REPORT.md` §2) | Resolved |

### 8.2 Open items after this pass

- **L-6** (external provenance anchor): needs the repository owner to sign and push a tag.
- **R-12** (frontend linter and component tests): not configured.
- **Adaptive attacks**: outside the frozen protocol; listed as future work, not a defect.
