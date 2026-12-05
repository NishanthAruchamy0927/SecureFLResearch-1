# Multi-Krum m=6 Pilot Pre-Run Validation

**Date:** 2026-12-05  
**Status:** Configurations validated; experiments intentionally not executed.

## Decision and protocol

- Primary Multi-Krum setting is `n=10`, `f_assumed=2`, `m=6`, consistent with `1 <= m <= n-f-2`.
- Krum score-neighbor count remains `n-f-2`; Multi-Krum selection count is `m`. Both evaluate to six in this primary setting but are distinct algorithm parameters.
- The project implementation accepts `m=8` for `n=10, f_assumed=0`, which was used by the two historical clean runs. It rejects `m=8` for `n=10, f_assumed=2`. Historical clean runs remain exploratory and are not a direct comparison under `f_assumed=2`.
- The decision and its source citation are documented in [`MULTI_KRUM_PARAMETER_DECISION.md`](../MULTI_KRUM_PARAMETER_DECISION.md); the revised parameter section is in [`EXPERIMENTAL_PROTOCOL.md`](../research/EXPERIMENTAL_PROTOCOL.md).

## Configurations

[`configs/pilot_mk_m6/`](../configs/pilot_mk_m6/) contains eight YAML configs and `manifest.json`:

- Conditions: `identity`, `none`, `scaled_sign_flip`, `sign_flip`.
- Seeds: 43 and 44.
- All eight specify `clients_per_round=10`, aggregator `multi_krum`, `f_assumed=2`, `m=6`, and output root `results_pilot_mk_m6`.
- All other config values match. Only run name, seed, attack condition, and the condition-dependent malicious fraction differ. `none` has fraction 0.0; the other conditions use 0.2.
- Generator: [`generate_pilot_mk_m6_configs.py`](../scripts/generate_pilot_mk_m6_configs.py). It refuses to overwrite an existing config or output directory. The manifest records each config's SHA-256 and marks its state `configured_not_executed`.
- [`results_pilot_mk_m6/`](../results_pilot_mk_m6/) exists and is empty.

## Tests and preservation checks

Command:

```text
.venv\Scripts\python.exe -m pytest tests\test_krum_feasibility.py tests\test_aggregation.py -q
```

Result: **79 passed in 56.10 seconds**.

The test files cover the approved `m=6` feasibility and six-update selection, invalid values at and beyond the `n=10, f=2` bound, the distinction between score-neighbor count and selection count, and deterministic selection/aggregation for fixed updates.

Config validation parsed all eight YAML files and verified the full condition × seed matrix, unique run names, shared configuration values, specified attack fractions, output path, and manifest status: **passed**.

Preservation check: the 26 prior result directories still contain 52 files; SHA-256 comparison before and after the work found **zero changed files**. No experiment command was run, no result directory was overwritten, and the original project directory was not used.

## Review boundary

This report validates configuration and unit-test readiness only. It does not claim that any of the eight new experiments ran or produced results. Wait for review before executing them.

## Milestone revalidation (2026-12-05)

- Recomputed SHA-256 for all eight YAML files; every value matches the corresponding entry in `configs/pilot_mk_m6/manifest.json`.
- Manifest version/status remain `pilot-multi-krum-m6-v1` / `configured_not_executed`; matrix is four conditions by seeds 43 and 44, `n=10`, `f_assumed=2`, `m=6`.
- `results_pilot_mk_m6/` exists with zero run subdirectories and zero result files. The API runner reports the identity/seed-43 configuration runnable with the intended destination, and reports the existing destination safeguard for historical runs. No runner submission was made; live API status lists zero active runs.
- The full test suite was freshly run with `.venv\Scripts\python.exe -m pytest -q`: **217 passed, 0 failed, 0 skipped**, 1 warning, 44.96 seconds. This is additional regression evidence; it does not replace the earlier targeted m=6 tests.
- Current `results_pilot/` inventory remains 26 directories and 52 files. This validation did not write, rename, delete, or overwrite any result.

**Decision:** configuration/readiness checks pass; execution remains pending explicit approval. This is not a claim that the eight-run pilot has completed.
