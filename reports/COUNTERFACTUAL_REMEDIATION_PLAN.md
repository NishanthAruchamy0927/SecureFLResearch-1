# C0-C3 Independent Audit Findings and Remediation Plan

**Prepared:** 2026-12-05  
**Workspace:** `D:\SecureFLResearch_v2`  
**Inputs reviewed:** [`COUNTERFACTUAL_INDEPENDENT_AUDIT.md`](./COUNTERFACTUAL_INDEPENDENT_AUDIT.md), [`EXPERIMENTAL_PROTOCOL.md`](../research/EXPERIMENTAL_PROTOCOL.md), [`PROJECT_COMPLETION_TRACKER.md`](../PROJECT_COMPLETION_TRACKER.md), and [`MULTI_KRUM_PARAMETER_DECISION.md`](../MULTI_KRUM_PARAMETER_DECISION.md).  
**Plan status:** Findings are open unless an evidence item below is already verified. This is a plan, not implementation or a claim of resolution.  
**Scope boundary:** No implementation, configuration, manifest, historical result, or recovered-original file was changed. No experiment was launched. The tracker was not edited because the audit corroborates its existing partial/draft statuses rather than supplying a basis for a completion-score correction.

## Severity summary

| Severity | Count | Interpretation |
|---|---:|---|
| Critical | 0 | The audit identified no confirmed CPU-path defect that silently changes a condition or applies C2's shadow state to the actual model. |
| High | 4 | Must be resolved or explicitly bounded before protocol freeze or valid paired interpretation. |
| Medium | 13 | Material validation, scientific-evidence, provenance, or protocol-quality gaps. |
| Low | 3 | Non-blocking precision or future-proofing improvements. |

Counts refer to the 20 distinct findings below. GPU-01 is Medium for an explicitly CPU-only protocol and becomes High if GPU results are included in the frozen study scope.

## Grouped findings

### C0-C3 execution correctness

#### EXE-01 — Assert that non-identity attacks change the submitted update

- **Severity:** Medium
- **Exact audit finding:** “The C1 integration test should more explicitly assert that the malicious submitted update differs from its raw local state for a non-identity attack.”
- **Relevant code:** `run_experiment` in [`simulation.py`](../src/securefl/server/simulation.py), especially attack dispatch and `raw_updates` / `submitted_updates`; [`test_simulation_integration.py`](../tests/test_simulation_integration.py).
- **Why it matters:** A test can pass while the configured attack is not applied, if it only compares two identically misconfigured runs. A missed attack would invalidate attack-condition conclusions.
- **Evidence required:** For a deterministic synthetic sign-flip case, malicious-client `client_update_sha256` differs from `submitted_update_sha256`; benign-client hashes match. For identity attack, raw and submitted hashes match.
- **Proposed remediation:** Strengthen assertions in the existing integration test; do not alter attack semantics to satisfy tests.
- **Tests needed:** C1 sign-flip dispatch with at least one malicious and one benign client; identity C1 no-op; label-flip path separately remains a data-label transformation rather than a submitted-state transform.
- **Dependencies/blockers:** None; can be completed before experiments.

#### EXE-02 — Verify identity-control diagnostic identity, not only trajectory equality

- **Severity:** Medium
- **Exact audit finding:** “The latter [C0/identity-C1 comparison] does not explicitly assert the malicious-client metadata and raw/submitted hashes for the identity C1 run.”
- **Relevant code:** `attack_execution`, malicious-client fields, and client-update records in `run_experiment`; identity tests in [`test_counterfactual.py`](../tests/test_counterfactual.py) and [`test_simulation_integration.py`](../tests/test_simulation_integration.py).
- **Why it matters:** Equal model trajectories alone do not prove the run was recorded as identity C1 rather than silently treated as C0.
- **Evidence required:** Identity C1 summary retains its configured attack and two designated clients, marks the intended client roles/control execution, and has equal raw/submitted update hashes; C0 remains recorded as C0 with no malicious clients.
- **Proposed remediation:** Add explicit summary/diagnostic assertions to the identity-C1 versus C0 integration test.
- **Tests needed:** Real local-trainer CPU test for identity-C1 and C0, asserting both trajectory equality and distinct condition/provenance semantics.
- **Dependencies/blockers:** EXE-01 is complementary but not a strict prerequisite.

### RNG determinism and independence

#### RNG-01 — Demonstrate actual local-training invariance to client execution order

