# SecureFLResearch — Experimental Protocol v2.0

**Status:** FROZEN on 2026-12-06, before any protocol-v2 run was executed.
**Supersedes:** `research/EXPERIMENTAL_PROTOCOL.md` (draft v1.1), which is kept unchanged as a historical record.
**Implementation:** `scripts/run_protocol_v2.py` (matrix, frozen parameters), `configs/protocol_v2/` (312 generated YAML files with SHA-256 manifest `configs/protocol_v2/manifest.json`).
**Change rule:** any change to a parameter, endpoint, seed set, hypothesis, or analysis family after results are viewed creates protocol v2.1 with a new output root; v2.0 results are never edited or relabeled.

## 1. Research question

In a controlled ten-client MNIST federation in which two clients are malicious, how do FedAvg, Krum and Multi-Krum compare in final test accuracy, macro-F1 and loss under a model-scaling attack, a sign-flipping attack and a targeted label-flipping attack, and what does each aggregator pay in the absence of attack?

## 2. Hypotheses (stated before data collection)

Each prediction is tested two-sided and reported whatever the outcome.

- **H1 (robustness to model-poisoning).** Under the scaling and sign-flip attacks, Krum and Multi-Krum reach higher final-round test accuracy than FedAvg.
- **H2 (cost without attack).** Without attack, Krum reaches lower final test accuracy than FedAvg, because it uses a single client's update per round. Multi-Krum's cost relative to FedAvg is smaller than Krum's.
- **H3 (targeted label flip).** With two of ten clients flipping class 1 to class 7, aggregator differences in overall accuracy are small. The targeted effect (the fraction of true-1 test images predicted as 7) is analysed descriptively.

## 3. Threat model

- Synchronous cross-silo simulation with an honest server that sees submitted model states.
- `n = 10` clients participate in every round (full participation).
- A malicious fraction of 0.2 means 2 clients. Their identities are `choose_malicious_clients(10, 0.2, seed)`, fixed for the whole run and identical across aggregators and attacks for the same seed.
- The attackers are non-adaptive and non-colluding beyond sharing the same attack rule. They do not observe the other clients' updates.
- The server's Byzantine bound is `f_assumed = 2` in **every** condition, including the clean runs. The server cannot know whether an attack is present, so the clean comparison uses the same Krum configuration. Historical runs instead inferred `f` from the true attacker count. That confound is removed here.

## 4. Data

| Item | Value |
|---|---|
| Dataset | MNIST via `torchvision.datasets.MNIST`. The 8 raw/gz artifacts are byte-verified against `data/mnist_dataset_identity.json` before each run. |
| Training pool | 55,000 images: the official 60,000 training images minus the validation hold-out |
| Validation | 5,000 images from the official training file. Chosen by `numpy.random.default_rng(0).permutation(60000)[:5000]`. The selection is the same for every run and does not depend on the run seed. |
| Test | The official 10,000-image test file. It is never partitioned or used for any decision. |
| Preprocessing | `ToTensor` + `Normalize(0.1307, 0.3081)`, materialized once in memory. The values are identical to per-item transformation. |
| IID partition | Seeded random permutation of the 55,000-image pool into 10 near-equal shards (`iid_partition`, seed = run seed) |
| Non-IID partition | Dirichlet label skew with α = 0.5 and at least 10 samples per client (`dirichlet_partition`, seed = run seed) |

Leakage controls: the validation and pool indices are disjoint by construction and the split is fingerprinted (`validation_indices_sha256`). The client partition is checked to cover the pool exactly once (`build_partition_identity`). The test set is a different file.

## 5. Model and local training

| Item | Value |
|---|---|
| Model | `MNISTCNN`: conv(1→32,3×3) → ReLU → maxpool → conv(32→64,3×3) → ReLU → maxpool → FC(3136→128) → ReLU → FC(128→10) |
| Optimizer | SGD, learning rate 0.01, momentum 0 |
| Batch size | 64 |
| Local epochs | 1 |
| Global rounds | 10 |
| Loss | Cross-entropy |
| Device | CUDA (one NVIDIA RTX 5050 Laptop GPU), with `cudnn.deterministic=True`, `use_deterministic_algorithms(True, warn_only=True)` and `CUBLAS_WORKSPACE_CONFIG=:4096:8` |
| Randomness | Run seed → model initialization, partition and attacker identities. Each client and round gets its own stream: `sha256(seed:"local_training":round:client)` gives a 64-bit seed for DataLoader order and the Python/NumPy/Torch state, isolated from the global RNG (`run.rng_scheme: per_client_stream`). |

