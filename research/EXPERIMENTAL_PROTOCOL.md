# Revised Experimental Protocol

> **Superseded (2026-12-06):** this draft v1.1 is retained unchanged as a historical record. The frozen protocol used for all protocol-v2 experiments is [`EXPERIMENTAL_PROTOCOL.md`](../EXPERIMENTAL_PROTOCOL.md) (v2.0) in the repository root.

**Status:** DRAFT v1.1 — not frozen; Multi-Krum parameter decision recorded 2026-12-05, while implementation and protocol gaps remain  
**Scope:** MNIST cross-silo simulation; no claim of universal Byzantine robustness.  
**Freeze rule:** Endpoint definitions, seed set, hypotheses, and margins must not change after confirmatory data are viewed.

The approved primary Multi-Krum parameter decision is documented in [`MULTI_KRUM_PARAMETER_DECISION.md`](../MULTI_KRUM_PARAMETER_DECISION.md). This decision resolves the primary `m` value for the revised pilot; it does not by itself freeze the full research protocol.

**Implementation audit note (2026-12-05):** The simulation accepts explicit C0-C3 run configurations, injects per-client training seeds, writes counterfactual diagnostics, and has synthetic integration coverage including a real local-training C1/C2 comparison. Runtime provenance records verified source-manifest, local dataset-artifact, and client-partition hashes. This code-level verification does not freeze this draft protocol or mean that MNIST C0-C3 experiments have been run. The proposed 55k/5k/10k split remains unimplemented; the loader still uses torchvision's standard train/test sets (no validation split).

## 1. Research question

How do FedAvg, FedProx, Krum, and Multi-Krum behave under clean and explicitly defined malicious-update conditions in a controlled MNIST federation, using matched partitions and attack realizations?

## Hypotheses

- **H1:** In the matched IID MNIST design, Multi-Krum will not demonstrate a statistically reliable general superiority over Krum across all attacks with the predeclared seed set.
- **H2:** Robust aggregators will reduce cumulative and conditional attack impact relative to FedAvg in the tested sign-flip, scaled sign-flip, label-flip, ALIE, and IPM conditions.
- **H3:** Malicious-client exclusion will vary by round and attack; no single exclusion result will be generalized beyond the tested configuration.
- **H0/confirmatory rule:** All claims of significance require the declared primary endpoint and correction family. Any result outside the frozen family is labeled exploratory.

## 2. Threat model

- Cross-silo synchronous simulation.
- At most two designated Byzantine or poisoned clients in a ten-client federation.
- Malicious-client identities are sampled reproducibly by seed.
- The server is honest and sees submitted model updates.
- Krum/Multi-Krum use an explicitly reported assumed Byzantine count.
- No cryptographic secure aggregation, formal privacy guarantee, or adaptive malicious server is included.
- `actual_malicious_count` is the number of designated malicious participants in a round.
- `f_assumed` is the server's configured Byzantine bound and may differ from the actual malicious count.
- Existing historical runs use the participating actual count for backward compatibility unless `f_assumed` is explicitly present in configuration.
- Revised runs must always record both fields and must not infer one from the other.

## 3. Data and partitions

Before confirmatory experiments:

1. Download MNIST through torchvision and verify raw file SHA-256 values.
2. Define a fixed 55,000/5,000/10,000 train/validation/test split.
3. Keep the test set untouched until all tuning is complete.
4. Use an IID baseline and a predeclared Dirichlet alpha as an exploratory non-IID condition.
5. Freeze partition seeds and malicious-client identities before result interpretation.

## 4. Primary outcomes

- Primary: test accuracy at the final communication round.
- Secondary: macro-F1, per-round convergence, attack-minus-clean paired difference, malicious-client selection fraction, and runtime.

A 1.0 percentage-point equivalence margin is proposed for TOST sensitivity analyses only after the protocol and primary endpoints are frozen. A 0.5 percentage-point margin is exploratory and must not be promoted to the primary margin after viewing results.

## 5. Counterfactual design

- A run opts in using top-level `counterfactual: {condition: C0|C1|C2|C3}`. The runner rejects incompatible attack, federation-size, participation, and Byzantine-bound settings rather than substituting a condition. Configurations without this field retain legacy simulation semantics and do not claim counterfactual evidence.
- C0: ten honest clients; requires `attack.type: none`, zero malicious fraction, and `f_assumed` omitted or zero.
- C1: all ten clients participate; two designated clients receive the configured attack. `f_assumed` must be explicit, even when it differs from the actual malicious count. For an identity-control run, use `attack.type: identity` and a positive malicious fraction; this remains a no-op update control rather than an honest C0 run.
- C2: same configured attack, seed, partition, client identities, participant schedule, explicit `f_assumed`, and per-client training streams as C1. The actual attacked updates are aggregated and applied to the C1 global state. For each participating designated malicious client, the corresponding honest local update is retrained from that same round-start C1 global state using the same client/round stream. These honest updates replace the attacked updates only in a separate shadow aggregate; the shadow result is never loaded into the actual model.
- C1-C2: conditional one-step influence of the malicious update at the current C1 global state.
- C1-C0: cumulative trajectory-level attack comparison.
- C3: with ten configured clients and exactly two designated identities, remove those two clients and run all eight remaining honest clients. Set `clients_per_round: 8`; attacks are not applied to the retained clients. For Krum/Multi-Krum, `f_assumed` must be omitted or zero. Client IDs are not renumbered.

All conditions are run separately; the runner does not execute a bundle of conditions implicitly. Results go to the requested new run directory, which must not already exist. `run_status.json` tracks running/completed/failed status. Counterfactual runs also write `counterfactual.jsonl` with condition, seed, round, client IDs, actual/designated malicious identities, aggregator assumptions, local/submitted update hashes, global-state hashes, random-stream provenance, and C2 shadow-replay hashes. A failure is written to the status and diagnostics and is re-raised to the caller. The runner refuses to overwrite an existing run directory.

