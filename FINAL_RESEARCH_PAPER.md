---
title: "Distance-Based Byzantine-Robust Aggregation Under Non-Adaptive Attacks: A Pre-Registered, Provenance-Verified Comparison of FedAvg, Krum and Multi-Krum on MNIST"
subtitle: "SecureFLResearch — research paper, release 1.0"
date: "December 2026"
---

# Distance-Based Byzantine-Robust Aggregation Under Non-Adaptive Attacks: A Pre-Registered, Provenance-Verified Comparison of FedAvg, Krum and Multi-Krum on MNIST

**Project:** SecureFLResearch · **Protocol:** v2.0 (frozen 2026-12-06) · **Release:** 1.0 (December 2026)

## Abstract

Federated averaging (FedAvg) trusts every client, so a small number of malicious participants can corrupt the global model. Krum and Multi-Krum replace the average with a distance-based selection that is meant to tolerate up to *f* Byzantine clients. We compare the three aggregators in a ten-client MNIST federation with two malicious clients, under a model-scaling attack (×10), a sign-flipping attack and a targeted label-flipping attack (1→7), and without attack. The study was pre-registered: hypotheses, endpoints, seeds and the statistical family were frozen before any run. All 287 work items (314 run directories) completed, and an independent script re-derived every headline number from the raw run records.

Under independent and identically distributed (IID) data with ten seeds, scaling reduced FedAvg's final test accuracy from 94.58% to 29.91% (impact 64.7 percentage points, pp), whereas Krum (93.82%) and Multi-Krum with *m* = 6 (94.51%) were unaffected. Sign flipping cost FedAvg 1.7 pp, and label flipping cost it 0.12 pp overall but raised its 1→7 confusion about sevenfold. Eleven of twelve Holm-corrected paired contrasts were significant. Without attack, Krum cost 0.90 pp relative to FedAvg and Multi-Krum 0.105 pp. Across 2,100 IID selections the robust rules never selected a malicious update, and because honest clients used matched random streams, every attacked Krum run produced a bit-identical model whatever the attack. Under Dirichlet (α = 0.5) label skew (exploratory, five seeds) Krum's clean-data cost rose to 17.3 pp and Multi-Krum selected label-flipped updates in 15.7% of slots. The results confirm the textbook behaviour of distance-based aggregation against non-adaptive attacks and quantify its price, but they do not test adaptive attacks designed against Krum.

**Keywords:** federated learning; Byzantine robustness; Krum; Multi-Krum; model poisoning; label flipping; reproducibility; pre-registration

## 1. Introduction

Federated learning trains a shared model on data that stays with its owners. In each round the server sends the current global model to the clients, each client trains locally, and the server combines the returned models [mcmahan2017; kairouz2021]. The standard combiner, federated averaging (FedAvg), takes a sample-weighted mean. A mean has no breakdown point: a single client that returns an arbitrarily large update can move the average arbitrarily far. Model-poisoning and backdoor attacks exploit exactly this [bhagoji2019; bagdasaryan2020], and data-poisoning attacks such as label flipping reach the same goal through the client's training data [tolpegin2020].

Byzantine-robust aggregation rules replace the mean with a statistic that tolerates a bounded number of arbitrary inputs. Krum [blanchard2017] selects the single update closest to its neighbours; Multi-Krum averages the *m* best-scored updates; coordinate-wise median and trimmed mean [yin2018] and Bulyan [elmhamdi2018] are further alternatives. These rules are widely used as baselines, but published comparisons often differ in the number of rounds, in how the Byzantine bound *f* is set, and in whether the defence is told the true number of attackers.

This project began as an exploratory three-round comparison. An audit of that baseline (Section 3.6) found three confounds: three rounds were too few to reach a stable regime, *f* was set from the true attacker count (oracle knowledge), and no validation split existed. We therefore froze a new protocol (v2.0) before collecting data and executed it in full. This paper reports that study.

## 2. Research motivation and problem statement

The question is practical. An operator who deploys Krum or Multi-Krum pays a cost on every round, attack or no attack, because the rule discards honest information. Whether that cost is worth paying depends on how much the rule protects against plausible attacks and how much accuracy it gives up when there is no attack, and on how both quantities change with data heterogeneity.

**Problem statement.** In a controlled ten-client MNIST federation with two malicious clients, how do FedAvg, Krum and Multi-Krum compare in final test accuracy, macro-F1 and loss under model scaling, sign flipping and targeted label flipping, and what does each aggregator cost in the absence of attack?

## 3. Related work and research gap

### 3.1 Federated averaging

McMahan et al. [mcmahan2017] introduced FedAvg and showed that several local epochs between communication rounds reduce communication substantially on non-IID data. FedProx [li2020] adds a proximal term to stabilise local training under heterogeneity. Kairouz et al. [kairouz2021] survey open problems, including robustness to malicious clients. Hsu et al. [hsu2019] introduced the Dirichlet label-skew partition that we use for the non-IID experiment.

