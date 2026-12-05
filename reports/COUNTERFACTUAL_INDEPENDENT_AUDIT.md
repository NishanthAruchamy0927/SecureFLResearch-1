# C0-C3 Independent Validation Audit

**Audit date:** 2026-12-05  
**Workspace:** `D:\SecureFLResearch_v2`  
**Original project:** `D:\SecureFLResearch_recovered_20261128` was not modified  
**Scope:** Read-only inspection of implementation, tests, protocol, reports, and existing integrity evidence. This report is the only file created for this audit.  
**Experiments/tests:** No experiment was launched. The full test suite was not rerun; the existing recorded run was inspected.

## Executive result

The explicit C0-C3 code paths are integrated in `run_experiment` and, on CPU synthetic data, the important dispatch, C1/C2 shared-trajectory, C2 shadow, and C3 client-removal behaviors are exercised by integration tests. Code inspection supports per-client/per-round stream isolation for the current single-process local trainer. The audit found no confirmed CPU-path defect that silently changes a condition or applies C2's shadow state to the actual model.

This is not evidence of MNIST research validity, GPU determinism, or a frozen protocol. Several properties are supported by code but not directly tested under execution-order perturbation, and cross-run C1/C2 configuration matching is a user/configuration responsibility rather than an enforced runner check. Diagnostics retain hashes and identifiers, not full tensors, so they permit comparison checks but cannot independently reconstruct or recompute updates.

**Recommendation: NOT READY to freeze the counterfactual protocol or rely on C0-C3 as empirically established research results.** It is reasonable to continue implementing the proposed dataset split as a separate, non-experiment task. Before finalizing the protocol, close or explicitly accept the test/provenance limitations in this report. No experiment should be launched based on this audit alone.

## Execution-path evidence

The reviewed path is:

1. `run_experiment` calls `validate_config`, reads the optional top-level `counterfactual.condition`, and rejects an existing run directory before creating output. It seeds the run, loads and partitions data, initializes the model, identifies designated malicious clients, then adjusts active clients for C0/C3. Krum feasibility is preflighted before the output directory is created.
2. For each round, the simulation copies the actual model state to a detached CPU snapshot and hashes it. It selects participants and intersects them with designated malicious IDs.
3. If an explicit condition is configured, each client/round gets a seed derived from `(run seed, "local_training", round, client ID)`. `train_local` receives that seed. Without a condition, the legacy unscoped training call is retained.
4. C2 additionally trains each participating designated malicious client honestly on the same round-start model and raw client dataset, with that client's same derived seed. The C2 replay is completed before actual aggregation; it does not replace the actual attacked local update.
5. Attacked submissions are made as deep-copied states. The actual updates are aggregated, loaded into the actual model, and the post-aggregation actual-state hash is calculated.
6. Only in C2, a separate `shadow_aggregate` replaces malicious submitted updates with their honest replay states while retaining other actual submissions and their sample weights. The code hashes the actual model immediately before and after the shadow calculation and raises if they differ. The shadow state is not loaded into the model.
7. The round/client diagnostic records are serialized to `counterfactual.jsonl`; `summary.json` records condition, source/config hashes, provenance, and per-round C2 shadow aggregate hashes. `run_status.json` records running/completed/failed status. Exceptions in the round loop are written to diagnostics/status and re-raised.

Relevant implementation: [`simulation.py`](../src/securefl/server/simulation.py), [`counterfactual.py`](../src/securefl/counterfactual.py), [`train.py`](../src/securefl/clients/train.py), [`validation.py`](../src/securefl/validation.py), and [`utils.py`](../src/securefl/utils.py).

## C0-C3 verification