- **Severity:** Medium
- **Exact audit finding:** “There is no integration test that reverses or permutes client execution order and compares each client's resulting update hash.”
- **Relevant code:** Per-round participant iteration in `run_experiment`; `derive_stream_seed` and `isolated_training_rng` in [`counterfactual.py`](../src/securefl/counterfactual.py); `train_local` in [`train.py`](../src/securefl/clients/train.py).
- **Why it matters:** This is the protocol's evidence for schedule/order-independent client randomness. Seed-coordinate unit tests do not establish that the real training path is independent of call order.
- **Evidence required:** Two otherwise identical CPU synthetic runs with a deliberate participant-order permutation produce the same per-`(round, client_id)` local and submitted update hashes and same final trajectory when aggregation order is held semantically equivalent.
- **Proposed remediation:** Add an integration test that deliberately permutes dispatch while preserving participant identities and aggregation semantics. Document what “execution-order independence” does and does not cover.
- **Tests needed:** Real `train_local`, at least two rounds, mixed clients, hash comparison keyed by round/client; include an additional C2 replay in one run to check it does not perturb subsequent client streams.
- **Dependencies/blockers:** Test fixture needs a safe test-only way to inject client order. No experiment required.

#### RNG-02 — Qualify “independent streams” and collision claims

- **Severity:** Low
- **Exact audit finding:** “The stream-collision test checks that a few distinct coordinates produce distinct seeds; it does not establish collision impossibility.” The audit notes 64-bit truncation makes collision risk negligible for this scope, not mathematically zero.
- **Relevant code:** `derive_stream_seed` and `stream_identifier` in [`counterfactual.py`](../src/securefl/counterfactual.py); stream tests in [`test_counterfactual.py`](../tests/test_counterfactual.py).
- **Why it matters:** “Independent” can be read as a formal statistical-independence guarantee rather than deterministic domain-separated pseudorandom streams.
- **Evidence required:** Defined operational claim and documented seed domain; tests establish repeatability and separation for representative coordinates, not cryptographic or mathematical non-collision.
- **Proposed remediation:** Describe these as independently derived deterministic pseudorandom streams; retain the 64-bit collision caveat. Do not inflate tests into a proof.
- **Tests needed:** Boundary/coordinate encoding cases and uniqueness smoke checks over a deterministic finite sample, if useful. No test can prove absence of all collisions.
- **Dependencies/blockers:** None.

#### RNG-03 — Verify RNG restoration when local training raises

- **Severity:** Medium
- **Exact audit finding:** “The global RNG test does not test exception-path restoration.”
- **Relevant code:** `isolated_training_rng` in [`counterfactual.py`](../src/securefl/counterfactual.py); seeded `train_local` in [`train.py`](../src/securefl/clients/train.py).
- **Why it matters:** If an exception leaks altered global RNG state, retries or subsequent clients may depend on failure order, complicating deterministic replay and recovery.
- **Evidence required:** Python, NumPy legacy, PyTorch CPU, and (where available) selected CUDA RNG states after an injected training exception equal the pre-call states.
- **Proposed remediation:** Add a test around the context manager or real local-training path that raises after consuming each supported RNG.
- **Tests needed:** CPU exception injection mandatory; CUDA variant conditional on available test hardware, with no claim when skipped/unavailable.
- **Dependencies/blockers:** CUDA proof depends on GPU-capable CI if required; CPU check is independent.

#### RNG-04 — Keep worker/external-library randomness outside certified scope

- **Severity:** Medium
- **Exact audit finding:** “Worker-process seeding and future stochastic transforms/workers are not covered”; randomness from external libraries not routed through Python/NumPy/PyTorch is not certified.
- **Relevant code:** `DataLoader` construction in [`train.py`](../src/securefl/clients/train.py); protocol RNG scope in [`EXPERIMENTAL_PROTOCOL.md`](../research/EXPERIMENTAL_PROTOCOL.md).
- **Why it matters:** Future nonzero worker counts, stochastic transforms, or external RNG users could invalidate common-random-number assumptions without changing the current seed utility.
- **Evidence required:** Frozen supported-worker and transform policy, plus a test if worker count or stochastic transforms are enabled.
- **Proposed remediation:** For current protocol, explicitly freeze `num_workers=0` and no unseeded stochastic transform/external RNG usage, or implement deterministic worker initialization and generator plumbing before enabling them.
- **Tests needed:** If enabling workers/transforms, repeat-run and order-permutation integration tests using the actual loader configuration.
- **Dependencies/blockers:** Depends on data-pipeline design and the dataset-split implementation.

### C2 shadow replay and trajectory preservation

#### C2-01 — Expand ownership/non-mutation coverage across states and aggregators

