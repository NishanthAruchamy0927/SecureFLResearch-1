# Final Verification Report — release 1.0

**Date:** 2026-12-09. **Branch:** `completion/research-release`. **Machine:** Windows 11, CPU only, Python 3.12 (`.venv`), Node/npm (frontend).
This report replaces the never-written `FINAL_TEST_REPORT.md` (audit finding R-5). Every result below was observed on this date in the final working tree. Nothing is copied from an earlier report.

## 1. Commands and results

| # | Gate | Command | Result |
|---|---|---|---|
| 1 | Backend test suite | `python -m pytest -q` | **385 passed, 0 failed**, 1 warning (Starlette: `httpx` with `starlette.testclient` is deprecated) |
| 2 | Release regression tests | `python -m pytest tests/test_release_regressions.py -q` | 15 passed (part of #1) |
| 3 | Independent re-derivation of every reported number | `python scripts/verify_final_results.py` | **15/15 checks passed** (V1–V15); `reports/FINAL_INDEPENDENT_VERIFICATION.json`. The four release CSVs it writes are byte-identical across reruns |
| 4 | Source provenance gate | `python scripts/create_source_manifest.py --verify` | `valid: true`, no missing, changed or unexpected files |
| 5 | Frontend type check (TypeScript strict) | `npm --prefix frontend run typecheck` | Exit 0, no diagnostics |
| 6 | Frontend production build | `npm --prefix frontend run build` | Built; 2,822 modules; JS 810.20 kB (233.82 kB gzip), CSS 37.45 kB |
| 7 | Dashboard in a browser | API on `127.0.0.1:8000`, `vite preview` on `:4173`, headless Edge | All 12 pages load with API data (dark theme). The three new pages were also checked in the light theme and at a true 390 px width. Screenshots: `reports/ui_screenshots/01_overview_dark.png` … `12_documentation_dark.png` |
| 8 | Paper build | `python scripts/build_paper.py` (docs environment with `python-docx`, `matplotlib`) | `paper/SecureFLResearch_Research_Paper.docx` and `.pdf` (14 pages, 10 images). Text, symbols (×, →, α) and figures checked by text extraction and page rendering |
| 9 | Multi-Krum *m* = 6 pilot | `python scripts/run_pilot_mk_m6.py` | 8/8 runs completed, return code 0, `source_manifest_verified: true` in every run; `reports/PILOT_MK_M6_RUN_LOG.csv` |
| 10 | C1/C2 pair reconciliation | `python -m securefl.cli reconcile-pair --manifest …` (via V15) | 27/27 pair manifests re-validate |

## 2. Test failures found and how they were handled

The first full run in this pass gave **383 passed, 2 failed**:

- `tests/test_api.py::test_experiment_filters_and_multi_krum_metadata_are_returned` expected the only pilot Multi-Krum runs to have *m* = 8.
- `tests/test_api.py::test_nested_m6_config_is_runnable_but_infeasible_historical_config_is_blocked` expected the *m* = 6 pilot config to be runnable.

Both tests encoded the state "*m* = 6 pilot not yet executed". After the pilot ran, the API correctly lists the two *m* = 6 clean runs as pilot evidence, and it correctly refuses to re-run a config whose output exists. The tests now assert the exact expected run names and the exact overwrite-refusal message when the pilot output is present, and keep the original assertions when it is absent. No assertion was removed or loosened (audit finding R-14).

## 3. Quality gates

| Gate | Status |
|---|---|
| A. All backend tests pass | **Pass** (385/385) |
| B. Every reported number re-derives from raw records | **Pass** (15/15) |
| C. Provenance manifest valid for the final tree | **Pass** |
| D. Frontend type-checks and builds | **Pass** |
| E. Frontend lint and component tests | **Not available**: no linter or component tests are configured (R-12) |
| F. External provenance anchor (signed tag) | **Open**: needs the repository owner (L-6) |

## 4. Warnings and limits of this verification

- The Starlette deprecation warning comes from a dependency, not from project code.
- The dashboard check was manual, in a browser. No automated end-to-end test exists.
- All runs and checks were on one CPU machine. Bitwise reproducibility is shown only for the same hardware and software (`reports/protocol_v2/reproducibility_check.csv`).
- The paper's DOCX and PDF are generated from `FINAL_RESEARCH_PAPER.md`. The Markdown is the source of record.
