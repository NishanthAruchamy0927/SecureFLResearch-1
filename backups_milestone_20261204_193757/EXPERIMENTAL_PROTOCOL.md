# Revised Experimental Protocol

**Status:** Proposed frozen protocol for confirmatory implementation and reruns; do not alter historical outputs.  
**Scope:** MNIST cross-silo simulation; no claim of universal Byzantine robustness.

## 1. Research question

How do FedAvg, FedProx, Krum, and Multi-Krum behave under clean and explicitly defined malicious-update conditions in a controlled MNIST federation, using matched partitions and attack realizations?

## 2. Threat model

- Cross-silo synchronous simulation.
- At most two designated Byzantine or poisoned clients in a ten-client federation.
- Malicious-client identities are sampled reproducibly by seed.
- The server is honest and sees submitted model updates.
- Krum/Multi-Krum use an explicitly reported assumed Byzantine count.
- No cryptographic secure aggregation, formal privacy guarantee, or adaptive malicious server is included.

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

- C0: ten honest clients.
- C1: same ten clients with two designated malicious clients.
- C2: for designated malicious clients, replay the corresponding honest local update on the C1 global state and compute a shadow aggregate without changing the actual C1 trajectory.
- C1-C2: conditional one-step influence of the malicious update at the current C1 global state.
- C1-C0: cumulative trajectory-level attack comparison.
- C3: eight honest clients after removing the two malicious clients, treated as a separate federation-size sensitivity experiment.

All counterfactual replay results must be labeled as separate from observed C1 trajectories.

## 6. Aggregation settings

- FedAvg: sample-count weighted.
- FedProx: existing local proximal objective with frozen mu.
- Krum: actual feasibility condition and assumed Byzantine count checked before training.
- Multi-Krum primary: `m = n - f_assumed`.
- Multi-Krum sensitivity: `m = n - f_assumed - 2`.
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

Record and control:

- Python, NumPy, and torch seeds.
- Model initialization.
- DataLoader shuffling.
- Client partition sampling.
- Malicious-client sampling.
- Participant sampling.
- CUDNN behavior and device type.

Determinism is not guaranteed for all GPU operations; any nondeterminism must be reported rather than hidden.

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

Every run must record experiment ID, timestamp, source hash, configuration hash, dataset identity and hashes, seed, aggregator, attack, actual malicious fraction, assumed Byzantine count, clients, participants, rounds, runtime, hardware, software versions, warnings, accuracy, and macro-F1.