The historical 3-round setting was too short to reach convergence. The 10-round budget was fixed before any v2 run, from the compute available. The historical runs used the same local settings: 1 epoch, batch 64, learning rate 0.01.

## 6. Aggregators

| Aggregator | Definition | Parameters |
|---|---|---|
| FedAvg | Sample-count-weighted mean of submitted client states | weights = local sample counts. `f_assumed` is recorded but unused. |
| Krum | Selects the single submitted update with the lowest score. A score is the sum of squared L2 distances from that update to its `n − f − 2 = 6` nearest other updates. | `f_assumed = 2`. Feasibility requires `n > 2f + 2`, i.e. `10 > 6`. |
| Multi-Krum | Uniform mean of the `m` lowest-scoring updates | `f_assumed = 2`, `m = 6`. This is the largest value allowed by `1 ≤ m ≤ n − f − 2` (see `MULTI_KRUM_PARAMETER_DECISION.md`). |

Krum scores and selections are recorded for every round in `round_diagnostics.jsonl`.

## 7. Attacks

`w_t` is the round-start global state and `Δ_i = w_i − w_t` is client i's honest local update.

| Condition | Malicious clients | Submitted by a malicious client |
|---|---|---|
| `clean` (attack `none`) | 0 | not applicable |
| `scale` | 2 | `w_t + 10·Δ_i` (model replacement / boosting) |
| `signflip` | 2 | `w_t − Δ_i` |
| `labelflip` | 2 | `w_i` trained on local data whose class 1 labels are replaced by 7 |

## 8. Experiment matrix

| ID | Group (`run_protocol_v2.py`) | Design | Seeds | Runs |
|---|---|---|---|---:|
| E1–E4 | `main_iid` + `main_iid_ext` | IID: 3 aggregators × {clean, scale, signflip, labelflip} | 43–52 (10) | 120 |
| E5 | `noniid` | Dirichlet α = 0.5: 3 aggregators × 4 conditions | 43–47 (5) | 60 |
| E6 | `pairs` | C1/C2 matched pairs, IID: 3 aggregators × 3 attacks | 43–45 (3) | 27 pairs (54 runs) |
| E7a | `sens_fraction` | Malicious fraction 0.1 (`f=1`, `m=7`) and 0.3 (`f=3`, `m=5`): 3 aggregators × 3 attacks | 43–45 | 54 |
| E7b | `sens_m` | Multi-Krum `m ∈ {2, 4}`, `f = 2`: 4 conditions | 43–45 | 24 |

A malicious fraction of 0.4 is excluded because Krum is infeasible for `f = 4` and `n = 10` (`10 > 10` is false). This is recorded rather than run.

Execution order is by priority: `main_iid` (seeds 43–47), then pairs, non-IID, `main_iid_ext` (seeds 48–52), E7a and E7b. If compute runs out, the completed subset is reported as such and the rest is listed as pending. No analysis is changed to accommodate missing runs.

### C1/C2 (E6)

C1 is the attacked run. C2 has the same configuration, seed, partition, attacker identities, schedule and per-client RNG streams. In each round of C2, every malicious client's honest update is retrained from the same round-start state with the same stream, and a **shadow** aggregate is formed with the honest updates substituted. The shadow aggregate is never applied. The C1 and C2 trajectories must therefore be bitwise identical. A pair is accepted only if `run_validated_pair` reports `completed`, which requires:

- matched configuration hashes apart from the documented `condition`, `name` and `output_dir`;
- the same dataset byte identity, split hash, source manifest, round-by-round global-state hashes and client-update hashes;
- an unbroken within-run state chain;
- shadow hashes that join;
- artifacts bound to the pair's `execution_id`.

## 9. Endpoints

- **Primary:** test accuracy after round 10.
- **Secondary:**
  - test macro-F1, test loss and validation accuracy, F1 and loss after round 10;
  - mean client training loss per round;
  - attack impact = clean accuracy − attacked accuracy (same aggregator and seed);
  - for Krum and Multi-Krum, the fraction of selections that were malicious and the per-round Krum scores;
  - for label flip, the targeted flip rate and class-1 recall on the test set;
  - wall-clock runtime.
