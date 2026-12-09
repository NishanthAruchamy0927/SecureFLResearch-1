# Reproducibility — SecureFLResearch

How to check, and if you wish redo, every number in this release. Detailed per-step notes are in `REPRODUCIBILITY_GUIDE.md`; installation is in `INSTALLATION.md`.

## Levels

| Level | Checks | Command | Time |
|---|---|---|---|
| 0 | Provenance gate: tracked files match the source manifest | `python scripts/create_source_manifest.py --verify` | seconds |
| A | Analysis tables and figures follow from the saved runs | `python scripts/analyze_protocol_v2.py` | ~1 min |
| A′ | **Independent re-derivation** of the headline numbers from raw run records (15 checks) | `python scripts/verify_final_results.py` | seconds |
| B | Single runs reproduce bit for bit | `python scripts/run_protocol_v2.py run --group repro --workers 1` | ~2 min per run on the reference GPU |
| C | Whole campaign (287 work items) | `python scripts/run_protocol_v2.py run --workers 3` | ~2 h 15 min on the reference GPU |
| P | Multi-Krum m = 6 pilot (8 runs, 3 rounds, CPU) | `python scripts/run_pilot_mk_m6.py` | ~20 min |
| D | Paper DOCX/PDF from the Markdown source | `python scripts/build_paper.py` (separate docs environment) | ~30 s |

## What level A′ verifies

`scripts/verify_final_results.py` re-reads every `summary.json`, `config.json` and `round_diagnostics.jsonl` under `results_v2*/` and:

| ID | Check |
|---|---|
| V1 | every run directory is completed and has a summary |
| V2 | one source revision, one dataset identity, one validation split; the source gate passed in every run |
| V3 | MNIST bytes on disk equal `reports/DATASET_SHA256SUMS.txt` and the run records |
| V4 | 55,000 / 5,000 / 10,000 split and official test file in every run |
| V5 | each `config_sha256` equals the hash of the stored configuration |
| V6 | all 314 protocol YAML files match the frozen manifest |
| V7 | attacks were active in every attacked round (scaled norms ×10 exactly; sign-flip and label-flip norms preserved; honest submissions unaltered; clean runs have no attackers) |
| V8 | every Krum/Multi-Krum selection equals the lowest recorded scores, by client ID; feasibility holds |
| V9 | FedAvg weights equal client sample counts |
| V10 | the global-state hash chain is unbroken and the round count matches |
| V11 | every recorded metric, loss and norm is finite |
| V12 | the 12 E1–E4 cell means and SDs, recomputed, equal `cell_summary.csv` |
| V13 | the 12 confirmatory mean differences, exact *p*-values and Holm adjustments, recomputed, equal `confirmatory_tests.csv` |
| V14 | malicious-selection counts, recomputed, equal `selection_summary.csv` |
| V15 | all 27 C1/C2 pair manifests re-validate against their artefacts |

It writes `reports/FINAL_INDEPENDENT_VERIFICATION.json` and the release tables `FINAL_RESULTS.csv`, `AGGREGATOR_COMPARISON.csv`, `ATTACK_ANALYSIS.csv` and `CLIENT_SELECTION_ANALYSIS.csv`. It exits non-zero if any check fails.

## Seeds

| Use | Seeds |
|---|---|
| E1–E4 (confirmatory) | 43–52 |
| E5 | 43–47 |
| E6, E7a, E7b | 43–45 |
| m = 6 pilot | 43–44 |
| Validation split | 0 (fixed, independent of the run seed) |
| Bootstrap | 0 (10,000 resamples) |

Per-client, per-round streams: SHA-256(seed:"local_training":round:client) → 64-bit seed.

## Provenance chain of a result

`FINAL_RESULTS.csv` row → run directory → `summary.json` (`config_sha256`, `source_sha256`, `source_revision_sha256`, `dataset_manifest_sha256`, `dataset_split_sha256`) → `configs/protocol_v2/manifest.json` (YAML hash) → source manifest at commit `1ace30f` (`reports/SOURCE_REVISION_MANIFEST_PRE_*` archives) → MNIST bytes (`data/mnist_dataset_identity.json`).

The campaign ran from a frozen worktree of commit `1ace30f`. Its runs record that worktree's absolute data path (`D:\SecureFLResearch-exp\data\raw`); validation compares the relative configured root with the tail of that path, and dataset identity is checked by bytes, so the artefacts verify from any checkout location.

## Known limits

Bit identity is expected only on the same GPU model, driver, CUDA and PyTorch build; CPU runs are not bit-identical to GPU runs. There is no external signature or timestamp for the frozen commit (audit L-6). Historical baseline runs (`results/`) cannot be reproduced exactly with current code; use commit `6f74a1c`.