- **Severity:** Medium
- **Exact audit finding:** “No property/fuzz test checks all model buffers, aggregators, and attack types.”
- **Relevant code:** `replay_honest_update` and `shadow_aggregate` in [`counterfactual.py`](../src/securefl/counterfactual.py); C2 branch in [`simulation.py`](../src/securefl/server/simulation.py).
- **Why it matters:** Existing tests establish non-mutation for representative tensors and an end-to-end FedAvg trajectory; other aggregators/buffers could have mutation or aliasing behaviors not represented by those cases.
- **Evidence required:** Input-state snapshots remain hash-identical after replay and shadow calculation; actual C2 trajectory remains unchanged for each supported aggregator/configuration class claimed by the protocol.
- **Proposed remediation:** Add parameterized mutation-sentinel tests for FedAvg/FedProx/Krum/Multi-Krum and model state containing representative buffers, plus validation for replay IDs/weights matching participants.
- **Tests needed:** Unit-level state immutability tests; integration-level C1/C2 global-hash comparison for each supported aggregator where feasible. Focus especially on robust aggregator selection and buffer-bearing models.
- **Dependencies/blockers:** Requires deciding supported model-buffer semantics; synthetic CPU tests can be added without experiment execution.

#### C2-02 — Define the scientific comparison boundary for C2

- **Severity:** Medium
- **Exact audit finding:** The audit confirms C2 is “a conditional one-step influence” at each C1 round-start state, not a second actual trajectory; only the shadow aggregate represents the honest-replay counterfactual.
- **Relevant code:** C2 branch in [`simulation.py`](../src/securefl/server/simulation.py); protocol sections 5 and 8 in [`EXPERIMENTAL_PROTOCOL.md`](../research/EXPERIMENTAL_PROTOCOL.md).
- **Why it matters:** A shadow aggregate hash can be mistaken for a recursively simulated honest trajectory, which would overstate what C2 measures.
- **Evidence required:** Protocol, record schema, analysis labels, and report language consistently call C2 a one-step conditional shadow comparison and do not treat shadow states as subsequent round inputs.
- **Proposed remediation:** Audit downstream API/report/dashboard labels and protocol definitions; require explicit C1/C2 naming in analysis outputs.
- **Tests needed:** Assert the next round starts from the actual C1 global state, not the prior shadow result; test report/API field labels if they expose shadow metrics.
- **Dependencies/blockers:** Requires reviewing consumers of `shadow_aggregate_hashes` and agreeing on estimand wording.

### Hashing and persisted provenance

#### HASH-01 — Decide whether hash fingerprints suffice or tensor reconstruction is required

- **Severity:** High
- **Exact audit finding:** “Diagnostics retain hashes and identifiers, not full tensors, so they permit comparison checks but cannot independently reconstruct or recompute updates.”
- **Relevant code:** `state_sha256`, `update_sha256`, `make_replay_record` in [`counterfactual.py`](../src/securefl/counterfactual.py); JSONL/summary persistence in [`simulation.py`](../src/securefl/server/simulation.py).
- **Why it matters:** If the reproducibility requirement means independent recalculation, hashes alone are insufficient. If the requirement is only integrity comparison, the current artifact is adequate but must not be described as reconstruction.
- **Evidence required:** A written research requirement selecting either (a) hash-based audit fingerprints or (b) full replay/recalculation artifacts. If (b), a disposable test run can demonstrate artifact-based recomputation without launching a research experiment.
- **Proposed remediation:** Prefer the least-data option consistent with research needs: clarify protocol/report wording to “hash-auditable” if reconstruction is not required. Otherwise design a versioned, access-controlled tensor artifact format and storage/retention policy before adding persistence.
- **Tests needed:** For hash-only policy, schema checks and recomputation of hashes from available test states. For tensor policy, round-trip and independent recomputation test from saved tensors.
- **Dependencies/blockers:** Research decision on auditability vs reconstruction; storage/privacy implications if tensors are retained.

#### HASH-02 — Define update-hash semantics for non-floating state

- **Severity:** Low
- **Exact audit finding:** `update_sha256` hashes non-floating client tensor values rather than a subtraction; the audit flags this as an implementation detail if model buffers are introduced.
- **Relevant code:** `update_sha256` in [`counterfactual.py`](../src/securefl/counterfactual.py).
- **Why it matters:** A digest labeled an “update” should have unambiguous semantics for integer counters or other non-floating buffers; current models/tests may not expose this distinction.
- **Evidence required:** Defined policy for model state entries that are not floating point and tests that pin the resulting hash semantics.
- **Proposed remediation:** Either exclude non-parameter buffers from update hashes with explicit documentation, encode a tagged “state value” component, or define a discrete delta operation where meaningful. Do not silently coerce integer values.
- **Tests needed:** Test integer/bool buffer states, unchanged and changed values, dtype/shape mismatch, and stable canonical encoding.
- **Dependencies/blockers:** Coordinate with C2-01 model-buffer coverage.

#### HASH-03 — Add a schema-level persistence contract

