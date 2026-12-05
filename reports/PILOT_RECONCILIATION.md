# CPU MNIST Pilot Reconciliation

**Reconciled:** 2026-12-05  
**Status:** Blocked; the pilot is not complete.  
**Scope:** Read-only validation of the approved configurations and existing outputs. No experiment was launched, and no existing result directory was modified.

## Approved matrix and provenance

- `scripts/generate_pilot_configs.py` is the generator. Its matrix is 4 aggregators × 4 attack conditions × seeds 43 and 44 = 32 configurations.
- All 32 generated YAML files are present, parse successfully, and have names/settings matching that matrix. There are no extra or absent config files.
- Generator SHA-256: `2e15eeeb2bbaa1f20936e0dfe0f83fc99c33f977f57076a332b5aef6115fb22f`
- Combined ordered filename/content-hash manifest SHA-256 for the 32 YAML files: `3267744722c8915abfdad1bb49472a5a9859c778c86c94cc9f2ed81cf31d3830`
- The prior `reports/PILOT_RUN_LOG.csv` contains 32 unique attempts: 26 exit code 0, six exit code 1. Its six failures are the six missing result directories listed below.

## Existing output validation

All **26 existing result directories** passed validation:

- Each contains parseable `summary.json` and `metrics.csv`.
- Run name, seed, dataset, partition, aggregator, device, clients, attack, actual attack fraction, assumed Byzantine count, and config SHA-256 match the corresponding YAML.
- Deterministic malicious-client IDs match the configured seed and attack fraction.
- Each run has evaluation rows for rounds 1, 2, and 3. Accuracy and Macro F1 values are finite and within `[0, 1]`; reported malicious-client counts are consistent.
- All 26 corresponding runner-log entries have return code 0.
- No existing run directory is unexpected, duplicated, incomplete, or invalid under these checks.

Final-round metrics from those validated outputs:

| Run | Accuracy | Macro F1 |
|---|---:|---:|
| fedavg / identity / seed43 | 0.8960 | 0.894366 |
| fedavg / identity / seed44 | 0.9024 | 0.900878 |
| fedavg / none / seed43 | 0.8960 | 0.894366 |
| fedavg / none / seed44 | 0.9024 | 0.900878 |
| fedavg / scaled_sign_flip / seed43 | 0.0136 | 0.003637 |
| fedavg / scaled_sign_flip / seed44 | 0.0238 | 0.006411 |
| fedavg / sign_flip / seed43 | 0.8718 | 0.869593 |
| fedavg / sign_flip / seed44 | 0.8740 | 0.871409 |
| fedprox / identity / seed43 | 0.8958 | 0.894185 |
| fedprox / identity / seed44 | 0.9023 | 0.900771 |
| fedprox / none / seed43 | 0.8958 | 0.894185 |
| fedprox / none / seed44 | 0.9023 | 0.900771 |
| fedprox / scaled_sign_flip / seed43 | 0.0129 | 0.003513 |
| fedprox / scaled_sign_flip / seed44 | 0.0225 | 0.006176 |
| fedprox / sign_flip / seed43 | 0.8715 | 0.869288 |
| fedprox / sign_flip / seed44 | 0.8740 | 0.871432 |
| krum / identity / seed43 | 0.8766 | 0.873891 |
| krum / identity / seed44 | 0.8898 | 0.887910 |
| krum / none / seed43 | 0.8766 | 0.873891 |
| krum / none / seed44 | 0.8898 | 0.887910 |
| krum / scaled_sign_flip / seed43 | 0.8766 | 0.873891 |
| krum / scaled_sign_flip / seed44 | 0.8882 | 0.886286 |
| krum / sign_flip / seed43 | 0.8766 | 0.873891 |
| krum / sign_flip / seed44 | 0.8882 | 0.886286 |
| multi_krum / none / seed43 | 0.8968 | 0.895217 |
| multi_krum / none / seed44 | 0.8982 | 0.896599 |

These are pilot observations only; two seeds and three rounds do not support broad or confirmatory claims.

## Missing configurations and blocker

These six expected result directories do not exist; each corresponding approved config sets `n=10`, `f_assumed=2`, and `m=8`:

- `pilot_mnist_multi_krum_identity_seed43`
- `pilot_mnist_multi_krum_identity_seed44`
- `pilot_mnist_multi_krum_scaled_sign_flip_seed43`
- `pilot_mnist_multi_krum_scaled_sign_flip_seed44`
- `pilot_mnist_multi_krum_sign_flip_seed43`
- `pilot_mnist_multi_krum_sign_flip_seed44`

The prior runner log confirms each was aborted before training with the same feasibility error: Multi-Krum requires `1 <= m <= n-f-2`, which gives `m <= 6` for these settings. The implementation documents and enforces that limit in `src/securefl/aggregators/aggregation.py` (validation around lines 108–134). However, `research/EXPERIMENTAL_PROTOCOL.md` defines the primary setting as `m = n - f_assumed` (lines 61–66), which gives `m=8` here. The exact generated settings are unambiguous but infeasible under the implemented rule and inconsistent with the protocol's feasibility check.

No values were changed to make the six configs run. Doing so would alter the approved Multi-Krum setting; therefore no retry was attempted. Resolve the protocol/parameter conflict explicitly before authorizing a revised config set.

## Reconciliation result

- Approved configurations: **32**
- Validated existing outputs: **26**
- Missing outputs: **6**
- Invalid existing outputs: **0**
- Duplicate attempts in the runner log: **0**
- Pilot complete: **No**
- Existing output directories modified or overwritten during reconciliation: **None**

Validation was performed on 2026-12-05 using the working copy's Python environment. The existing outputs and runner log were read only; no tests or experiment processes were run.