- The validation set is reported for monitoring only. No early stopping, model selection or tuning uses validation or test data. All hyperparameters are fixed above.

## 10. Statistical analysis plan

- **Unit of analysis:** the seed. Comparisons are paired within seed, because the same seed fixes the partition, initialization and attacker identities.
- **Confirmatory family:** E1–E4, IID, seeds 43–52. It has 12 paired comparisons of final test accuracy:
  - Krum − FedAvg, Multi-Krum − FedAvg and Multi-Krum − Krum under each of scale, signflip and labelflip (9);
  - the same three contrasts in the clean condition (3).
- **Test:** exact two-sided paired sign-flip permutation test of the mean difference (all 2^n sign assignments; n = 10 gives 1,024). It makes no normality assumption, handles zero and tied differences, and needs only exchangeability of the paired difference sign under H0.
- **Multiplicity:** Holm–Bonferroni at familywise α = 0.05 across the 12 comparisons.
- **Effect sizes:** mean paired difference in percentage points with a 95% percentile bootstrap CI (10,000 resamples of seeds, generator seed 0) and a 95% paired-t CI, plus Cohen's d_z (mean difference / SD of differences). d_z is undefined when the SD is 0, and that case is reported.
- **Descriptive statistics:** for every cell, the mean, sample SD, median and min–max over seeds, and the 95% t-interval of the mean.
- **Exploratory analyses (E5–E7, secondary endpoints):** the same estimators without multiplicity correction, labelled exploratory. With 3–5 seeds, intervals are wide and no confirmatory claim is made.
- **Equivalence testing:** not performed. No margin was pre-specified for v2.

## 11. Failure handling and data integrity

- **Gates:** a run refuses to start if the source manifest does not verify the code, if the dataset bytes do not match the identity file, or if Krum/Multi-Krum is infeasible.
- **Interrupted runs:** a run killed by power loss or interruption is never deleted. It is moved to `results_v2_incomplete/` and re-executed from scratch into a new directory. Every attempt is logged in `reports/protocol_v2/run_log.csv`.
- **Deterministic code failures:** these stop the affected group. They are documented, not silently patched. A fix creates protocol v2.1.
- **Exclusions:** no run is excluded after inspection of its results.
- **Output roots:** `results_v2/` (E1–E5), `results_v2_pairs/` (E6, manifests under `manifests/`), `results_v2_sensitivity/` (E7), `results_v2_repro/` (repeat runs for the determinism check). Historical roots (`results/`, `results_pilot/`, `results_smoke/`, `results_diagnostic_*`) are kept unchanged and are never pooled with v2.

## 12. Reproducibility check

Two primary configurations are re-executed into `results_v2_repro/`: `v2_iid_multi_krum_scale_s43` and `v2_iid_fedavg_labelflip_s44`. Per-round global-state hashes and metrics must match exactly on the same hardware and software. The tolerance is zero, because the GPU kernels are deterministic. Cross-hardware bitwise identity is not claimed.

## 13. Recorded per run

Each run directory contains `config.json`, `run_status.json`, `summary.json`, `metrics.csv` (one row per round) and `round_diagnostics.jsonl`. C1/C2 runs also contain `counterfactual.jsonl`. Together they record:

- **Identity and provenance:** experiment ID, seed, config SHA-256, source code SHA-256, source manifest and revision SHA-256, dataset byte identity, split and partition SHA-256, and execution ID.
- **Per-round outcomes:** train, validation and test loss, test and validation accuracy and macro-F1, and the test confusion matrix.
- **Per-round aggregation:** selections, Krum scores, malicious participation and selection, client update norms, and global-state hashes before and after aggregation.
- **Run metadata:** runtime, device, software versions and execution status.

---

## Erratum (2026-12-06)

§ header, "Implementation": the inventory says **312** generated YAML files. `configs/protocol_v2/` holds **314**, and `configs/protocol_v2/manifest.json` lists all 314:

| Group | Files |
|---|---|
| main_iid | 60 |
| main_iid_ext | 60 |
| noniid | 60 |
| pairs | 54 |
| sens_fraction | 54 |
| sens_m | 24 |
| repro | 2 |

The two `repro` configs re-run two main-IID cells to check bitwise reproducibility. They were added before any v2 run started; the count in the header was not updated. No research parameter changed. The original sentence is left as written.