- **Severity:** Medium
- **Exact audit finding:** “There is no versioned schema test for the full JSONL/summary contract.”
- **Relevant code:** Diagnostic record creation and serialization in [`simulation.py`](../src/securefl/server/simulation.py); test helpers in [`test_simulation_integration.py`](../tests/test_simulation_integration.py).
- **Why it matters:** Field omissions, inconsistent IDs, or incompatible formats can break audits and consumers while current tests still pass.
- **Evidence required:** Every expected record type contains required keys/types, consistent seed/round/client joins, one round-state record per round, expected C2 replay records, summary hashes matching corresponding round records, and parseable status/config files.
- **Proposed remediation:** Define a small versioned schema or explicit required-field contract; add integration assertions. Avoid adding a schema framework unless repository conventions justify it.
- **Tests needed:** C0, C1, C2, C3 persistence tests with expected record counts/joins; failure-path schema test; summary-to-JSONL shadow-hash equality.
- **Dependencies/blockers:** Decide whether to version existing artifacts now or only add schema assertions for the current format.

#### HASH-04 — Preserve independent historical-result integrity evidence

- **Severity:** Medium
- **Exact audit finding:** Current source/config manifests verify, but “they do not establish historical result-file identity against a separate baseline hash set; no such baseline was independently recalculated in this audit.”
- **Relevant files:** `results_pilot/`, `reports/PILOT_RECONCILIATION.md`, and any archived pre-change hash inventory.
- **Why it matters:** Directory/file counts establish inventory shape, not that historical bytes are unchanged relative to a trusted prior baseline.
- **Evidence required:** Compare every historical result file against a trusted pre-integration hash inventory or signed/archive baseline; identify any absent baseline explicitly.
- **Proposed remediation:** If a trustworthy prior hash list exists, run read-only comparison and preserve the result. If not, document that exact historical-byte preservation cannot be independently established retroactively; do not create a “baseline” now and represent it as historical evidence.
- **Tests needed:** Deterministic inventory/hash verification script test against a fixture; actual historical comparison remains an audit operation.
- **Dependencies/blockers:** Availability and provenance of a pre-change baseline.

### Test coverage and test quality

#### TEST-01 — Assert diagnostic fields and per-round/client joins

- **Severity:** Medium
- **Exact audit finding:** “The C1/C2 test does not assert ... every expected diagnostic key/value for every condition. Some persistence is checked ... but there is no versioned schema test.”
- **Relevant code:** Diagnostic persistence in `run_experiment`; [`test_simulation_integration.py`](../tests/test_simulation_integration.py).
- **Why it matters:** Incomplete records can make a correct execution unverifiable or mislabelled.
- **Evidence required:** Record-level contract checks for condition, seed, round, client identity, attack status, stream provenance, global-state hash, and C2 shadow lineage.
- **Proposed remediation:** Implement HASH-03 as the persistence-contract task and include cases for each condition.
- **Tests needed:** See HASH-03; avoid duplicative ad hoc assertions if a shared validator is added.
- **Dependencies/blockers:** HASH-03.

#### TEST-02 — Separate software tests from dataset/research evidence

- **Severity:** High
- **Exact audit finding:** “Integration evidence is synthetic and narrow: it does not validate MNIST transforms/partitions, GPU kernels, large model buffers, or research outcomes.”
- **Relevant code/tests:** Synthetic pipeline fixture in [`test_simulation_integration.py`](../tests/test_simulation_integration.py); dataset loading/partition implementation.
- **Why it matters:** Passing synthetic tests establishes control flow, not correctness of MNIST preprocessing, partition matching, statistical conclusions, or model performance.
- **Evidence required:** After split and protocol freeze, non-confirmatory deterministic MNIST smoke checks with verified data manifest and explicit approval; later, separately approved pilot/confirmatory runs.
- **Proposed remediation:** Keep software correctness claims and research-result claims separate. Implement the fixed dataset split first; do not use synthetic test success as experiment evidence.
- **Tests needed:** Dataset split unit tests with exact disjoint counts/no leakage; CPU smoke integration against already-present verified MNIST data if approved. Research experiments remain separately authorized.
- **Dependencies/blockers:** Dataset split specification and existing dataset availability; explicit approval for any run that writes research outputs.

### Protocol inconsistencies

#### PROTO-01 — Enforce matched C1/C2 run configurations

- **Severity:** High
- **Exact audit finding:** “Cross-run matched configuration is not enforced. The runner validates each run independently; nothing rejects a mismatched C1/C2 pair.”
- **Relevant code/files:** `validate_config` in [`validation.py`](../src/securefl/validation.py), run config persistence in [`simulation.py`](../src/securefl/server/simulation.py), protocol section 5.
- **Why it matters:** A C1-C2 difference is interpretable only if seed, partition, identities, schedule, training, aggregator, attack, and `f_assumed` match as prescribed. Mismatches can invalidate the paired comparison.
- **Evidence required:** A pair-manifest validator reports equality for all required fields and rejects mismatched pairs before analysis; actual participant and stream IDs agree by `(round, client_id)`.
- **Proposed remediation:** Add a deterministic pair-validation utility or manifest check. Do not force identical attack field values if the protocol intends the same attack in C1 and C2; make the comparison rules explicit.
- **Tests needed:** Valid pair accepted; each scientifically relevant field mismatch independently rejected; recorded schedule/IDs/streams compared after synthetic runs.
- **Dependencies/blockers:** Define canonical paired fields and whether output directories may belong to separate run configs. This is the recommended first implementation task.

