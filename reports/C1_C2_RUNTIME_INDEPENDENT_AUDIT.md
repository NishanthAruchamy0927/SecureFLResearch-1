# Independent C1/C2 Runtime Pairing Audit

**Audit date:** 2026-12-05  
**Workspace:** `D:\SecureFLResearch_v2`  
**Audit mode:** Read-only inspection; no tests, experiments, dataset downloads, or manifest regeneration were run.  
**Recommendation:** **NOT READY** for protocol finalization.

## Executive assessment

The paired CLI path has a meaningful fail-closed core: it validates the C1/C2
configs before execution, requires separate absent output destinations, writes
an exclusive pair manifest, executes runs in order, and marks the pair
completed only after both returned runs pass artifact checks. Pair identity,
seed/config identity, client/round joins, and C2 shadow hashes are checked.
The inspected C2 implementation computes a separate aggregate and does not
load it into the actual global model.

The evidence does **not** justify a READY recommendation. Runtime evidence is
limited to synthetic CPU fixtures; most pair-run integration fixtures replace
local training. The saved source manifest no longer describes the current
source tree, dataset manifests record file sizes but not file-content hashes,
and artifact hashes are not independently recomputable from persisted model
states. Some consistency and freshness checks are also incomplete. No actual
protocol or research run was executed in this audit.

## Findings by severity

| Severity | Count | Summary |
|---|---:|---|
| High | 2 | Current source snapshot cannot be verified from the stale manifest; dataset-byte identity is not proven by the existing dataset manifest/runtime validator. |
| Medium | 5 | Run freshness/lifecycle gaps, incomplete trajectory and summary consistency checks, limited paired-test realism and coverage, and no client-order/GPU evidence. |
| Low | 2 | Manifest update has a check/replace race; remediation documentation retains a stale checklist statement. |
| Critical | 0 | No confirmed path was found in the inspected normal execution flow that marks a failed C1 or C2 execution completed. |

### High findings

#### H-1 — Source revision manifest is stale and incomplete

`reports/SOURCE_REVISION_MANIFEST.json` contains 354 paths. All 354 paths
currently exist, but three listed files no longer match their recorded SHA-256
values. The differences are consistent with the previously documented,
intentional implementation work:

| File | Manifest SHA-256 | Current SHA-256 |
|---|---|---|
| `src/securefl/cli.py` | `c708013e5506f8335cbd68e5dd40a70d1b10e9c9a0131c6c2a0d66f3b30643ff` | `6483245df391ac3c014893a7a20ea3c08a1da068580916f79036051ec2ea9b05` |
| `src/securefl/server/simulation.py` | `a08e94c3d28b0cbf19c2af0b1de2f823088cc07aeae5f51121bc8c8c56f62cb7` | `f9bf28c1dbbc6a8083ab2c70ff4e07255be47408a20fc65c78e7bf234cd460a5` |
| `tests/test_simulation_integration.py` | `ec8f80e3f5f31da2d977208c536be660fcdac3ba1c96d2ab493316038ca37f37` | `29db885bdfe0050fad62bddf7ed7956e0316d7f74d9635bb74c93558170ed016` |

The manifest has no entry for the runtime validator:

| File | Manifest SHA-256 | Current SHA-256 |
|---|---|---|
| `src/securefl/counterfactual_pair.py` | **No entry** | `f8ce2e00d751fd0c5b857600fe92bb064795847ae9765a89e9e11db2d8094b26` |

The requested audit report is a new file and likewise cannot be represented in
the pre-existing snapshot. Therefore, the current source manifest can still
check unchanged entries against the older snapshot, but **cannot be used as a
complete reproducibility fingerprint for the current project state**. Before a
release or reproducibility claim, reconcile the four listed source paths above
and add the new audit report (and any other intended files omitted from the
manifest) through the project's approved manifest process. This audit did not
regenerate or modify the manifest.

#### H-2 — Dataset identity is configuration/metadata identity, not byte identity