The simulation checks within-run C2 non-mutation by hashing the actual global model immediately before and after the shadow calculation. Cross-run C1/C2 equality is a separate empirical check: under CPU deterministic execution and identical settings, tests compare round-end hashes from the actual local trainer. C2 is not a second actual trajectory; only the shadow aggregate represents the honest-replay counterfactual.

## 6. Aggregation settings

- FedAvg: sample-count weighted.
- FedProx: existing local proximal objective with frozen mu.
- Krum: actual feasibility condition and assumed Byzantine count checked before training.
- Krum score-neighbor count: each update is scored using its `n - f_assumed - 2` nearest other updates. This is not the Multi-Krum selection count.
- Multi-Krum primary: select `m = 6` updates when `n = 10` and `f_assumed = 2`, satisfying `1 <= m <= n - f_assumed - 2`. The parameter is explicit in the revised pilot configuration.
- Multi-Krum `m=8` is not supported for `n=10, f_assumed=2`; it violates the enforced bound. The two historical clean runs with `n=10, f_assumed=0, m=8` are a separately labeled exploratory setting under a different assumption and are not a direct comparison or guarantee for the primary `f_assumed=2` setting. The six historical attacked `m=8, f_assumed=2` attempts were rejected before training.
- Mismatches between actual malicious count and assumed Byzantine count must be reported explicitly.

## 7. Attack definitions

### Targeted label flipping

Malicious clients replace source-class labels with target-class labels before local training. Source and target IDs must be fixed in configuration and tested independently.

### Scaled sign-flip

Malicious clients reverse the update direction and scale it by an explicitly configured factor. This differs from historical sign-flip factor `-1` and fixed scale factor `10` implementations.

### Identity attack

An identity or no-op attack submits the benign local update. It is a control for metadata and execution bookkeeping, not a strong robustness attack.

### ALIE

Proposed implementation must derive client update statistics and perturb benign updates according to the published formula. The implementation and attacker knowledge must be reviewed by tests before experiment use.

### IPM

Proposed implementation must define whether the malicious update is constructed by negative inner-product manipulation against a known or estimated benign aggregate. The exact formula, knowledge assumption, and expected direction must be frozen in code and tests.

## 8. Randomness and determinism

For explicitly configured C0-C3 runs, each local-training stream derives its 64-bit seed from SHA-256 of `(run seed, "local_training", round index, client ID)`. A per-call DataLoader generator controls shuffle order. Python, NumPy legacy, and PyTorch CPU RNG states are temporarily seeded and restored; the selected CUDA RNG state is isolated when using CUDA. Stream identifiers and derived seeds are persisted with client records. Therefore iteration order over clients or an additional C2 replay does not consume another client's random stream.

Matched C0-C2 streams mean the same client/round has the same pseudorandom seed and DataLoader ordering, not that training inputs or trajectories are identical: label-flipped labels differ, and C1 global states diverge after attacked aggregation. C2's honest replay uses the same stream seed as that client's C1 training. C3 retains matching streams only for the eight retained client identities. Randomness from external libraries not routed through Python/NumPy/PyTorch, non-deterministic CUDA kernels, and future DataLoader worker processes are not certified by the current implementation.

Record and control:

- Python, NumPy, and torch seeds.
- Model initialization.
- DataLoader shuffling.
- Client partition sampling.
- Malicious-client sampling.
- Participant sampling.
- CUDNN behavior and device type.

The per-client stream scheme applies only when the explicit `counterfactual.condition` field is present. Configurations without it retain the legacy globally seeded execution path. CPU synthetic integration tests verify repeatability and C1/C2 trajectory equality; no full MNIST experiment, GPU determinism certification, or confirmatory run has been performed.

## Confirmatory seed set

The revised protocol reserves seeds `{43,44,45,46,47,48,49,50,51,52}` for independent confirmatory runs. Historical seed-42 runs and all earlier 4-seed reports remain explicitly historical/exploratory and are never relabeled as confirmatory.

For a fixed seed, use the same MNIST partition, malicious identities, and participant schedule across C0-C2. C3 uses the same seed stream but the deliberately reduced eight-client federation.

## 9. Statistical design

- Confirmatory target: at least 10 independent seeds unless resources explicitly prevent it.
- Four seeds remain exploratory unless a future protocol explicitly declares them sufficient.
- Paired differences within seed and matched partition.
- Report mean, sample standard deviation, median, IQR, confidence intervals, and effect sizes.
- Use exact permutation tests when feasible and paired bootstrap intervals for larger seed counts.
- Family-wise correction must cover the declared hypothesis family; do not add post hoc hypotheses and call them confirmatory.
- The trial protocol must freeze primary endpoints and hypotheses before looking at confirmatory results.

## 10. Result separation

Maintain separate result roots for:

- Historical outputs.
- Smoke tests.
- Exploratory analysis.
- Revised protocol outputs.
- Confirmatory outputs.

Never overwrite historical metrics or canonical outputs.

## 11. Required run metadata

Every run must record experiment ID, timestamp, source hash and verified source-manifest hashes, configuration hash, dataset-byte identity and per-artifact hashes, deterministic client-partition identity and generation inputs, the train/validation/test boundary, seed, aggregator, attack, actual malicious fraction, assumed Byzantine count, clients, participants, rounds, runtime, hardware, software versions, warnings, accuracy, and macro-F1.

The source/dataset/partition identity fields are provenance requirements, not a change to the scientific split definition. The 55k/5k/10k proposal remains unimplemented and must be specified and frozen before confirmatory runs.