### 3.2 Byzantine-robust aggregation

Blanchard et al. [blanchard2017] proved that no linear combination of updates tolerates a single Byzantine worker and proposed Krum, which requires *n* > 2*f* + 2. Yin et al. [yin2018] analysed coordinate-wise median and trimmed mean and gave order-optimal statistical rates. El Mhamdi et al. [elmhamdi2018] showed that rules such as Krum can be steered within the region they consider honest when updates are high-dimensional, and proposed Bulyan. FLTrust [cao2021] instead bootstraps trust from a small server-side dataset.

### 3.3 Attacks

Model replacement by scaling an update is the core of the backdoor attack of Bagdasaryan et al. [bagdasaryan2020]; Bhagoji et al. [bhagoji2019] studied boosted, stealthy model poisoning. Tolpegin et al. [tolpegin2020] analysed label-flipping data poisoning in federated learning. Adaptive attacks target the robust rules directly: "A Little Is Enough" [baruch2019] perturbs updates within the per-coordinate spread of honest updates, inner-product manipulation [xie2020] reverses the aggregate's direction while staying close to the honest mean, and Fang et al. [fang2020] solve an optimisation problem against a known aggregator, defeating Krum and trimmed mean.

### 3.4 Research gap

The attacks we evaluate are textbook, non-adaptive attacks, and Krum's behaviour against them is well established in principle. The gap we address is methodological rather than algorithmic: comparisons in which (i) the defence's *f* is fixed independently of the true attacker count, including in clean runs; (ii) every arm shares seeds, partitions, attacker identities and per-client random streams, so that differences are paired; (iii) hypotheses and the statistical family are frozen before data collection; and (iv) every run is bound to verified source, configuration and dataset hashes. We also examine *why* the robust rules behave as they do, through per-round selection records and matched counterfactual (C1/C2) runs. We do not propose a new defence; see `research/NOVELTY_ASSESSMENT.md`.

## 4. Objectives and contributions

**Objectives.** (O1) Measure the protection Krum and Multi-Krum give against scaling, sign-flip and label-flip attacks relative to FedAvg. (O2) Measure what each robust rule costs without attack. (O3) Explain the observed behaviour from selection records. (O4) Make every number reproducible and traceable to source, configuration and data.

**Contributions.**

1. A pre-registered, fully executed comparison (287 work items, 0 failures) with paired seeds and a Holm-corrected confirmatory family of 12 contrasts.
2. A selection-level account of the results: under IID data the robust rules excluded every malicious update in 2,100 selections; we show this explains why all attacked Krum runs, and all attacked Multi-Krum runs, are bit-identical across attack types.
3. Counterfactual C1/C2 pairs showing that, under these attacks, Krum and Multi-Krum pay for robustness by losing honest contributors rather than by accepting poisoned ones.
4. A provenance-verified, open implementation: source manifests, dataset byte identity, configuration hashes, per-round global-state hash chains, bitwise re-execution checks and an independent verification script.

## 5. Background and mathematical foundations

Let *w*~t~ be the global model at the start of round *t*, and let client *k* ∈ {1, …, *n*} hold *n*~k~ training samples. Client *k* trains locally from *w*~t~ and returns a model *w*~k~; its update is Δ~k~ = *w*~k~ − *w*~t~.

**FedAvg.** The server forms

$$w_{t+1} = \sum_{k=1}^{n} \frac{n_k}{N}\, w_k, \qquad N = \sum_{k=1}^{n} n_k$$

**Krum.** With Byzantine bound *f*, each update receives the score

$$s(k) = \sum_{j \in \mathcal{N}_k} \Vert \Delta_k - \Delta_j \Vert_2^2$$

where 𝒩~k~ holds the *n* − *f* − 2 updates nearest to Δ~k~ (excluding Δ~k~ itself). Krum returns the update with the lowest score: *w*~t+1~ = *w*~k\*~, *k*\* = arg min~k~ *s*(*k*). It requires *n* > 2*f* + 2 [blanchard2017].