| Condition | Actual dispatch inspected | Test evidence | Audit conclusion / boundary |
|---|---|---|---|
| C0 | Validation requires 10 configured and participating clients, no attack, zero malicious fraction, and `f_assumed` omitted or zero. The run clears designated malicious identities and executes the ten honest clients. | `test_c0_executes_honest_ten_client_baseline`; identity-C1 versus C0 real-trainer comparison. | Correctly distinguished from identity C1 in code. The C0 integration test uses a training spy; C0/identity-C1 hash comparison supplies real CPU local-training evidence. |
| C1 | Validation requires a configured non-`none` attack, 0.2 malicious fraction, full participation, and explicit `f_assumed`. Attacks are applied to the designated clients' submitted copies. | C1/C2 test runs `sign_flip` through the real local trainer and compares submitted update hashes and round-end global hashes. | The real execution path is exercised. The test should more explicitly assert that the malicious submitted update differs from its raw local state for a non-identity attack; the implementation itself applies sign-flip to a copied submission. |
| C2 | Executes the attacked actual trajectory, retrains honest updates for the designated participants from each round-start state, then computes a separate shadow aggregate. | Real-trainer C1/C2 equality test; helper tests verify replay copying and non-mutation; Multi-Krum test checks shadow selection parameters. | Actual/shadow separation and CPU shared trajectory are supported. Hash-only persistence and limited aggregator/dataset coverage constrain independent auditability. |
| C3 | Validation requires 10 configured clients, two designated identities, and 8 participants. The identities are removed without renumbering; the active malicious set is empty and no attack is applied. | `test_c3_removes_exactly_two_designated_clients_and_trains_eight_honest_clients`; helper test checks removal behavior. | Correctly distinguished as an eight-client honest sensitivity condition, not a same-size C0 treatment. |

## Random-stream determinism

### What the implementation establishes

- `derive_stream_seed` uses SHA-256 over a stable textual encoding of run seed, namespace, one-based round, and client ID, taking the first 64 bits. `stream_identifier` hashes the same coordinates.
- `train_local` creates an explicit CPU `torch.Generator` for DataLoader shuffling. For seeded calls, training runs inside `isolated_training_rng`, which snapshots/restores Python and NumPy legacy RNGs and uses `torch.random.fork_rng` for CPU and the selected CUDA device. It seeds Python, NumPy, and PyTorch during the call.
- The run-level seed setup occurs before model initialization, dataset partitioning, malicious-client selection, and participant selection. Existing `set_seed` also sets cuDNN deterministic mode and disables benchmarking.
- C2 replay derives the same seed and stream ID as the corresponding actual client/round call. Because RNG state is isolated per call, the additional replay does not consume another client's Python/NumPy/Torch global stream.
- The real `train_local` CPU test verifies repeatability for the same client seed, different output for another client seed, and restoration of surrounding CPU/Python/NumPy RNG state.

### What is not established

- There is no integration test that reverses or permutes client execution order and compares each client's resulting update hash. The current integration test uses sorted full participation. The seed derivation test verifies coordinate-specific values, not actual training under reordered dispatch.
- The stream-collision test checks that a few distinct coordinates produce distinct seeds; it does not establish collision impossibility. SHA-256 truncation makes collision risk negligible for this scope, not mathematically zero.
- CPU tests do not establish CUDA determinism. The code scopes CUDA RNG state, but cuDNN/backend behavior, GPU kernels, device-specific numeric results, and third-party RNGs have not been independently exercised.
- Run-level model initialization and partitioning are reproducible under the current global seed setup but are not derived from the per-client stream. This is appropriate for common initial conditions, but must remain fixed across separately run C0-C2 configurations.
- The runner does not compare a C1 configuration with its C2 counterpart. Same seed, partition, attack, aggregator, `f_assumed`, participant schedule, and training settings must be ensured by the experiment manifest or a future validation gate.
- The current DataLoader uses default worker settings (zero workers); worker-process seeding and future stochastic transforms/workers are not covered.

## C2 trajectory, state ownership, and hashes