#### PROTO-02 — Finish draft protocol items before declaring freeze

- **Severity:** High
- **Exact audit finding:** “Protocol status remains draft” and does not resolve “the data split, attack assumptions, hypotheses, seed set, or primary statistical family.”
- **Relevant files:** [`EXPERIMENTAL_PROTOCOL.md`](../research/EXPERIMENTAL_PROTOCOL.md), dataset loading/partition code, attack definitions, analysis scripts.
- **Why it matters:** A protocol cannot be frozen while endpoint, split, threat assumptions, hypotheses, and multiplicity family remain open; doing so after observing confirmatory outcomes risks post hoc changes.
- **Evidence required:** Versioned protocol with fixed 55k/5k/10k split implementation and tests; exact attack formulas/attacker knowledge; frozen hypotheses, seed set, primary endpoint, correction family, and treatment comparisons; review sign-off before confirmatory data is examined.
- **Proposed remediation:** Complete the split and specification review in dependency order. Record any intentionally unsupported condition and limit the claims accordingly.
- **Tests needed:** Split reproducibility/no-leakage tests; attack formula tests against hand-calculated small inputs; analysis-plan validation tests and config manifest checks.
- **Dependencies/blockers:** Research-owner decisions on attack assumptions and statistical family; split design must precede any MNIST runs.

#### PROTO-03 — Use precise C2 estimand language in every consumer

- **Severity:** Medium
- **Exact audit finding:** The audit establishes C2 as conditional one-step influence at each C1 round-start state, not a recursively simulated second trajectory.
- **Relevant files/functions:** Protocol section 5; `shadow_aggregate` in [`counterfactual.py`](../src/securefl/counterfactual.py); API/dashboard/report consumers.
- **Why it matters:** Combining per-round shadow hashes as if they were a complete alternate trajectory changes the scientific estimand.
- **Evidence required:** API, UI, reports, and analysis label C2 shadow results as round-conditional, and no consumer feeds shadow output to the next round.
- **Proposed remediation:** Search and update terminology at downstream consumers after confirming their actual data behavior; preserve historical labels where needed.
- **Tests needed:** Consumer tests asserting shadow data is displayed separately from actual trajectory and round-state sequencing uses actual global hashes.
- **Dependencies/blockers:** Depends on consumer inventory and agreed estimand language.

#### PROTO-04 — Distinguish C3 sensitivity from same-federation treatment effects

- **Severity:** Medium
- **Exact audit finding:** The audit confirms C3 is an eight-client sensitivity condition and “not a same-size C0 treatment.”
- **Relevant files:** Protocol section 5; experiment matrix and comparison/analysis scripts.
- **Why it matters:** C3 intentionally changes federation size, so differences from C0-C2 include client-count effects.
- **Evidence required:** Protocol and analysis explicitly prohibit treating C3-C0 as an isolated attack effect; tables display active-client counts.
- **Proposed remediation:** Preserve the existing caveat and ensure future report/analysis grouping carries `num_clients` and active IDs.
- **Tests needed:** Analysis validation rejects or warns on contrasts with incompatible federation sizes unless labeled sensitivity.
- **Dependencies/blockers:** Analysis schema and planned contrasts.

#### PROTO-05 — Preserve Multi-Krum parameter distinctions

- **Severity:** Low
- **Exact audit finding:** The independent audit found no Multi-Krum decision mismatch; the protocol/decision correctly distinguish Krum score-neighbor count from Multi-Krum selection count, set primary `m=6` for `n=10,f_assumed=2`, and preserve historical `m=8` under its separate assumption.
- **Relevant files:** [`MULTI_KRUM_PARAMETER_DECISION.md`](../MULTI_KRUM_PARAMETER_DECISION.md), protocol section 6, `configs/pilot_mk_m6/manifest.json`.
- **Why it matters:** Keeping this explicit prevents incompatible historical and revised results from being silently combined.
- **Evidence required:** Continue verifying config hashes and retain `m` and `f_assumed` as grouping keys in all future analysis.
- **Proposed remediation:** No immediate change indicated; require future analysis/report checks to keep m/f strata distinct.
- **Tests needed:** Analysis test that rejects a pooled Multi-Krum comparison across incompatible m/f values without explicit sensitivity labeling.
- **Dependencies/blockers:** Future analysis implementation.

### GPU determinism limitations

#### GPU-01 — Scope GPU claims and capture backend flags

