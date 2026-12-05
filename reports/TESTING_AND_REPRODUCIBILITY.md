# Testing and Reproducibility Report

**Audit date:** 2026-12-05  
**Working copy:** `D:\SecureFLResearch_v2`  
**Original project:** `D:\SecureFLResearch_recovered_20261128` (not modified)  
**Test environment:** Windows, Python 3.11.9, project `.venv`

## Counterfactual integration test results

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_counterfactual.py tests\test_simulation_integration.py tests\test_validation.py -q
```

Result: **72 passed**. The targeted tests cover C0-C3 execution/configuration, C2 replay and
trajectory preservation, identity-C1/C0 equality, real local training with synthetic data,
per-client deterministic streams and global RNG isolation, m=6 shadow selection, hashes,
failure records, and output collision protection.

## Full backend test results

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

| Collected | Passed | Failed | Skipped | Warnings | Runtime |
|---:|---:|---:|---:|---:|---:|
| 235 | 235 | 0 | 0 | 1 | 26.24 s |

The one warning is a Starlette deprecation warning: use of `httpx` with `starlette.testclient` is deprecated. No tests were skipped. The suite uses synthetic data for simulation tests and does not download datasets or launch research experiments.

The UI backend tests are included in this suite. There is no configured frontend unit/E2E test command. Browser checks were performed manually/programmatically against the local app; they are reported separately and are not counted as pytest tests.

## Frontend build

Command: `npm run build` from `frontend/`.

Result: passed. TypeScript project build and Vite production build succeeded. Vite emitted a non-fatal bundle-size warning: the minified JS chunk is about 742.72 kB, above the 500 kB advisory threshold.

## Reproducibility evidence checked

- Python runtime reported by the running API: 3.11.9.
- Counterfactual training seed: SHA-256-derived 64-bit value keyed by run seed, namespace,
  round and client ID. A local DataLoader generator controls shuffle order; Python, NumPy legacy
  and PyTorch CPU RNG states are isolated/restored per training call. CUDA isolation is wired for
  the selected device but GPU determinism was not tested.
- `requirements.lock.txt` exists and pins the captured Python environment; however, it contains an editable install with an absolute `D:\SecureFLResearch_v2` path. It is not a portable clean-environment lock without regeneration/adjustment.
- `frontend/package-lock.json` exists.
- `reports/DATASET_SHA256SUMS.txt`: all 8 listed raw MNIST file hashes matched current files on 2026-12-05.
- `configs/pilot_mk_m6/manifest.json`: all 8 YAML hashes matched; output status remains `configured_not_executed`.
- `reports/SOURCE_REVISION_MANIFEST.json` previously contained a self-entry and 9 stale/missing hash matches. The generator was corrected to exclude its own output. After all report edits, it was rerun and every listed file hash and the generator hash were checked; see the manifest verification below.
- Historical summaries do not uniformly preserve current source revision and full configuration metadata. The recovered project is not a Git repository, so historical commit provenance cannot be reconstructed.

## Experiment safety and execution

- Current pilot inventory: 26 `results_pilot/` directories containing 52 files; no files were changed by this audit.
- Revised m=6 output root has no run directories or run files.
- The local API reported 0 active runs after validation.
- No experiment, dataset download, dependency installation, or clean-venv rebuild was performed.

## Reproducibility blockers

1. Make the Python lock/install instructions portable and validate a clean setup only with approval to create/install in a disposable environment.
2. The C0-C3 software path is integrated and synthetic CPU-tested; run representative MNIST C0-C3 comparisons only after the fixed dataset split and protocol are reviewed and the user authorizes execution.
3. Record immutable protocol/config/source/dataset provenance for all future runs; historical source revisions remain unrecoverable.
4. Run the approved m=6 pilot only after explicit authorization, then produce a comparable confirmatory analysis.
5. Add frontend automated tests and durable job/process supervision before production use.

## Historical test records

Earlier counts recorded in older reports (234, 217, 204, 176, and 171) are historical only. The
fresh evidence is the 235-test full-suite run and 72-test targeted C0-C3 run above. Tests use
synthetic data for C0-C3 integration; they do not represent research runs or validate MNIST-level
scientific outcomes.

## Final manifest verification

The source-content manifest was regenerated after the final audit-report edits. Its listed paths were independently re-hashed, its generator SHA-256 matched the value in `configs/pilot_mk_m6/manifest.json`, and the manifest did not list itself. The manifest verification count and aggregate hash are part of the final audit output; no project result files were included in or changed by this step.

Verification result: **354 listed files, 0 missing or mismatched hashes, no self-entry**. The aggregate SHA-256 is recorded in `SOURCE_REVISION_MANIFEST.json`. The recorded Multi-Krum config-generator SHA-256 matched: `13b739aa969c1ea3aae57c80bfd79cc0e26f2244743d2bed7f541d124296b508`.