The pair validator compares configured dataset name, partition, root, and the
optional `dataset_manifest_sha256` saved in each run summary. The runtime
validator checks that this optional summary value looks like a SHA-256 and
matches between C1 and C2; it does not recalculate it from the current manifest
or dataset files.

More importantly, `securefl.data.datasets.write_manifest` records each file's
relative path and byte length, but no file-content digest. A changed dataset
with unchanged file sizes can therefore retain the same dataset manifest
content (apart from its timestamp if rewritten), and a stale manifest can be
copied through both sequential runs. The current mechanism cannot establish
that C1 and C2 consumed identical dataset bytes. This is a material limitation
for a frozen matched-pair research protocol.

### Medium findings

#### M-1 — Run artifacts are not bound to the pair execution ID

The pair manifest receives a fresh `execution_id`; the run's persisted
`config.json`, `run_status.json`, `summary.json`, and diagnostics carry the
pair ID but not that execution ID. Ordinary stale output is substantially
guarded against: configured run destinations must be absent, and the
simulation creates its run directory with `exist_ok=False`. However, the
artifact validator has no per-run execution token to compare against the
current pair invocation. It relies on output-directory absence, config hashes,
pair ID, and content joins to establish freshness. A directory replacement
between execution and artifact validation with a prior same-config/same-pair
artifact set is not distinguished by an execution-specific run identity.

This is not evidence that such a replacement occurred. It is a residual
freshness/race limitation; current evidence does not establish resistance to
concurrent external modification of output directories.

#### M-2 — Trajectory continuity and some summary semantics are not checked

The validator checks each round's global-before hash against that round's
client-update records and compares C1 and C2 hashes for each round. It does not
check the within-run chain
`round[n].global_state_after_sha256 == round[n+1].global_state_before_sha256`.
The persisted hashes are also shape-checked and joined, not recomputed from
persisted model tensors (which are not saved).

Some summary fields are not semantically cross-checked before initial pair
acceptance. In particular, `summary.malicious_clients` is not checked against
the expected designated/active malicious set, and fields such as the summary
device and run-level attack execution label are not validated against the
configuration. Later file-byte revalidation detects edits only when compared
against a previously saved artifact-validation report; it does not supply the
missing semantic checks on first validation.

#### M-3 — Abrupt interruption can leave lifecycle status at `running`

`run_validated_pair` records ordinary `Exception` failures, including the
synthetic C2 failure path, but it does not handle process termination,
`KeyboardInterrupt`, or other `BaseException` interruption. In that case the
pair manifest can remain `running`, and a run directory can retain a running
status or partial files. It does not become a false `completed` pair, but the
report's lifecycle states do not by themselves resolve interrupted executions.
No recovery/reconciliation operation was found in the inspected CLI path.

#### M-4 — Paired integration tests exercise the pipeline, but pair tests mock local training

The runtime pair test invokes the real `run_experiment` control flow and checks
serialized identity, diagnostics, hashes, and pairing. Its `install_train`
fixture uses `TrainSpy`'s synthetic deterministic update path by default;
therefore it validates integration and persistence, not the behavior of the
real optimizer in a complete C1/C2 pair execution.

There is a separate real-`train_local` integration test for matched C1/C2
streams and trajectory hashes, plus a helper-level RNG test. These are useful
evidence but do not cover every pair-validator failure branch. The added
runtime tests cover a missing metrics file, duplicate client-update record,
summary pair-ID tampering, and a C2 evaluation failure. They do not directly
exercise corrupted client/update hash values, incorrect round count,
missing config/status/summary/diagnostics files, altered RNG metadata,
manifest tampering during update, retry after partial output, or abrupt
interruption. The validator contains checks for several of these cases, but
test coverage is not equivalent to behavioral evidence.

#### M-5 — Execution-order and GPU guarantees remain unverified

