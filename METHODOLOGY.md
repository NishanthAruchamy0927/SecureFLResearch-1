# Methodology — SecureFLResearch

This is a readable summary of how the study was designed and analysed. The binding specification is `EXPERIMENTAL_PROTOCOL.md` (v2.0, frozen 2026-12-06 before any run); where the two differ, the protocol wins.

## 1. Pilot versus final experiments

| Stage | Settings | Purpose | Used for claims? |
|---|---|---|---|
| Historical baseline (`results/`) | 3 rounds, *f* inferred from the true attacker count, no validation split, seeds 43–46 | original exploratory study | **No** — confounded (audit C-3, H-1, H-2) |
| Pilots (`results_pilot/`, `results_pilot_mk_m6/`) | 3 rounds, CPU, *f* = 2, seeds 43–44 | check that the code paths and the *m* = 6 configuration run end to end | **No** — feasibility only |
| **Protocol v2.0** (`results_v2*`) | 10 rounds, GPU, *f* = 2 and *m* = 6 in every arm, 55k/5k/10k split, per-client random streams | the study | **Yes** |

The historical settings (10 clients, 20% malicious, batch 64, learning rate 0.01, one local epoch) were kept in v2; the number of rounds (3 → 10), the handling of *f*, the validation split and the random-stream scheme were changed, before data collection, for the reasons in `PROJECT_COMPLETION_AUDIT.md`.

## 2. Federation and threat model

- *n* = 10 clients, all participating in every round, synchronous; honest server.
- 2 malicious clients (fraction 0.2), chosen from the run seed and identical across aggregators and attacks for that seed. E7a varies the fraction (0.1, 0.3).
- Attackers are non-adaptive and do not see other clients' updates.
- The server uses *f* = 2 in every arm, including clean ones (E7a: *f* equals the attacker count, 1 or 3).

## 3. Data

MNIST, byte-verified. Validation: 5,000 images held out from the official training file with `numpy.random.default_rng(0)` (same for every run). Training pool: the remaining 55,000, split IID (5,500 per client) or by Dirichlet label skew (α = 0.5, ≥ 10 samples per client). Test: the official 10,000-image file, never partitioned and used for no decision. Normalisation (0.1307, 0.3081).

## 4. Model and local training

CNN: conv(1→32, 3×3)–ReLU–maxpool–conv(32→64, 3×3)–ReLU–maxpool–FC(3136→128)–ReLU–FC(128→10). SGD, learning rate 0.01, momentum 0, batch 64, one local epoch, 10 global rounds, cross-entropy. No tuning, early stopping or model selection.

## 5. Aggregation rules

With *w*~t~ the round-start global model, *w*~k~ client *k*'s submitted model and Δ~k~ = *w*~k~ − *w*~t~:

- **FedAvg:** *w*~t+1~ = Σ~k~ (*n*~k~/*N*) *w*~k~, with *n*~k~ the client's sample count and *N* = Σ *n*~k~.
- **Krum** [Blanchard et al., 2017]: score *s*(*k*) = Σ~j∈𝒩(k)~ ‖Δ~k~ − Δ~j~‖², where 𝒩(*k*) are the *n* − *f* − 2 = 6 nearest other updates; select arg min *s*. Requires *n* > 2*f* + 2.
- **Multi-Krum:** select the *m* = 6 lowest-scored updates and average them uniformly; requires 1 ≤ *m* ≤ *n* − *f* − 2. *m* = 6 is the maximum allowed (`MULTI_KRUM_PARAMETER_DECISION.md`).

The implementation follows these definitions without modification. Infeasible parameters raise an error; nothing is clamped.

## 6. Attacks

| Attack | Malicious submission |
|---|---|
| Scaling | *w*~t~ + 10 Δ~i~ |
| Sign flip | *w*~t~ − Δ~i~ |
| Label flip | model trained on a local view where label 1 → 7 |

Attack activation is recorded and was verified for every attacked round of every run (`FINAL_VERIFICATION_REPORT.md`, V7).

## 7. Design

| ID | Design | Seeds |
|---|---|---|
| E1–E4 | IID, 3 aggregators × 4 conditions | 43–52 (10) — **confirmatory** |
| E5 | Dirichlet α = 0.5, same 12 cells | 43–47 (5) — exploratory |
| E6 | 27 C1/C2 counterfactual pairs | 43–45 — mechanism |
| E7a / E7b | malicious fraction 0.1/0.3; Multi-Krum *m* ∈ {2, 4} | 43–45 — exploratory |
| Repro | 2 runs re-executed | — |

Pairing: the seed fixes initialisation, partition and attackers; each client and round has its own random stream. Differences between arms with the same seed are therefore attributable to the aggregator (or the attack).

## 8. Endpoints and statistics

- **Primary:** test accuracy after round 10. **Secondary:** macro-F1, losses, validation metrics, attack impact, malicious selection share, targeted 1→7 flip rate and class-1 recall, runtime.
- **Unit:** the seed; all comparisons are paired.
- **Confirmatory family:** 12 contrasts on E1–E4 (Krum − FedAvg, Multi-Krum − FedAvg, Multi-Krum − Krum × 4 conditions).
- **Test:** exact two-sided paired sign-flip permutation test (all 2^10 sign patterns). **Multiplicity:** Holm–Bonferroni, α = 0.05.
- **Effect sizes:** mean paired difference (pp) with 95% percentile bootstrap (10,000 resamples, seed 0) and paired-*t* intervals; Cohen's *d*~z~.
- **Exploratory analyses:** same estimators, no correction, labelled exploratory. No equivalence tests (no margin was pre-specified).

## 9. Failure handling, inclusion and exclusion

All runs that completed are included; no run was excluded after inspection. Interrupted runs are moved aside, never deleted, and re-executed from scratch; every attempt is logged in `reports/protocol_v2/run_log.csv` (287 items, 287 completed, 0 failed, 0 interrupted). A deterministic code failure would have stopped its group and created protocol v2.1; none occurred.

## 10. Reproducibility

Every run binds its result to configuration, source, dataset and split hashes and records a per-round global-state hash chain. Two runs were re-executed and matched bit for bit. See `REPRODUCIBILITY.md`.