- Round-start global state is a detached CPU clone of `model.state_dict()`. `train_local` deep-copies the model and returns detached CPU tensor clones. Actual submissions are then deep-copied before attack transforms.
- Honest C2 replay uses raw client data, not the label-flipping wrapper, and creates a separate returned local state. `replay_honest_update` makes another deep copy. The shadow helper constructs a new list of replay/actual state references for aggregation and does not load its result into the actual model.
- The C2 runtime guard compares the actual model hash immediately around shadow aggregation. The integration test independently compares C1 and C2 actual round-end hashes for two CPU synthetic rounds and verifies matched client/round stream IDs and submitted update hashes.
- Hashes use sorted state keys, tensor shape, dtype, and contiguous CPU tensor bytes. Update hashes encode floating-point state deltas from the round global state; for non-floating tensors, `update_sha256` hashes the client tensor value rather than a subtraction. This is an implementation detail to remember if model buffers are introduced.
- C2 records bind round and client IDs to actual/honest update hashes, stream IDs/seeds, round-start global hash, shadow aggregate/update hashes, aggregator metadata, and before/after actual-trajectory hashes. `summary.json` exposes one shadow aggregate hash per C2 round.

No evidence of a shallow-copy or aliasing defect was found in the inspected execution path. Nevertheless, diagnostics do not persist actual tensor contents or a complete update archive. A hash can verify equality if the corresponding state is available elsewhere; it cannot reconstruct the state or permit an independent recomputation from this run directory alone. Therefore the persisted artifacts provide audit fingerprints and lineage, not full computational replay.

## Test-quality assessment

The existing tests exercise more than helper existence:

- The simulation fixture stubs dataset loading (and fails if download is requested), uses synthetic tagged client datasets, writes only beneath pytest temporary paths, and can delegate to the real `train_local`.
- Integration tests assert C0 participation/roles, C1/C2 shared actual trajectory and update hashes, C2 replay stream matching and shadow non-mutation, identity-C1/C0 equality, C3 identity removal, Multi-Krum shadow selection count/parameters, output collision refusal, and failure status plus re-raising.
- Unit tests cover seed derivation stability and several distinct coordinates, real CPU training repeatability and global RNG restoration, replay copy behavior, shadow aggregate input non-mutation, update-hash sensitivity, and C3 removal.
- Configuration tests cover accepted and rejected condition settings, explicit `f_assumed` for C1/C2, and canonical malicious fractions.

Gaps:

1. No C0-C3 integration test changes client execution order and verifies per-client result invariance.
2. The C1/C2 test does not assert raw-versus-submitted sign-flip inequality or verify every expected diagnostic key/value for every condition. Some persistence is checked (including C2 summary hash count), but there is no versioned schema test for the full JSONL/summary contract.
3. The global RNG test does not test exception-path restoration, CUDA, or external-library randomness.
4. C2 non-mutation assertions are meaningful for exercised helpers and CPU run; no property/fuzz test checks all model buffers, aggregators, and attack types.
5. Integration evidence is synthetic and narrow: it does not validate MNIST transforms/partitions, GPU kernels, large model buffers, or research outcomes.
6. The test named for deterministic-stream client specificity relies on distinct observed draws for a small sample; it is a useful smoke test but not a general independence proof.

The prior captured backend-suite result is **235 passed, 0 failed, 0 skipped, 1 Starlette/httpx deprecation warning, 26.24 seconds**; the focused C0-C3 suite is recorded as **72 passed**. Those results are cited from [`TESTING_AND_REPRODUCIBILITY.md`](TESTING_AND_REPRODUCIBILITY.md) and the immediately preceding validation run, not freshly rerun during this read-only audit.

## Protocol consistency

The implementation agrees with the draft protocol on explicit opt-in, C0/C1/C2/C3 condition dispatch, ten-client constraints, C3 removal, C2 honest replay at the C1 round-start state, separate shadow aggregation, no shadow application, per-client/round seed coordinates, m/f parameter handling, output collision refusal, and the explicit caveat that GPU and external RNG determinism are not certified.