`derive_stream_seed` deterministically derives a 64-bit seed from
`seed:namespace:round:client_id`, and `train_local` isolates Python, NumPy,
PyTorch CPU, and selected CUDA RNG state. The inspected tests show same-stream
repeatability, different-coordinate output differences, normal-return global
RNG restoration, and C1/C2 stream/hash matching on CPU. Distinct test outputs
do not prove mathematical/statistical independence or collision impossibility.

The real pair test does not permute client training order. No GPU run or
GPU-determinism evidence is present. `isolated_training_rng` uses `finally` for
restoration, so exception-path restoration is supported by code inspection,
but no test was found that consumes RNG values and raises inside the context.
No GPU determinism claim is supported.

### Low findings

#### L-1 — Pair-manifest ownership check and replacement are separate operations

`_update_pair_manifest` reads and validates the existing manifest, writes a
temporary file, then calls `os.replace`. The ownership/provenance check is not
atomic with replacement. An external process that replaces the manifest after
the check but before `os.replace` could have its file overwritten. Exclusive
creation protects initial creation and `run_dir.mkdir(exist_ok=False)` protects
run destinations, so this is a narrow concurrent-modification race rather than
a normal sequential overwrite path.

#### L-2 — Remediation plan has a stale checklist sentence

The “Minimum remediation” section in
`reports/COUNTERFACTUAL_REMEDIATION_PLAN.md` still says PROTO-01 “still require[s]
validation of realized run participants, streams, hashes, and dataset/source
provenance,” although a later status section documents synthetic runtime
artifact validation. The dataset-byte and source-manifest limitations remain,
but the checklist sentence should distinguish those open limits from the
implemented runtime joins. The report was not edited in this audit.

## Runtime pairing correctness

### Verified from source and tests

- `run-pair` calls `run_validated_pair`; pair config validation occurs before
  either runner call. Invalid pairs are written as failure manifests and do not
  invoke the runner, provided the manifest destination itself is available.
- The config validator requires C1 then C2 conditions, a shared trimmed
  `pair_id`, matching effective configuration apart from the documented
  condition/name/output-root differences, and distinct currently absent
  destinations.
- The canonical parsed config hash is written into `summary.json` by
  `run_experiment`; the runtime validator recomputes it from persisted
  `config.json` and compares it to the validated pair configuration identity
  and summary hash.
- The pair ID is carried in config, initial/completed/failed status,
  summary, and all counterfactual diagnostic record types, including
  `execution_failure`. The runtime validator checks pair ID/condition/seed for
  each diagnostic and cross-checks config/status/summary.
- Seed, dataset name/partition/root, client count, clients per round, model,
  aggregator, and configured round count are checked across persisted config
  and summary. Runtime round-state and client-update records are joined by
  `(round_index, client_id)`, with expected round coverage and participant
  correspondence.
- The runtime validator requires the expected files, completed run status,
  valid SHA-256 encodings, deterministic client stream ID/seed coordinates,
  finite ordered evaluation metrics, and C1/C2 equality of actual update and
  global-state hashes.
- A C2 exception after C1 completes is caught as an ordinary exception,
  recorded as a partial pair, and does not set pair status to completed. The
  inspected test verifies the C2 run status is failed and failure diagnostics
  are retained. The C1 failure path similarly sets pair status to failed.
- Pair completion is assigned only after both runner calls return and
  artifact validation reports valid. Invalid artifact results or exceptions
  in artifact validation set the pair to invalid and raise `PairExecutionError`.

### Not established or limited

- A pair ID is a logical identifier, not a cryptographic signature. The
  manifest and run artifacts are locally editable.
- Per-run artifact hashes provide byte fingerprints after validation. On
  initial validation they are generated from the files being validated; there
  is no trusted external signature or immutable store.
- Source and update/global hashes are not recomputable from a complete persisted
  source snapshot or serialized model state. The implementation retains hashes,
  not full tensor payloads.
- Dataset root and manifest-file hash do not prove dataset bytes, especially
  because the current dataset manifest lists byte sizes rather than file
  digests.
- Round-number sets are checked, but continuity from one round's resulting
  global state into the next round's input state is not checked.

