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
- **Resolution:** commit `f322b4b` adds `.gitattributes` and source-manifest schema 2, which hashes text files with CRLF normalised to LF. The current suite result is in `FINAL_TEST_REPORT.md`. The historical report is **not** edited. This audit is the correction record.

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
| Tests | `FINAL_TEST_REPORT.md` |
| Provenance and dataset identity | `GET /api/provenance`; the Provenance page; `scripts/create_source_manifest.py --verify` |
| Statistics code | `tests/test_analysis_v2.py` |
| API | `tests/test_api_v2.py` |
| Experiments | `reports/protocol_v2/run_log.csv`; `RESULTS_ANALYSIS.md` |