- **Severity:** Medium; **High if GPU results are included in the frozen protocol**
- **Exact audit findings:** “CPU tests do not establish CUDA determinism”; selected CUDA RNG state is isolated but backend/kernel behavior is not validated. Also, “CuDNN is controlled but not recorded in `summary.json`.”
- **Relevant code/files:** `set_seed` in [`utils.py`](../src/securefl/utils.py), `isolated_training_rng` in [`counterfactual.py`](../src/securefl/counterfactual.py), summary generation in [`simulation.py`](../src/securefl/server/simulation.py), protocol section 8.
- **Why it matters:** Seed isolation is not equivalent to deterministic GPU kernels or cross-device reproducibility. Missing flags reduce run provenance.
- **Evidence required:** Either freeze the study to CPU and state that GPU is unsupported/unverified, or record backend flags/device/software and run repeated GPU determinism tests on the target hardware.
- **Proposed remediation:** Before protocol freeze, select CPU-only versus GPU-in-scope. If GPU remains in scope, persist cuDNN deterministic/benchmark flags and relevant backend/device versions; test repeated fixed-seed C0/C1/C2 runs on supported hardware and document any nondeterministic operations.
- **Tests needed:** GPU conditional repeat-run hashes for local updates and global trajectory; CPU tests for persisted backend flags and serialization.
- **Dependencies/blockers:** Hardware/CI availability and protocol scope decision. Do not claim GPU determinism from configuration flags alone.

## Minimum remediation to move from NOT READY to READY for protocol freeze

“READY” here means the software and protocol are sufficiently specified and validated to freeze the plan; it does **not** mean experiments are complete or scientific claims have been established.

Required before freeze:

1. **Complete PROTO-01:** Config-level equality, pre-execution gating, runtime artifact pairing, and local source/dataset identity verification are implemented. Fresh evidence is recorded in [`SOURCE_DATASET_REPRODUCIBILITY_REPORT.md`](./SOURCE_DATASET_REPRODUCIBILITY_REPORT.md). Remaining runtime limits include execution-ID binding, adjacent-round continuity, broader negative-path tests, and an immutable external provenance anchor; the fixed split and broader protocol decisions also remain open.
   > **Status update 2026-12-06 (completion work; see `PROJECT_COMPLETION_AUDIT.md`):** execution-ID binding of every run artifact (M-1), within-run state-chain and summary-semantics checks (M-2), interruption handling plus `securefl reconcile-pair` (M-3), the negative-path and real-trainer pair tests (M-4), a client-order permutation test and GPU pair evidence (M-5), the pre-replacement manifest re-check (L-1), and the fixed 55k/5k/10k split are now implemented and tested. An immutable *external* provenance anchor is still not provided. The text of item 1 above is kept as written at the time.
2. **Resolve the execution-test blockers:** Add the client-order permutation integration test (RNG-01), non-identity/identity effect assertions (EXE-01/02), exception RNG restoration (RNG-03), and the versioned persistence/joins contract (HASH-03/TEST-01).
3. **Choose the artifact guarantee:** Resolve HASH-01 as hash-audit fingerprints versus full reconstruction; document the selected contract. Define non-floating update-hash behavior (HASH-02) before supporting buffer-bearing models.
4. **Freeze the data/protocol specification:** Implement and test the fixed split; freeze attack formulas and attacker knowledge, hypotheses, endpoints, seed set, correction family, and C2/C3 interpretation (PROTO-02/03/04).
5. **Explicitly bound platform guarantees:** Select CPU-only or GPU-in-scope. If GPU-in-scope, complete GPU-01 evidence; if CPU-only, state that scope and retain a clear GPU limitation.
6. **Run targeted and full software tests after changes** and update evidence reports with actual command output. Do not use prior 235-test counts as evidence for untested remediation.
7. **Obtain research-owner review of the final protocol** before any confirmatory data is collected or interpreted.

Not required to freeze a CPU-only protocol, provided it is explicitly scoped and disclosed: GPU determinism certification, full tensor artifact retention if hash-based auditability is accepted, and a retroactive historical hash baseline if none exists. These remain limitations and must not be represented as completed.

## Recommended dependency order

1. **Protocol decisions first (no code):** Decide paired fields, hash-versus-reconstruction requirement, CPU/GPU scope, C2 estimand wording, C3 contrast policy, and whether historical baseline hashes exist.
2. **Paired C1/C2 config validation:** Implemented; see the status update below. Config matching is now fail-closed in the `run-pair` CLI.
3. **Close direct execution-test gaps:** RNG-01, EXE-01, EXE-02, RNG-03, then C2-01 mutation coverage. Keep all runs synthetic and in temporary directories.
4. **Add paired-run artifact validation:** Implemented for synthetic CPU execution. See [`C1_C2_RUNTIME_ARTIFACT_VALIDATION.md`](./C1_C2_RUNTIME_ARTIFACT_VALIDATION.md). Research-run dataset identity and reconstruction evidence remain open.
5. **Define and test persistence:** HASH-02 and HASH-03/TEST-01; settle artifact retention before changing the on-disk contract.
6. **Implement and test the fixed data split:** Only after the dataset/split specification is decided. Do not launch research runs as part of this task.
7. **Update protocol and consumers:** Apply PROTO-02 through PROTO-05 and RNG-02/RNG-04 wording; ensure the current draft explicitly records accepted limitations.
8. **Platform validation:** CPU-only provenance checks, or GPU-01 tests if GPU is in scope.
9. **Fresh verification and review:** Focused tests, complete backend suite, manifest/inventory checks read-only, and research-owner protocol sign-off.