## Failure-safety assessment

| Control | Audit result |
|---|---|
| Existing run output collision | **Verified guard:** pair validation rejects pre-existing destinations; `run_experiment` also checks and creates with `exist_ok=False`. A simultaneous contender can cause a run to fail, but should not overwrite an existing directory. |
| Pair manifest initial creation | **Verified guard:** exclusive `open("x")` prevents replacement of an existing manifest. |
| Manifest updates | Atomic temporary-file replacement is used, but the ownership check has a narrow check/replace race (L-1). |
| Partial C1/C2 execution | **Verified for ordinary exceptions:** C1 failure is failed; C2 failure after C1 success is partial; no successful pair status is assigned. |
| Failure evidence | **Verified for tested in-simulation exception:** failed run status and JSONL failure record retain pair ID. Failures before run-directory creation are represented in pair-manifest error details, not a run artifact directory. |
| Interrupted process | **Unverified/recovery gap:** a hard termination can leave `running` state; no recovery flow was found. |
| Retry | Existing output protection means retrying the same config/output destinations is rejected. A new destination and manifest are needed; retry semantics are not directly tested. |
| Cleanup | No automatic cleanup or rollback is performed. This preserves partial evidence and successful C1 output when C2 fails. |

## C2 trajectory and RNG assessment

- In `run_experiment`, the actual aggregate is loaded into `model` before
  `shadow_aggregate` runs. The shadow result is assigned to `shadow_state` and
  is not loaded back into the model. The implementation hashes the model before
  and after shadow computation and raises if the hashes differ.
- `shadow_aggregate` creates a list of updates and uses the inspected FedAvg
  and Krum implementations, which compute new aggregate tensors rather than
  performing in-place writes to the input tensors. A helper-level test confirms
  `actual` update tensors remain unchanged for the FedAvg path.
- The C2 trajectory fields named `c1_global_state_*` are snapshots of the
  actual C1-like trajectory inside the C2 execution, not a direct reference to
  a live C1 model. Pair validation separately compares actual C1 and C2 global
  state hashes by round.
- Shadow aggregate hashes are full shadow-state hashes; shadow update hashes
  are computed against the round-start global state. They are joined across
  replay and round records and checked against the summary's shadow aggregate
  list. The hashes cannot be independently recomputed without serialized model
  states.
- Training RNG seeds are domain-derived by seed/namespace/round/client and
  persisted at client and round levels. C2 honest replay reuses the actual
  local-training coordinate for the designated client. The code isolates RNG
  state for training, and CPU tests verify replay and normal-return global RNG
  restoration.
- Client-order permutation, exception-path RNG restoration, and GPU
  determinism are **not verified by tests**.

## Test-quality and 290-test evidence

The existing runtime validation report records the following result from the
previous implementation turn:

- Targeted: **110 passed**, 0 failed, 0 skipped.
- Full backend: **290 passed**, 0 failed, 0 skipped; one
  `StarletteDeprecationWarning` about `httpx` with `starlette.testclient`;
  recorded runtime 25.12 seconds.
- Ruff with `TRY004` excluded: passed.
- Unfiltered changed-file Ruff: one `TRY004` finding at
  `src/securefl/server/simulation.py:53`.

These are **reported prior results**, not a fresh execution during this
read-only audit. The test log itself was not rerun or independently regenerated.
Inspection of tests confirms real `run_experiment` control flow is exercised
with mocked dataset/model components and temporary outputs. A dedicated C1/C2
test delegates local training to the real `train_local`; the newly added
run-pair persistence and failure tests use the synthetic `TrainSpy` path.

The Ruff exclusion is narrowly justified for a scoped check because the
finding is on an unchanged line and related tests explicitly expect
`ValueError` for invalid `clients_per_round` values. It is **not** evidence
that the full changed-file lint is clean: the unfiltered finding remains and
should be assessed separately rather than silently suppressed or changed as
part of this audit.

## Source manifest and protected artifacts