**Multi-Krum.** The server selects the *m* updates with the lowest scores, 𝒮, with 1 ≤ *m* ≤ *n* − *f* − 2, and averages them uniformly: *w*~t+1~ = (1/*m*) Σ~k∈𝒮~ *w*~k~.

**Attacks.** For a malicious client *i* with honest update Δ~i~:

| Attack | Submitted model |
|---|---|
| Scaling (λ = 10) | *w*~t~ + λΔ~i~ |
| Sign flip | *w*~t~ − Δ~i~ |
| Label flip (1→7) | the model trained on local data in which every label 1 is replaced by 7 |

Scaling multiplies the update norm by λ. Sign flipping preserves the norm and reverses the direction, so a norm filter cannot detect it. Label flipping changes the data, not the update rule.

## 6. System architecture

SecureFLResearch is a single Python package (`src/securefl`) with a FastAPI service and a React dashboard (Figure A1 in `SYSTEM_ARCHITECTURE.md`).

- **Data layer** (`data/`): byte-verified MNIST loading, a fixed 55,000/5,000 train/validation hold-out, IID and Dirichlet partitions, each fingerprinted by SHA-256.
- **Clients** (`clients/`): the CNN and local SGD with an isolated random stream per client and round.
- **Attacks** (`attacks/`): the transformations of Section 5, applied only to designated clients.
- **Aggregators** (`aggregators/`): FedAvg, Krum and Multi-Krum with explicit feasibility checks; infeasible parameters raise an error and are never silently clamped.
- **Simulation server** (`server/simulation.py`): the round loop, evaluation and per-round diagnostics (selections, Krum scores, update norms, global-state hashes).
- **Counterfactual pairs** (`counterfactual*.py`): C1/C2 execution and validation.
- **Provenance** (`provenance.py`): a source manifest that a run must verify before it starts.
- **Analysis** (`scripts/analyze_protocol_v2.py`) and **independent verification** (`scripts/verify_final_results.py`).
- **API and dashboard** (`api.py`, `frontend/`): read-only views of the saved runs, plus a launcher for new interactive runs that are labelled separately from protocol evidence.

## 7. Methodology

### 7.1 Threat model

A synchronous cross-silo simulation with an honest server. All *n* = 10 clients participate in every round. Two clients (malicious fraction 0.2) are malicious; their identities are drawn from the run seed and are the same across aggregators and attacks for a given seed. Attackers are non-adaptive: they apply a fixed rule and do not observe other clients' updates. The server's Byzantine bound is *f* = 2 in **every** condition, including clean runs, because a real server cannot know whether an attack is present.

### 7.2 Data

MNIST [lecun1998]. The eight raw and compressed files are verified against recorded SHA-256 values before each run. A fixed set of 5,000 images from the official training file (chosen by `numpy.random.default_rng(0)`, independent of the run seed) forms the validation set; the remaining 55,000 form the training pool. The official 10,000-image test file is never partitioned and is used for no decision. The IID partition gives each client 5,500 images. The non-IID partition draws per-client label proportions from a Dirichlet distribution with α = 0.5 [hsu2019], with at least 10 samples per client. Inputs are normalised with mean 0.1307 and standard deviation 0.3081.

### 7.3 Model and training

A convolutional network: conv(1→32, 3×3) → ReLU → max-pool → conv(32→64, 3×3) → ReLU → max-pool → FC(3136→128) → ReLU → FC(128→10), with cross-entropy loss. Local training uses SGD with learning rate 0.01, no momentum, batch size 64 and one local epoch; there are 10 global rounds. All hyperparameters were fixed in advance; no early stopping, tuning or model selection used validation or test data.

### 7.4 Randomness and pairing

The run seed fixes the model initialisation, the partition and the attacker identities. Each client and round receives its own random stream, derived as SHA-256(seed : "local_training" : round : client), which controls data order and local randomness and is isolated from the global generator. Consequently an honest client's update in a given round depends only on the round-start model, its data and its stream, not on what other clients do. This makes every comparison within a seed a paired comparison.

### 7.5 Experiment matrix

| ID | Design | Seeds | Runs |
|---|---|---|---:|
| E1–E4 | IID; 3 aggregators × {clean, scale, sign flip, label flip} | 43–52 (10) | 120 |
| E5 | Dirichlet α = 0.5; same 12 cells | 43–47 (5) | 60 |
| E6 | C1/C2 counterfactual pairs, IID; 3 aggregators × 3 attacks | 43–45 | 27 pairs |
| E7a | Malicious fraction 0.1 (*f* = 1, *m* = 7) and 0.3 (*f* = 3, *m* = 5) | 43–45 | 54 |
| E7b | Multi-Krum *m* ∈ {2, 4}, *f* = 2 | 43–45 | 24 |
| Repro | Two E1–E4 runs re-executed | — | 2 |

Multi-Krum uses *m* = 6 in E1–E6, the largest value permitted by 1 ≤ *m* ≤ *n* − *f* − 2 for *n* = 10, *f* = 2. A malicious fraction of 0.4 was excluded in advance because Krum is infeasible for *f* = 4 and *n* = 10.

**C1/C2 pairs (E6).** C1 is an attacked run. C2 repeats it exactly and, in every round, additionally retrains each malicious client's *honest* update from the same state and stream and forms a "shadow" aggregate with those honest updates substituted. The shadow is hashed but never applied, so C1 and C2 must have bitwise identical trajectories. Comparing the applied aggregate with the shadow shows in which rounds the attack changed the aggregate.

### 7.6 Endpoints and statistical analysis

The primary endpoint is test accuracy after round 10. Secondary endpoints are macro-F1, test loss, validation metrics, attack impact (clean minus attacked accuracy, same aggregator and seed), the share of Krum/Multi-Krum selections that were malicious, and, for label flipping, the targeted flip rate (share of true-1 test images predicted as 7) and class-1 recall.

The unit of analysis is the seed. The confirmatory family consists of 12 paired contrasts on E1–E4 (Krum − FedAvg, Multi-Krum − FedAvg and Multi-Krum − Krum, under each of the four conditions). Each is tested with the exact two-sided paired sign-flip permutation test of the mean difference: for differences *d*~1~, …, *d*~n~,

$$p = \frac{1}{2^n}\, \left|\left\{ \varepsilon \in \{\pm 1\}^n : \left| \sum_i \varepsilon_i d_i \right| \geq \left| \sum_i d_i \right| \right\}\right|$$

With *n* = 10 the smallest attainable *p* is 2/1024 = 0.00195. Multiplicity is controlled by the Holm–Bonferroni procedure at familywise α = 0.05 [holm1979]. Effect sizes are the mean paired difference in percentage points with a 95% percentile bootstrap interval (10,000 resamples) and a paired-*t* interval, and Cohen's *d*~z~ = mean(*d*)/SD(*d*). E5–E7 use the same estimators without correction and are labelled exploratory; with five seeds the smallest attainable *p* is 0.0625, so E5 cannot reach conventional significance whatever the effect size.

### 7.7 Integrity controls

A run refuses to start if the source manifest does not verify the code, if the dataset bytes do not match, or if Krum/Multi-Krum is infeasible. No run was excluded after inspection. Every run records its configuration hash, source hash, source-revision hash, dataset-manifest hash, split hash and a per-round chain of global-state hashes.

## 8. Experimental setup

The campaign ran on 2026-12-06 from 14:46 to 16:58 UTC on one NVIDIA GeForce RTX 5050 Laptop GPU (three runs concurrently) under Windows 11, Python 3.12.13 and PyTorch 2.11.0 (CUDA 12.8), with deterministic cuDNN/cuBLAS settings. Summed run time was 17,882 s for single runs and 4,557 s for pairs. The exact environment is pinned in `requirements.lock.protocol_v2.txt`. All 314 runs share one source-revision hash (`6b0ab0da…6d9eba`), one dataset identity (`57f2b051…829fc`) and one validation split.

## 9. Results

All values come from `reports/protocol_v2/` and were re-derived from the raw run records by `scripts/verify_final_results.py` (15 of 15 checks passed; Section 9.6). Accuracy is in percent; differences are in percentage points (pp).

### 9.1 Final accuracy and macro-F1 (E1–E4, IID, n = 10)

**Table 1.** Final test accuracy and macro-F1, mean ± SD over 10 seeds.

| Aggregator | Clean | Scaling ×10 | Sign flip | Label flip 1→7 |
|---|---|---|---|---|
| FedAvg — accuracy | 94.58 ± 0.26 | **29.91 ± 11.47** | 92.89 ± 0.34 | 94.46 ± 0.32 |
| Krum — accuracy | 93.68 ± 0.51 | 93.82 ± 0.37 | 93.82 ± 0.37 | 93.82 ± 0.37 |
| Multi-Krum (*m* = 6) — accuracy | 94.48 ± 0.28 | 94.51 ± 0.29 | 94.51 ± 0.29 | 94.51 ± 0.29 |
| FedAvg — macro-F1 | 94.53 ± 0.26 | **22.57 ± 10.45** | 92.81 ± 0.34 | 94.42 ± 0.32 |
| Krum — macro-F1 | 93.61 ± 0.54 | 93.75 ± 0.39 | 93.75 ± 0.39 | 93.75 ± 0.39 |
| Multi-Krum — macro-F1 | 94.42 ± 0.28 | 94.45 ± 0.29 | 94.45 ± 0.29 | 94.45 ± 0.29 |

FedAvg under scaling ranged from 15.88% to 46.99% across seeds. The identical Krum and Multi-Krum entries across attacks are real and are explained in Section 9.4.

![Figure 1. Final test accuracy after 10 rounds by aggregator and condition (IID, 10 seeds; bars are means, whiskers 95% t-intervals, dots individual seeds).](reports/figures/protocol_v2/fig1_accuracy.png)

![Figure 2. Final test macro-F1 by aggregator and condition.](reports/figures/protocol_v2/fig2_macro_f1.png)

### 9.2 Confirmatory paired contrasts

**Table 2.** Confirmatory family (12 contrasts, exact sign-flip test, Holm-corrected).

| Condition | Contrast | Mean Δ (pp) | 95% bootstrap CI | *d*~z~ | Seeds > 0 | Holm *p* |
|---|---|---|---|---|---|---|
| Scaling | Krum − FedAvg | +63.90 | [57.06, 70.39] | 5.61 | 10/10 | 0.023 |
| Scaling | Multi-Krum − FedAvg | +64.59 | [57.73, 71.18] | 5.63 | 10/10 | 0.023 |
| Scaling | Multi-Krum − Krum | +0.69 | [0.46, 0.95] | 1.65 | 10/10 | 0.023 |
| Sign flip | Krum − FedAvg | +0.92 | [0.65, 1.16] | 2.13 | 9/10 | 0.023 |
| Sign flip | Multi-Krum − FedAvg | +1.62 | [1.50, 1.73] | 8.13 | 10/10 | 0.023 |
| Sign flip | Multi-Krum − Krum | +0.69 | [0.46, 0.95] | 1.65 | 10/10 | 0.023 |
| Label flip | Krum − FedAvg | −0.64 | [−0.93, −0.39] | −1.40 | 0/10 | 0.023 |
| Label flip | Multi-Krum − FedAvg | +0.05 | [−0.03, 0.13] | 0.37 | 7/10 | 0.270 (n.s.) |
| Label flip | Multi-Krum − Krum | +0.69 | [0.46, 0.95] | 1.65 | 10/10 | 0.023 |
| Clean | Krum − FedAvg | −0.90 | [−1.18, −0.67] | −2.07 | 0/10 | 0.023 |
| Clean | Multi-Krum − FedAvg | −0.105 | [−0.165, −0.044] | −1.00 | 2/10 | 0.035 |
| Clean | Multi-Krum − Krum | +0.80 | [0.57, 1.05] | 1.93 | 10/10 | 0.023 |

Eleven of the 12 contrasts are significant. Most Holm *p*-values sit at the floor of the exact test (12 × 2/1024 = 0.0234): they say that all seeds agreed in sign, not how large the effect is. Magnitude is carried by the mean differences, intervals and *d*~z~.

**Hypotheses.** *H1* (robust rules beat FedAvg under scaling and sign flip) is supported: the gain is about 64 pp under scaling and 0.9–1.6 pp under sign flip. *H2* (Krum costs accuracy without attack; Multi-Krum costs less) is supported: 0.90 pp versus 0.105 pp. *H3* (small aggregator differences in overall accuracy under label flip) is supported: all three differences are below 1 pp.

### 9.3 Attack impact and the targeted effect of label flipping

**Table 3.** Attack impact = clean − attacked accuracy (pp), paired by seed, mean [95% *t*-CI].

| Aggregator | Scaling | Sign flip | Label flip |
|---|---|---|---|
| FedAvg | 64.67 [56.41, 72.92] | 1.69 [1.56, 1.81] | 0.12 [0.06, 0.18] |
| Krum | −0.14 [−0.34, 0.06] | −0.14 (identical) | −0.14 (identical) |
| Multi-Krum | −0.03 [−0.10, 0.04] | −0.03 (identical) | −0.03 (identical) |

FedAvg lost accuracy under all three attacks (exact *p* = 0.0020 each). The overall cost of label flipping to FedAvg is small, but the targeted effect is visible: the share of true-1 test images classified as 7 rose from 0.08% to 0.57% and class-1 recall fell from 98.25% to 96.20%. Krum (0.07%) and Multi-Krum (0.09%) showed no change.

![Figure 3. Attack impact (clean − attacked accuracy) per aggregator.](reports/figures/protocol_v2/fig4_attack_impact.png)

![Figure 4. Test accuracy per round, mean over seeds, one panel per condition.](reports/figures/protocol_v2/fig6_accuracy_curves.png)

Under scaling, FedAvg does not recover within 10 rounds. All other IID arms are still improving slowly at round 10, so the results describe a fixed 10-round budget, not convergence.

### 9.4 Mechanism: client selection

Under IID data, Krum and Multi-Krum selected **no** malicious update in any round, seed or attack: 0 of 2,100 selections in E1–E4 (300 Krum and 1,800 Multi-Krum slots), and none in E7a or E7b. Mean update norms explain part of this. A scaled update had norm 3.33 against 0.33 for honest updates. A sign-flipped update had the same norm as an honest one (0.333 vs 0.331), yet was still excluded, because Krum scores distances to other updates and a reversed update lies far from all of them. A label-flipped update was moderately larger (0.466).

![Figure 5. Share of Krum (left) and Multi-Krum (right) selections that came from malicious clients, per round, IID E1–E4: 0 of 100 and 0 of 600 under every attack; the dashed line marks the 20% malicious share of clients.](reports/figures/protocol_v2/fig7_client_selection.png)

![Figure 6. Left: targeted effect of label flipping — share of true-1 test images predicted as 7 (bars are means, points are seeds). Right: each attacker's best Krum score divided by the median honest score, per round (log scale; S scaling, F sign flip, L label flip). Every ratio exceeds 1, so no attacker ever had the lowest score.](reports/figures/protocol_v2/fig8_malicious_influence.png)

**Why the attacked columns are identical.** For every seed, the scaling, sign-flip and label-flip runs of Krum selected the same clients in every round and ended with a bit-identical final model (30 of 30 attacked-versus-attacked comparisons); the same holds for Multi-Krum (30 of 30). Because attackers are never selected and honest clients use matched random streams, every attacked run aggregates exactly the same honest updates, so the attack type cannot matter. Clean runs differ, because the two would-be attackers then submit honest updates that can be selected: clean and attacked Krum runs coincided in only 3 of 30 comparisons (all seed 51), and Multi-Krum never did. This also explains why the Multi-Krum − Krum contrast is +0.69 pp under every attack, and why Krum's attack impact is slightly negative (−0.14 pp, not significant): under attack it chooses among eight honest updates, whereas clean runs include two additional honest clients. An earlier, unexplained observation in the historical baseline ("Krum chooses the same clients under every attack") is therefore expected behaviour, not an analysis artefact.

### 9.5 Counterfactual pairs (E6)

All 27 pairs validated: C1 and C2 trajectories were bitwise identical and both runs were bound to the same execution ID. For FedAvg, the attack changed the aggregate in 10 of 10 rounds in every pair. For Krum it changed it in 3, 3 and 6 of 10 rounds (seeds 43, 44, 45; identical across attacks), and for Multi-Krum in 9–10 of 10 rounds. In every Krum and Multi-Krum pair, each changed round was one in which the selection differed from the shadow's. Since attackers were never selected, the change comes from *exclusion*: had the two malicious clients submitted honest updates, the rule would sometimes have selected one of them. Under these attacks the robust rules therefore pay for robustness by losing honest contributors, not by admitting poisoned ones. The shadow aggregate is hashed but not evaluated, so E6 shows *whether* the aggregate changed, not by how much accuracy.
### 9.6 Reproducibility and independent verification

Two runs were re-executed (`v2_iid_fedavg_labelflip_s44`, `v2_iid_multi_krum_scale_s43`); both reproduced every per-round global-state hash and every metric exactly (accuracy 94.28% and 94.65%). An independent script (`scripts/verify_final_results.py`) re-read all 314 run directories without using the analysis tables and confirmed: one source revision, one dataset identity and one split across all runs; on-disk MNIST bytes equal to the recorded hashes; the 55,000/5,000/10,000 split in every run; configuration hashes; the frozen YAML manifest; attack activation in every attacked round (scaled norms exactly ×10, sign-flip and label-flip norms preserved, honest submissions unaltered); that every Krum/Multi-Krum selection equals the lowest recorded scores by client ID (2,170 rounds); FedAvg weights equal to sample counts (970 rounds); unbroken hash chains; finite metrics; the 12 cell means and SDs; the 12 exact *p*-values and Holm adjustments; the selection counts; and re-validation of all 27 pair manifests. All 15 checks passed (`reports/FINAL_INDEPENDENT_VERIFICATION.json`).

## 10. Exploratory results

These analyses use 3–5 seeds and no multiplicity correction; they support no confirmatory claim.

**Non-IID data (E5, α = 0.5, n = 5).**

| Aggregator | Clean | Scaling | Sign flip | Label flip |
|---|---|---|---|---|
| FedAvg | 92.63 ± 0.57 | 48.39 ± 15.88 | 82.43 ± 9.62 | 90.91 ± 3.73 |
| Krum | 75.35 ± 3.95 | 75.88 ± 3.09 | 75.07 ± 3.99 | 76.63 ± 4.02 |
| Multi-Krum | 89.21 ± 3.87 | 90.68 ± 1.30 | 90.39 ± 1.49 | 89.48 ± 2.19 |

With heterogeneous clients Krum's clean cost rose to 17.3 pp (0/5 seeds positive), because selecting one client's model is expensive when label distributions differ. Multi-Krum cost 3.4 pp when clean but was the best arm under scaling (+42.3 pp over FedAvg, 5/5 seeds) and under sign flip (+7.96 pp, 4/5 seeds). Unlike under IID data, it did select attackers: 47 of 300 slots (15.7%, in 39 of 50 rounds) under label flip and 5 of 300 (1.7%) under sign flip; none under scaling. Krum selected no attacker. FedAvg's sign-flip impact rose to 10.2 pp, and under label flip its targeted 1→7 rate reached 11.9% with class-1 recall of 81.4%.

![Figure 7. IID versus non-IID final accuracy.](reports/figures/protocol_v2/fig5_iid_vs_noniid.png)

**Malicious fraction (E7a, n = 3).** With one attacker, scaling barely affected FedAvg (94.33%); with three, FedAvg fell to 15.57%. Krum (*f* = 1/3) and Multi-Krum (*m* = 7/5) selected no attacker at either fraction, and their accuracy again did not depend on the attack.

**Multi-Krum m (E7b, n = 3).** Clean / attacked accuracy was 94.31 / 93.98% at *m* = 2 and 94.42 / 94.55% at *m* = 4, against 94.48 / 94.51% at *m* = 6 (E1–E4). Averaging more selected updates helps slightly; no attacker was selected at any *m*.

**Pilot with the historical 3-round settings.** A separate eight-run pilot (`configs/pilot_mk_m6/`, Multi-Krum *m* = 6, *f* = 2, CPU, 3 rounds, no validation split, seeds 43–44) completes the historical pilot matrix and is not pooled with protocol-v2 data. All eight runs completed. Multi-Krum selected no malicious update under sign flip or the ×10 scaled sign flip (0 of 36 selection slots for each attack: 2 seeds × 3 rounds × m = 6) and reached 89.95–89.96% in both, while the historical FedAvg pilot collapsed to 1.36–2.38% under the scaled sign flip. The identity control (attackers submit their honest models) was bit-identical to the clean run, and the sign-flip and scaled-sign-flip runs were bit-identical to each other — the same exclusion mechanism as in Section 9.4. A repeated execution on the CPU reproduced every per-round state hash (`FINAL_STATISTICAL_ANALYSIS.md` §8).

## 11. Discussion

The results reproduce the expected qualitative picture with unusually clean evidence. A ×10 scaling attack by two of ten clients destroys FedAvg, and both distance-based rules neutralise it completely under IID data. The more informative results are the smaller ones. First, the price of robustness: Krum gives up 0.9 pp without attack under IID data and 17.3 pp under Dirichlet skew, which argues against single-selection Krum whenever client data differ. Multi-Krum with *m* = 6 recovers almost all of that cost (0.105 pp under IID data) while keeping the protection. Second, the mechanism: the selection records and C1/C2 pairs show that robustness here comes entirely from exclusion, and that the cost of robustness under attack is the loss of honest updates that resemble the excluded ones. Third, heterogeneity weakens the separation that the rules rely on: under non-IID data honest updates are themselves far apart, and Multi-Krum began to admit label-flipped updates.

The bit-identical attacked runs are a consequence of the paired design rather than a defect. They mean that, for these attacks, the three attacked conditions are a single experiment for Krum and Multi-Krum, and the effective sample for attack-type comparisons within a robust rule is zero. We report them as such rather than as independent confirmations.

## 12. Limitations

- **Non-adaptive attackers.** Scaling, sign flip and label flip are the cases where distance-based selection works best. Attacks designed against Krum [baruch2019; xie2020; fang2020] were not evaluated, and zero malicious selections must not be read as robustness to them.
- **Short fixed budget.** Ten rounds of one local epoch; clean arms are still improving at round 10, so effect sizes, especially Krum's clean cost, may change with longer training.
- **One dataset, one model, small federation.** MNIST, a small CNN, ten clients, full participation.
- **Few seeds outside E1–E4.** E5–E7 use 3–5 seeds; their intervals are wide.
- **Floor effects.** Most confirmatory *p*-values are at the floor of the exact test.
- **Shadow aggregate not evaluated.** E6 shows whether, not how much, the attack changed the aggregate.
- **One hardware platform.** Bitwise reproducibility was shown on one GPU, driver and PyTorch build only.
- **No privacy mechanism.** The study concerns robustness; it implements neither differential privacy nor cryptographic secure aggregation.

## 13. Threats to validity

*Internal validity.* Pairing by seed, matched per-client streams and a fixed *f* remove the confounds found in the historical baseline. All runs were executed from one frozen source revision, verified at start-up. *Construct validity.* Final-round test accuracy is a reasonable primary endpoint for a fixed budget but says nothing about convergence speed or about targeted effects, which we report separately. *Statistical conclusion validity.* The exact permutation test makes no distributional assumption; Holm correction controls the familywise error across the confirmatory family; exploratory results are labelled as such. *External validity.* Limited by the dataset, model, federation size and attack class listed above.

## 14. Conclusion

In a pre-registered, fully executed and independently verified comparison, Krum and Multi-Krum neutralised non-adaptive scaling, sign-flip and label-flip attacks by two of ten MNIST clients under IID data, where FedAvg lost up to 64.7 pp. Multi-Krum with *m* = 6 achieved this at a clean-data cost of about 0.1 pp, against 0.9 pp for Krum. Under label skew, Krum's cost grew to 17.3 pp and Multi-Krum began to admit poisoned updates. Selection records and counterfactual pairs show that robustness came from excluding the attackers and cost the contributions of honest clients that resembled them.

## 15. Future work

Evaluate adaptive attacks (ALIE, inner-product manipulation, optimisation-based attacks against Krum); evaluate the shadow aggregate to measure the accuracy cost of exclusion directly; extend to longer training, partial participation, larger federations, further datasets and models; add median, trimmed-mean, Bulyan and FLTrust baselines; and test cross-hardware reproducibility.

## Data and code availability

Code, frozen configurations, raw run records, analysis tables, figures and verification outputs are in the SecureFLResearch repository. `REPRODUCIBILITY.md` gives the exact commands. The MNIST files themselves are not redistributed; their SHA-256 values are listed in `reports/DATASET_SHA256SUMS.txt`.

## References

Each reference was checked against the publisher, proceedings, Crossref or arXiv page listed in `research/REFERENCE_VERIFICATION_2026-12-06.md`.

- **[bagdasaryan2020]** E. Bagdasaryan, A. Veit, Y. Hua, D. Estrin, V. Shmatikov. How To Backdoor Federated Learning. *Proc. AISTATS 2020*, PMLR 108:2938–2948, 2020.
- **[baruch2019]** G. Baruch, M. Baruch, Y. Goldberg. A Little Is Enough: Circumventing Defenses For Distributed Learning. *Advances in Neural Information Processing Systems 32 (NeurIPS 2019)*, 2019.
- **[bhagoji2019]** A. N. Bhagoji, S. Chakraborty, P. Mittal, S. Calo. Analyzing Federated Learning through an Adversarial Lens. *Proc. ICML 2019*, PMLR 97:634–643, 2019.
- **[blanchard2017]** P. Blanchard, E. M. El Mhamdi, R. Guerraoui, J. Stainer. Machine Learning with Adversaries: Byzantine Tolerant Gradient Descent. *Advances in Neural Information Processing Systems 30 (NIPS 2017)*, 2017.
- **[cao2021]** X. Cao, M. Fang, J. Liu, N. Z. Gong. FLTrust: Byzantine-robust Federated Learning via Trust Bootstrapping. *Network and Distributed System Security Symposium (NDSS)*, 2021.
- **[elmhamdi2018]** E. M. El Mhamdi, R. Guerraoui, S. Rouault. The Hidden Vulnerability of Distributed Learning in Byzantium. *Proc. ICML 2018*, PMLR 80:3521–3530, 2018.
- **[fang2020]** M. Fang, X. Cao, J. Jia, N. Gong. Local Model Poisoning Attacks to Byzantine-Robust Federated Learning. *29th USENIX Security Symposium*, pp. 1605–1622, 2020.
- **[holm1979]** S. Holm. A Simple Sequentially Rejective Multiple Test Procedure. *Scandinavian Journal of Statistics* 6(2):65–70, 1979.
- **[hsu2019]** T.-M. H. Hsu, H. Qi, M. Brown. Measuring the Effects of Non-Identical Data Distribution for Federated Visual Classification. arXiv:1909.06335, 2019.
- **[kairouz2021]** P. Kairouz, H. B. McMahan, et al. Advances and Open Problems in Federated Learning. *Foundations and Trends in Machine Learning* 14(1–2):1–210, 2021. DOI 10.1561/2200000083.
- **[lecun1998]** Y. LeCun, L. Bottou, Y. Bengio, P. Haffner. Gradient-Based Learning Applied to Document Recognition. *Proceedings of the IEEE* 86(11):2278–2324, 1998. DOI 10.1109/5.726791.
- **[li2020]** T. Li, A. K. Sahu, M. Zaheer, M. Sanjabi, A. Talwalkar, V. Smith. Federated Optimization in Heterogeneous Networks. *Proceedings of Machine Learning and Systems (MLSys) 2*, 2020.
- **[mcmahan2017]** H. B. McMahan, E. Moore, D. Ramage, S. Hampson, B. Agüera y Arcas. Communication-Efficient Learning of Deep Networks from Decentralized Data. *Proc. AISTATS 2017*, PMLR 54:1273–1282, 2017.
- **[tolpegin2020]** V. Tolpegin, S. Truex, M. E. Gursoy, L. Liu. Data Poisoning Attacks Against Federated Learning Systems. *ESORICS 2020*, LNCS, pp. 480–501, 2020. DOI 10.1007/978-3-030-58951-6_24.
- **[xie2020]** C. Xie, O. Koyejo, I. Gupta. Fall of Empires: Breaking Byzantine-tolerant SGD by Inner Product Manipulation. *Proc. 35th Conference on Uncertainty in Artificial Intelligence (UAI)*, PMLR 115:261–270, 2020.
- **[yin2018]** D. Yin, Y. Chen, K. Ramchandran, P. Bartlett. Byzantine-Robust Distributed Learning: Towards Optimal Statistical Rates. *Proc. ICML 2018*, PMLR 80:5650–5659, 2018.