Items that remain ambiguous or weaker than the draft's wording:

1. **Cross-run matched configuration is not enforced.** The protocol requires C1/C2 to share seed, partition, participant schedule, attack, aggregator assumptions, and training settings. The runner validates each run independently; nothing rejects a mismatched C1/C2 pair. Require a paired manifest/check before treating them as matched.
2. **Execution-order invariance is a code-based inference, not a demonstrated integration property.** The protocol says client iteration order does not consume another stream. The isolated per-call mechanism supports that claim for current training operations, but no reordered-run test directly verifies the actual path.
3. **CuDNN is controlled but not recorded in `summary.json`.** `set_seed` sets `torch.backends.cudnn.deterministic=True` and `benchmark=False`; the protocol says to record and control these settings. Device and Torch version are recorded, but the flags are not. GPU behavior is still explicitly unverified.
4. **Artifact sufficiency should be described as hash auditability, not reconstruction.** The JSONL records have hashes and IDs but not the model/update tensors. That is weaker than a reading of “sufficient to reconstruct” and cannot support standalone recomputation.
5. **Identity-control semantics are consistent but deserve explicit evidence.** The protocol defines identity attack as a no-op update control distinct from C0. There is a helper-level identity test and C0/identity-C1 trajectory comparison, but the latter does not explicitly assert the malicious-client metadata and raw/submitted hashes for the identity C1 run.
6. **Protocol status remains draft.** Passing software tests verifies implementation behavior only; it does not resolve the data split, attack assumptions, hypotheses, seed set, or primary statistical family.

These are not silent substitutions. No change to the research definition is recommended by this audit.

## Read-only integrity checks

Independently recalculated the existing source manifest without regenerating or modifying it:

- `reports/SOURCE_REVISION_MANIFEST.json`: **354 listed files; 0 missing; 0 file-hash mismatches; aggregate hash matches; no self-entry**.
- Aggregate SHA-256: `5caf61ad99ed8370cf1fb2db6c495a8fa91f0dbb9199cb0bfdb9e29ec4f084f9`.
- `configs/pilot_mk_m6/manifest.json`: **8/8 YAML hashes match**; generator SHA-256 matches the manifest; state remains `configured_not_executed`.
- Historical `results_pilot/`: **26 run directories, 52 files**, matching the recorded inventory.
- `results_pilot_mk_m6/`: **0 directories, 0 files**.

These checks establish current manifest consistency and inventory counts. They do not establish historical result-file identity against a separate baseline hash set; no such baseline was independently recalculated in this audit. No configuration, manifest, historical result, or experiment output was modified.

## Issues and recommendation

### Critical issues

No confirmed critical implementation defect was identified in the inspected CPU execution path. This is a bounded code/test audit, not a GPU, MNIST, or scientific-validity certification.

### Non-critical issues / blockers before protocol freeze

- Enforce and persist paired C1/C2 configuration equality (or provide a verified pair manifest).
- Add an integration test that deliberately permutes client execution order and compares per-client update hashes.
- Make the test assert the expected effect of a non-identity attack and the identity-control metadata/hash relationship.
- Add a schema-level persistence test for required fields and per-round/client joins.
- Record CuDNN deterministic flags (and any other relevant backend settings) in run provenance; separately test GPU behavior if GPU results are intended.
- Clarify that current diagnostics permit hash comparison but not full tensor reconstruction, or persist the necessary artifacts if reconstruction is a requirement.
- Complete the fixed dataset split and freeze research definitions/statistical plan before treating any future run as protocol-confirmatory.

**Recommendation: NOT READY for protocol finalization or for claims that the full counterfactual design is independently reproducible.** The implementation is sufficiently integrated to proceed with a carefully scoped dataset-split implementation and the listed validation work, without running experiments. Reassess readiness after those items are resolved or explicitly accepted in the protocol.