### Source manifest

The exact old/current file hashes are listed under H-1. The source manifest
cannot currently certify a complete current-tree snapshot. The audit did not
regenerate it.

### Multi-Krum m=6 configuration integrity

All eight config hashes match `configs/pilot_mk_m6/manifest.json`; the generator
hash also matches:

| Configuration | SHA-256 |
|---|---|
| `pilot_mnist_multi_krum_m6_identity_seed43.yaml` | `beb9884fba19af5543cabb55c48809cd798f62d72a5c47aebd3230c77005ffd3` |
| `pilot_mnist_multi_krum_m6_none_seed43.yaml` | `25e600723d2d49e6d1d7dd03112805271652fc73b798889a1133a78da4b88b6a` |
| `pilot_mnist_multi_krum_m6_scaled_sign_flip_seed43.yaml` | `406fe6462253b2f0b9e39cc921a60e1898b9b43017129cfd5104de81fe1aa215` |
| `pilot_mnist_multi_krum_m6_sign_flip_seed43.yaml` | `d2c98581f3fa0790e80cefd3f322625afdff575adbfad11768069897a7d43b3b` |
| `pilot_mnist_multi_krum_m6_identity_seed44.yaml` | `e42c10bb2773636d8d5b115f4607bcb60443dc21bac06be0cfeba5dc983334ce` |
| `pilot_mnist_multi_krum_m6_none_seed44.yaml` | `8ff262fcc8ed1e5c3c3d05dc06445e71b6446330be381f2aca7b40650ca95fb1` |
| `pilot_mnist_multi_krum_m6_scaled_sign_flip_seed44.yaml` | `3d2b0b5cd7c474ec564d5335cba21f57a4673e900298496681485dc2144614bd` |
| `pilot_mnist_multi_krum_m6_sign_flip_seed44.yaml` | `1a7423fc4dddd07523ea48e205f4977fc4ba6723e2d853e081ab18805dc13900` |

Generator:

`scripts/generate_pilot_mk_m6_configs.py`  
Expected and current SHA-256:  
`13b739aa969c1ea3aae57c80bfd79cc0e26f2244743d2bed7f541d124296b508`

### Pilot outputs and recovered original

- Historical `results_pilot/`: **26 directories / 52 files**.
- `results_pilot_mk_m6/`: **0 directories / 0 files**.
- No experiment runner or write command targeted historical pilot outputs,
  m=6 configuration files, or the recovered original during this audit.
- The recovered original was not modified by this audit. No independent
  original-vs-copy digest baseline was available here, so this statement
  attests to the actions in this audit, not a forensic comparison of its
  complete prior state.

## Remaining blockers and recommendation

Before calling the runtime pair validator protocol-final:

1. Reconcile the stale/incomplete source manifest, including the exact files and
   current hashes in H-1.
2. Define and implement dataset content identity (content hashes or equivalent
   immutable dataset/split identity) and verify it at run validation.
3. Decide whether pair execution identity must be persisted in run artifacts;
   add a freshness strategy and interruption/recovery semantics if required.
4. Add continuity checks between adjacent round states and cross-check summary
   malicious-client/attack/device fields against diagnostics and config.
5. Add negative tests for corrupted hashes, altered/missing round and RNG
   records, all missing required artifact types, interruption, and manifest
   ownership changes. Add at least one pair-level test with the real local
   trainer if that is part of the acceptance contract.
6. Add a client-order permutation integration test and keep GPU determinism
   explicitly unclaimed unless separately measured.
7. Correct the stale PROTO-01 checklist wording in the remediation plan.
8. Obtain research-owner review of the frozen protocol. This audit performed
   no experiments and supplies no new scientific evidence.

**Final recommendation: NOT READY.** The current code provides useful runtime
pairing and ordinary exception safety, but source reproducibility and dataset
identity are not sufficiently established for protocol finalization. This is a
read-only audit conclusion; no implementation, tests, manifests, configurations,
historical outputs, or recovered-original files were changed.
