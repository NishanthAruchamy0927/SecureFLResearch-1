# C0-C3 Simulation Integration Report

**Date:** 2026-12-05  
**Scope:** `D:\SecureFLResearch_v2` only  
**Status:** Implemented in the simulation path and CPU-tested with synthetic data; not run on MNIST.

## Result

The simulation now has an explicit, opt-in `counterfactual.condition` field and executes one
condition per run. It validates condition-specific inputs, uses deterministic per-client local
training seeds, records actual and shadow state provenance, prevents run-directory overwrites,
and persists running/completed/failed status. A configuration without the new field keeps the
legacy RNG and attack behavior and is labeled `legacy`, not C0-C3.

## Condition behavior

| Condition | Simulation behavior | Enforced configuration |
|---|---|---|
| C0 | Full participation by the ten honest clients; no attack. | `num_clients=10`; `clients_per_round=10`; `attack.type=none`; malicious fraction `0`; `f_assumed` omitted or zero. |
| C1 | Full ten-client attacked trajectory. Two designated clients receive the configured attack. | `num_clients=10`; full participation; configured attack designates exactly two clients; explicit `f_assumed`. |
| C2 | Executes the same actual attacked trajectory as C1. Retrains each participating malicious client honestly from the round-start C1 global state with the same client/round stream, then calculates a separate shadow aggregate. It never loads that shadow state into the actual model. | Same seed, partition, attack, participant schedule and explicit `f_assumed` as the matched C1 run. |
| C3 | Removes the two designated identities from the ten-client federation and runs all eight remaining clients as honest. Client IDs are retained, not renumbered; configured attack is not applied. | `num_clients=10`; exactly two designated identities; `clients_per_round=8`; `f_assumed` omitted or zero. |

`identity` is accepted as a C1/C2 no-op attack control. It does not replace C0. Conditions are
never silently substituted, and C0/C3 restrictions or C1/C2's explicit `f_assumed` requirement
are validated before data loading or training.

## RNG scheme and verified properties

For an explicit counterfactual run, SHA-256 over
`(run_seed, "local_training", round_index, client_id)` derives a 64-bit seed. The seed initializes
an explicit PyTorch DataLoader generator and temporarily seeds the Python, NumPy legacy and
PyTorch CPU RNGs; the selected CUDA RNG state is isolated when CUDA is used. Python, NumPy and
PyTorch RNG states are restored after each local training call. Each record stores the stream
identifier and derived seed. A C2 honest replay uses the same stream identifier/seed as that
client's actual training call.

Tests establish deterministic repeated local training, different streams for distinct clients,
independence from call order, and preservation of surrounding Python/NumPy/PyTorch global RNG
states. Real-local-trainer CPU integration compares C1 and C2 round-end global-state hashes.
An identity C1 run is also hash-compared with C0 under the same seed and local trainer.

Common random numbers mean matched pseudorandom seeds and DataLoader ordering, not identical
training examples or trajectories: label flipping changes labels, and actual C1 global states
diverge after an attack. CUDA kernels, third-party RNGs, and future DataLoader workers are not
certified.

## Persistence

Every successful run writes `summary.json`, `metrics.csv`, and `run_status.json`. Explicit
counterfactual runs additionally write the complete `config.json` and `counterfactual.jsonl`.
Each JSONL record is tagged with a record type and condition. C2 `summary.json` also exposes
the per-round shadow aggregate hashes through `shadow_aggregate_hashes`, matching the existing
API's counterfactual-availability check.

Client-update records include:

- seed, round, client ID and honest/malicious role;
- attack type/application status, aggregator, configured `f_assumed`, and effective `f`;
- random-stream identifier and derived seed;
- round-start global model hash;
- raw local model-state and delta/update hashes;
- submitted model-state and submitted-delta hashes.

Round records include participants, designated/active malicious IDs, removed IDs, actual
malicious count, aggregator parameters, and pre/post global-state hashes. C2 replay records add
the honest replay and actual update hashes, stream-match flag, shadow aggregate/model-update
hashes, robust-aggregator selection metadata, and the actual trajectory hash immediately before
and after shadow calculation. The runner raises if the shadow calculation mutates the current
actual model. A failed round writes an `execution_failure` record and failed `run_status.json`,
then re-raises the original exception. Existing output directories are rejected without writes.

Example record shape (hash values abbreviated; field names are from the persisted JSONL schema):

```json
{
  "record_type": "client_update",
  "condition": "C2",
  "stage": "actual_submission",
  "seed": 29,
  "round_index": 1,
  "aggregator": "fedavg",
  "f_assumed": 2,
  "effective_f": 2,
  "client_id": 1,
  "client_role": "malicious",
  "attack_type": "sign_flip",
  "attack_applied": true,
  "random_stream_id": "<sha256>",
  "random_stream_seed": 12345,
  "global_state_sha256": "<sha256>",
  "local_model_state_sha256": "<sha256>",
  "client_update_sha256": "<sha256>",
  "submitted_model_state_sha256": "<sha256>",
  "submitted_update_sha256": "<sha256>"
}
```

The example is a schema illustration, not an experiment result. Test-generated run artifacts use
temporary directories outside the project result trees.

## Verification

Targeted command:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_counterfactual.py tests\test_simulation_integration.py tests\test_validation.py -q
```

Result: **72 passed**.

Full backend command:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Result: **235 passed, 0 failed, 0 skipped, 1 Starlette/httpx deprecation warning, 26.24 seconds**.

Coverage includes C0/C1/C2/C3 execution paths, invalid configurations, output collision refusal,
C1/C2 trajectory equality with the real local trainer on a tiny synthetic dataset, identity-C1/C0
equality, C2 shadow non-mutation, deterministic C2 replay streams, Multi-Krum m=6 shadow
selection, update/state hashes, global RNG isolation, and failed-run status persistence. These
are code/integration tests; they are not MNIST research runs.

No experiment or dataset download was performed. The 26 historical pilot directories and the
eight approved m=6 configurations were not written or overwritten; the recovered original was
not modified.

## Remaining limitations

1. The proposed fixed 55k/5k/10k dataset split remains unimplemented; existing data-loading
   behavior is unchanged.
2. No full MNIST C0-C3 run or confirmatory analysis has been conducted.
3. GPU determinism and stochastic operations from future data-loader workers/external libraries
   require separate validation.
4. The research protocol remains a draft; these tests verify software semantics, not the
   scientific sufficiency of the hypotheses, seed set, or statistical design.
5. C3's eight-client sensitivity condition is not directly comparable to C0-C2 as a treatment
   effect because federation size intentionally changes.
