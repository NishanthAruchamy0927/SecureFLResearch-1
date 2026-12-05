# C1/C2 Runtime Artifact Pairing and Persistence Validation

## Scope and conclusion

The configuration-level C1/C2 pair gate now continues through real simulation
execution and validates the resulting run artifacts before a pair can be marked
complete. Evidence in this report is limited to deterministic, synthetic CPU
fixtures. No MNIST experiment, m=6 pilot, dataset download, or GPU run was
performed.

**Implementation result:** The synthetic C1/C2 execution path and its persisted
artifacts pass the runtime pairing checks. A failed C2 run is persisted as a
partial pair, and missing, duplicated, mismatched, or post-validation-modified
artifacts are rejected. **Research readiness remains blocked** by the open
protocol, fixed-split, experiment, and publication work recorded in the
independent audit and remediation plan.

## Runtime identity and lifecycle

`securefl run-pair` first validates both configurations, including the shared
`counterfactual.pair_id`, then creates the pair manifest exclusively before
either run starts. The manifest includes both configuration identities and
hashes, the validator source hash, a per-invocation execution ID, and lifecycle
status.

The same pair ID and condition are persisted in each run's `config.json`,
`run_status.json`, `summary.json`, and every `counterfactual.jsonl` record,
including an execution-failure record. Successful run status must be
`completed`; a failed or incomplete run cannot satisfy artifact validation.

Lifecycle outcomes are explicit:

| Situation | Pair status |
|---|---|
| Configuration rejected before execution | `validation.valid=false`; no runner call |
| Both runs pass artifact validation | `completed` |
| C1 fails | `failed` |
| C1 completes but C2 fails | `partial` |
| Runs return but artifact validation fails or raises | `invalid` |

The runner is sequential and does not roll back a successful C1 output when C2
fails. Instead it preserves both run directories and records truthful partial
status and failure details in the pair manifest. Run destinations must be
distinct and absent before execution; collisions are rejected. The initial
manifest is created with exclusive file creation, and subsequent atomic
replacements require matching pair/configuration/execution identity.

## Artifact validation rules

Each run must contain `config.json`, `run_status.json`, `summary.json`,
`metrics.csv`, and `counterfactual.jsonl`. JSON objects reject duplicate keys.
The validator checks:

- The persisted config's canonical hash equals the validated C1 or C2 config
  identity, and the summary's config hash matches it.
- The output directory equals the destination derived from the persisted
  configuration.
- Pair ID, condition, run name, seed, dataset name/partition/root, model,
  aggregator, client count, clients per round, and round count are consistent
  across config, status, summary, and diagnostics.
- Completion state is successful, source hashes are well-formed and equal
  between paired runs, and an optional dataset-manifest hash is well-formed.
- Diagnostics have unique round records and unique client-update records per
  `(round_index, client_id)`, complete expected rounds, participant/update
  correspondence, valid client ranges, deterministic malicious-client
  designation from seed/config, role consistency, valid SHA-256 encodings, and
  consistent global-state joins.
- Per-client RNG stream IDs and derived seeds match the configured seed,
  round, and client coordinates; round-level RNG indexes must join to the
  client records.
- C2 has exactly one shadow replay for each malicious client update. Replay
  stream IDs, actual-update hashes, round-start hashes, shadow aggregate/update
  hashes, trajectory-preservation fields, and summary shadow hashes must join
  to the corresponding records. C1 must not contain C2 shadow artifacts.
- C1/C2 update records match by round and client for stream provenance, local
  and submitted model/update hashes, and global-state hashes. Participants,
  malicious-client sets, and global state before/after each round also match.
- Metrics contain finite evaluation values for every expected round, with no
  missing, duplicate, or out-of-order evaluation round.

An artifact-validation report records byte-level SHA-256 values for each run's
config, status, summary, metrics, and diagnostics. Revalidation against that
prior report detects later file changes. These are audit fingerprints, not
reconstruction artifacts: the underlying tensor payloads are not stored, so a
SHA-256-shaped update hash cannot be independently recomputed from persisted
tensors. Dataset-byte identity is also unverified when a dataset manifest is
absent; this produces a warning rather than a success-shaped assertion.

## Synthetic test evidence