## Tracker impact

No completion percentage or phase-status increase is justified by this task. Runtime pair validation is now demonstrated on synthetic CPU fixtures, but the broader research protocol, fixed-split, controlled experiments, and publication blockers remain. The tracker therefore remains unchanged; do not increase project completion until broader acceptance criteria are met.

## Original recommended first implementation task — implemented

The config-manifest validator and pre-execution gate have been implemented as recorded in the status update below. Runtime artifact matching is now also implemented for synthetic CPU runs, but this does not close data-byte identity, reconstructibility, or research-run verification.

**Next implementation task:** finalize the fixed dataset split and protocol, then obtain research-owner approval before executing any paired experiment.

## Implementation status update — paired configuration validation

**Status:** Config-level validator and pre-execution CLI gate implemented; the broader paired-run evidence requirement remains partially open.

- New [`counterfactual_pair.py`](../src/securefl/counterfactual_pair.py) loads both YAML files with duplicate-key/merge-key rejection, validates each against simulation rules and a strict reviewed-key schema, requires a shared pair ID, compares all settings except the three documented differences, and returns deterministic config/raw hashes plus matching/mismatched fields and reasons.
- New CLI commands `securefl validate-pair` and `securefl run-pair` use the validator. `run-pair` writes a validation report with exclusive creation before invoking either simulation. Invalid configuration pairs and pre-existing/equal output destinations are rejected before runner invocation; failure reports include both config identities and reasons.
- New [`test_counterfactual_pair.py`](../tests/test_counterfactual_pair.py) covers allowed differences, mismatches across run/data/model/training/federation/attack, missing required/optional fields, pair IDs and conditions, unexpected fields, malformed/duplicate YAML, type distinctions, deterministic key-order behavior, hashes, no-overwrite manifests, and runner non-invocation on invalid pairs.
- New [`C1_C2_CONFIGURATION_VALIDATION.md`](./C1_C2_CONFIGURATION_VALIDATION.md) documents the contract and CLI use.
- Verification: focused pair tests **49 passed**; full backend suite **284 passed, 0 failed, 0 skipped, 1 deprecation warning, 28.61 s**; Ruff format/check passed. Eight m=6 configuration hashes and generator hash still match; historical pilot inventory remains 26 directories/52 files; m=6 output remains empty.
- **Status at this implementation milestone:** The validator did not yet compare post-run participant, stream, or update records, and config-level equivalence could not prove identical data bytes. This milestone status was superseded by the runtime artifact-pairing implementation and source/dataset identity controls documented below; their remaining limitations are listed in the latest evidence section.
- **Tracker:** No project completion percentage/status change is justified yet; runtime pair evidence and other protocol-freeze blockers remain.

## Implementation status update — runtime artifact validation

**Status:** Runtime identity, persistence, artifact pairing, and failure lifecycle checks are implemented and tested on synthetic CPU data. The result is not research-run or GPU evidence.

- [`run_validated_pair`](../src/securefl/counterfactual_pair.py) writes a non-overwriting manifest before either run, carries a per-execution identity, records C1/C2 execution states, and marks the pair `completed` only after artifact validation. C1 failure is `failed`; C2 failure after C1 completion is `partial`; invalid artifacts are `invalid`.
- [`run_experiment`](../src/securefl/server/simulation.py) persists the pair ID in status, summary, and each diagnostics record, and now records the configured round count in the summary.
- Runtime validation checks persisted config identity/hash, output destination, run status, pair and run identity, seed/data/model/aggregator/round metadata, diagnostic identities, per-round and per-client correspondence, RNG stream provenance, update/global/shadow hash joins, C2 trajectory-preservation fields, metric-round coverage, and artifact-byte hashes. Revalidation against the saved artifact report detects subsequent changes to config/status/summary/metrics/diagnostics.
- At this runtime-validation milestone, the validator source hash was linked in the pair manifest and dataset manifests remained optional. This behavior is superseded by the source/dataset identity implementation below: new pair executions now require verified source and dataset identities. Tensor payloads are not persisted, so model/update hashes remain audit fingerprints and do not permit independent tensor reconstruction.
- Tests use the actual `run_experiment` control flow with synthetic in-memory data. They cover successful two-round pairing, persisted identity, C1/C2 hashes and streams, post-validation tampering, duplicate/missing artifacts, and a C2 failure that leaves preserved failure evidence and a partial pair.
- Fresh verification: targeted counterfactual/pair tests **110 passed in 23.63 s**; full backend suite **290 passed, 0 failed, 0 skipped, 1 Starlette/httpx deprecation warning, 25.12 s**. Ruff passes with `TRY004` ignored; the unfiltered changed-file check reports one existing `TRY004` at `simulation.py:53`, outside the changed logic. Pair CLI validation-manifest and execution-failure paths are covered by tests, and both pair CLI help commands pass.
- Read-only integrity check: all eight m=6 configs and generator hash match; 26 legacy pilot directories/52 files remain, and the m=6 output tree remains empty. The old source manifest has 354 present entries, with three expected edited-file hash mismatches and no entry for the pair validator; it was not regenerated.
- **Still open at this milestone:** fixed-split implementation and validation, actual approved experiments, GPU determinism (if in scope), reconstructible state artifacts, dataset identity for datasets not locally available, and the wider protocol/publication blockers. No experiment was launched.
- **Tracker:** No score/status change is justified; the runtime evidence advances one implementation item but does not close the broader partial research phases.