The real `run_experiment` pipeline was exercised with tiny in-memory client
datasets, a deterministic training spy, two rounds, and temporary output
directories. The paired run generated 20 client-update records and four C2
shadow-replay records; persisted pair IDs were checked in status, summary, and
diagnostic files. The serialized pair report was reloaded and revalidated.

The tests also cover:

- C2 evaluation failure after the C2 run directory is created: failure
  diagnostics and failed run status remain, while the pair is `partial`.
- Post-validation pair-ID tampering and summary hash drift.
- Duplicate diagnostic records and missing metrics artifacts.
- Existing output collisions and invalid configuration rejection before a
  runner call.
- Matched client RNG provenance, C1/C2 update and trajectory hash joins, and
  C2 shadow replay not mutating the actual trajectory.
- Local-training deterministic stream behavior and global RNG isolation using
  synthetic data; these do not certify GPU determinism.

### Fresh validation commands and results

Executed from `D:\SecureFLResearch_v2`:

| Command | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest -q tests\test_counterfactual_pair.py tests\test_simulation_integration.py tests\test_counterfactual.py` | **110 passed**, 0 failed, 0 skipped; 23.63 s |
| `.venv\Scripts\python.exe -m pytest -q` | **290 passed**, 0 failed, 0 skipped; 1 Starlette/httpx deprecation warning; 25.12 s |
| `.venv\Scripts\ruff.exe check --ignore TRY004 src\securefl\counterfactual_pair.py src\securefl\server\simulation.py src\securefl\cli.py tests\test_counterfactual_pair.py tests\test_simulation_integration.py` | Passed |
| `.venv\Scripts\ruff.exe check src\securefl\counterfactual_pair.py src\securefl\server\simulation.py src\securefl\cli.py tests\test_counterfactual_pair.py tests\test_simulation_integration.py` | One existing `TRY004` finding at `simulation.py:53`: `ValueError` is suggested to be `TypeError` for a non-integer client count. This line was not changed by this task. |
| `.venv\Scripts\python.exe -m securefl.cli validate-pair --help` | Passed; required C1/C2 config and manifest options displayed |
| `.venv\Scripts\python.exe -m securefl.cli run-pair --help` | Passed; required C1/C2 config and manifest options displayed |

The targeted tests exercise the pipeline and CLI backing functions; the CLI
help checks verify command argument wiring, not a full command-line MNIST run.

## Integrity and scope checks

- All **8/8** m=6 YAML hashes match `configs/pilot_mk_m6/manifest.json`.
- The Multi-Krum config-generator SHA-256 matches:
  `13b739aa969c1ea3aae57c80bfd79cc0e26f2244743d2bed7f541d124296b508`.
- `results_pilot/` still contains **26 directories and 52 files**.
- `results_pilot_mk_m6/` still contains **0 directories and 0 files**.
- No historical run, m=6 config, m=6 manifest, dataset manifest, or source
  manifest was regenerated or intentionally modified. Tests used temporary
  synthetic output directories.
- The recovered original project was not a target of any edit or execution
  command in this task.
- Read-only re-hashing found all **354** files listed in
  `reports/SOURCE_REVISION_MANIFEST.json` present. Three entries no longer match
  their prior hashes: `src/securefl/cli.py`,
  `src/securefl/server/simulation.py`, and
  `tests/test_simulation_integration.py`, all intentionally edited for this
  implementation. The existing source manifest also does not list
  `src/securefl/counterfactual_pair.py`. It was deliberately left unchanged;
  its snapshot is therefore stale/incomplete for the current working tree.
- Historical pilot file counts were checked, but no pre-task per-file digest
  baseline was available in this verification. Preservation is additionally
  supported by the fact that no experiment runner was directed to historical
  output paths.

## Remaining limitations and blockers

1. The checks establish a synthetic CPU software path, not MNIST-level research
   reproducibility, fixed data-split identity, or experimental validity.
2. No GPU determinism claim is supported.
3. Hashes provide tamper-evident joins and byte fingerprints, not tensor
   reconstruction or independent re-computation of model/update hashes.
4. If the dataset manifest is absent, configuration identity is compared but
   dataset bytes are not proven identical.
5. The source revision manifest needs a separately approved refresh before
   release; it was not regenerated here to preserve the no-manifest-overwrite
   constraint.
6. Protocol finalization, research-owner review, and explicit approval remain
   prerequisites for any pilot or confirmatory experiment.