## Implementation status update — source and dataset reproducibility identity

**Status:** Source and local dataset-byte identity controls are implemented and verified. This work does not implement the proposed 55k/5k/10k fixed split or constitute a protocol freeze.

- **Audit H-1 acceptance:** The prior 354-entry source manifest is preserved at `reports/SOURCE_REVISION_MANIFEST_PRE_RECONCILIATION_2026-12-05.json`. The reconciled schema-v1 manifest contains 201 ordered source/configuration/test/protocol/documentation entries. It excludes generated caches, virtual environments, result/output trees, backups, raw/processed data, manifest snapshots, the self-referential report, secret-named files and machine-local editor settings. The verifier detects changed, missing and newly eligible files. Comparison with the archived snapshot found 8 changed listed hashes, 163 entries intentionally omitted by the new scope, and 10 current entries absent from the old snapshot; all paths and old/current hashes are in the reproducibility report.
- **Audit H-2 acceptance:** `data/mnist_dataset_identity.json` records all 8 locally present MNIST raw/compressed artifacts, byte lengths and SHA-256 digests, the upstream URLs listed by the inspected torchvision loader, its version and transform. The local acquisition URL and semantic dataset release version are explicitly unknown, not invented. Verification re-hashes files and rejects missing, changed, unexpected or malformed artifacts. The older `data/manifest.json` was retained unchanged. The torchvision-declared MD5s for the four compressed upstream resources also match the local files.
- **Runtime provenance:** Each new run verifies the current source manifest before dataset loading, verifies the dataset artifact manifest, and persists the source manifest file hash/content aggregate, dataset identity and artifact hashes, configuration seed, train/test boundary, and a deterministic client-partition identity. C1/C2 artifact validation requires and compares the source, dataset and split identities.
- **Split evidence and limitation:** The current IID/Dirichlet procedure records algorithm version, NumPy version, seed, partition parameters, client counts and a digest over exact client assignments; tests check deterministic replay, complete coverage and overlap rejection. The protocol's proposed 55k/5k/10k train/validation/test split remains unimplemented; current MNIST still uses the upstream train/test sets and has no validation split.
- **Fresh verification:** `python -B -m pytest -p no:cacheprovider tests\test_provenance.py tests\test_simulation_integration.py tests\test_counterfactual_pair.py -q` — **107 passed in 31.03 s**; `python -B -m pytest -p no:cacheprovider -q` — **299 passed, 0 failed, 0 skipped, 1 Starlette/httpx deprecation warning, 25.15 s**. Ruff check on the 9 changed files passed with only the pre-existing `TRY004` rule excluded; Ruff formatting passed. The unfiltered check reports exactly the existing `TRY004` at `simulation.py:53`; it is unchanged, and existing behavior/tests require `ValueError` for that validation case.
- **CLI and integrity evidence:** Source CLI `--verify` reported valid with 201 files, no missing/changed/unexpected entries. The no-download dataset identity command reported valid with manifest SHA-256 `57f2b0517acdacf89ab3d34f1acaa00be2e505ed995904773248cf152e8829fc`. All eight m=6 hashes and the generator hash match; 26 legacy pilot directories/52 files remain, m=6 output remains empty, and the legacy `data/manifest.json` SHA-256 remains unchanged.
- **Scope boundary:** No MNIST experiment, m=6 pilot, dataset download, or final ZIP was run or created. The existing recovered-original directory was not targeted.
- **Tracker:** No completion percentage or phase-status increase is justified. The source/dataset identity blockers are addressed, but fixed-split finalization, research-owner protocol approval, authorized experiments, statistical analysis, publication and release checks remain open.
