# Final Statistical Analysis — SecureFLResearch

**Data:** 314 protocol-v2 run directories (`results_v2*/`), all completed; plus the 8-run Multi-Krum *m* = 6 pilot (§8, not pooled).
**Plan:** `EXPERIMENTAL_PROTOCOL.md` §9–10, frozen before data collection. Nothing in the plan was changed after results were seen.
**Computation:** `scripts/analyze_protocol_v2.py` → `reports/protocol_v2/*.csv`. **Independent check:** `scripts/verify_final_results.py` recomputed the cell statistics, the 12 confirmatory tests, Holm adjustment and selection counts from raw run records and matched every value (checks V12–V14; tolerance 10⁻⁹ for means and SDs, 10⁻⁶ for *p*-values).
**Release tables:** `FINAL_RESULTS.csv` (one row per run), `AGGREGATOR_COMPARISON.csv`, `ATTACK_ANALYSIS.csv`, `CLIENT_SELECTION_ANALYSIS.csv`.

Accuracy and macro-F1 in percent; differences in percentage points (pp).

## 1. Why these tests

- **Pairing.** Within a seed, every arm shares initialisation, partition, attacker identities and per-client random streams, so the seed is the unit and contrasts are paired.
- **Exact sign-flip permutation test.** With 10 pairs, normality of differences cannot be checked meaningfully; the exact test needs only exchangeability of signs under H0 and enumerates all 1,024 sign patterns. The smallest attainable two-sided *p* is 2/1024 = 0.00195.
- **Holm–Bonferroni** over the pre-registered family of 12 contrasts controls the familywise error rate at 0.05 without assuming independence between contrasts (they share arms).
- **Effect sizes** carry the magnitude: mean paired difference with a 95% percentile bootstrap CI (10,000 resamples of seeds, seed 0) and a paired-*t* CI, and Cohen's *d*~z~.
- **Not done, deliberately:** no equivalence tests (no margin was pre-specified), no tests on E5–E7 beyond uncorrected exploratory estimates, no test across the three attacked Krum (or Multi-Krum) conditions — they are bit-identical (§6), so a test would be meaningless.

## 2. Descriptive statistics (E1–E4, IID, n = 10 seeds per cell)

| Aggregator | Condition | Accuracy mean ± SD | 95% t-CI | Macro-F1 mean ± SD | Degradation vs own clean (pp) |
|---|---|---|---|---|---|
| FedAvg | Clean | 94.58 ± 0.26 | [94.40, 94.76] | 94.53 ± 0.26 | — |
| FedAvg | Scaling ×10 | 29.91 ± 11.47 | [21.71, 38.12] | 22.57 ± 10.45 | 64.67 |
| FedAvg | Sign flip | 92.89 ± 0.34 | [92.65, 93.13] | 92.81 ± 0.34 | 1.69 |
| FedAvg | Label flip 1→7 | 94.46 ± 0.32 | [94.23, 94.69] | 94.42 ± 0.32 | 0.12 |
| Krum | Clean | 93.68 ± 0.51 | [93.31, 94.04] | 93.61 ± 0.54 | — |
| Krum | each attack | 93.82 ± 0.37 | [93.55, 94.09] | 93.75 ± 0.39 | −0.14 |
| Multi-Krum (*m* = 6) | Clean | 94.48 ± 0.28 | [94.28, 94.67] | 94.42 ± 0.28 | — |
| Multi-Krum | each attack | 94.51 ± 0.29 | [94.30, 94.71] | 94.45 ± 0.29 | −0.03 |

Full per-cell statistics (median, min–max, losses, validation metrics, targeted flip rate, runtime) are in `reports/protocol_v2/cell_summary.csv`; every interval above is copied from it. Per-round means for every cell are in `reports/protocol_v2/rounds_long.csv` and Figure 6 (`fig6_accuracy_curves.png`).

## 3. Confirmatory family (12 contrasts)

See `AGGREGATOR_COMPARISON.csv` (independently recomputed) and `reports/protocol_v2/confirmatory_tests.csv` (with bootstrap and *t* intervals).

| Condition | Contrast | Mean Δ (pp) | 95% bootstrap CI | *d*~z~ | Seeds > 0 | Exact *p* | Holm *p* |
|---|---|---|---|---|---|---|---|
| Scaling | Krum − FedAvg | +63.90 | [57.06, 70.39] | 5.61 | 10/10 | 0.0020 | 0.0234 |
| Scaling | Multi-Krum − FedAvg | +64.59 | [57.73, 71.18] | 5.63 | 10/10 | 0.0020 | 0.0234 |
| Scaling | Multi-Krum − Krum | +0.69 | [0.46, 0.95] | 1.65 | 10/10 | 0.0020 | 0.0234 |
| Sign flip | Krum − FedAvg | +0.92 | [0.65, 1.16] | 2.13 | 9/10 | 0.0039 | 0.0234 |
| Sign flip | Multi-Krum − FedAvg | +1.62 | [1.50, 1.73] | 8.13 | 10/10 | 0.0020 | 0.0234 |
| Sign flip | Multi-Krum − Krum | +0.69 | [0.46, 0.95] | 1.65 | 10/10 | 0.0020 | 0.0234 |
| Label flip | Krum − FedAvg | −0.64 | [−0.93, −0.39] | −1.40 | 0/10 | 0.0020 | 0.0234 |
| Label flip | Multi-Krum − FedAvg | +0.05 | [−0.03, 0.13] | 0.37 | 7/10 | 0.2695 | 0.2695 |
| Label flip | Multi-Krum − Krum | +0.69 | [0.46, 0.95] | 1.65 | 10/10 | 0.0020 | 0.0234 |
| Clean | Krum − FedAvg | −0.90 | [−1.18, −0.67] | −2.07 | 0/10 | 0.0020 | 0.0234 |
| Clean | Multi-Krum − FedAvg | −0.105 | [−0.165, −0.044] | −1.00 | 2/10 | 0.0176 | 0.0352 |
| Clean | Multi-Krum − Krum | +0.80 | [0.57, 1.05] | 1.93 | 10/10 | 0.0020 | 0.0234 |

**Result:** 11 of 12 significant at familywise α = 0.05. H1, H2 and H3 are supported (`RESULTS_ANALYSIS.md` §2.3). The non-significant contrast (label flip, Multi-Krum − FedAvg) is not evidence of equivalence.

**Reading the *p*-values.** Ten of the eleven significant contrasts have every seed in the same direction and sit at the Holm floor (12 × 2/1024). They establish direction, not size. The Multi-Krum − Krum contrast is identical under the three attacks because the attacked runs are identical (§6).

## 4. Attack impact (clean − attacked, paired by seed)

From `ATTACK_ANALYSIS.csv` / `reports/protocol_v2/attack_impact.csv`:

| Aggregator | Scaling | Sign flip | Label flip |
|---|---|---|---|
| FedAvg | 64.67 [56.41, 72.92], *p* = 0.0020 | 1.69 [1.56, 1.81], *p* = 0.0020 | 0.12 [0.06, 0.18], *p* = 0.0020 |
| Krum | −0.14 [−0.34, 0.06], *p* = 0.086 | identical | identical |
| Multi-Krum | −0.03 [−0.10, 0.04], *p* = 0.395 | identical | identical |

(Uncorrected secondary endpoint; 95% *t*-CIs.)

**Targeted effect of label flipping** (descriptive): FedAvg's share of true-1 test images predicted as 7 rose from 0.08% to 0.57%, and its class-1 recall fell from 98.25% to 96.20%. Krum (0.07%) and Multi-Krum (0.09%) were unchanged.

## 5. Client-selection statistics

From `CLIENT_SELECTION_ANALYSIS.csv` (recomputed from round diagnostics, check V14):

| Data | Aggregator | Condition | Malicious / all selections | Mean ‖update‖ malicious / honest |
|---|---|---|---|---|
| IID | Krum | scale / sign flip / label flip | 0/100 each | 3.326 / 0.331; 0.333 / 0.331; 0.466 / 0.331 |
| IID | Multi-Krum | scale / sign flip / label flip | 0/600 each | 3.273 / 0.325; 0.327 / 0.325; 0.463 / 0.325 |
| Non-IID | Krum | any | 0/50 each | — |
| Non-IID | Multi-Krum | label flip | **47/300** (39 of 50 rounds) | — |
| Non-IID | Multi-Krum | sign flip | **5/300** (5 rounds) | — |
| Non-IID | Multi-Krum | scale / clean | 0/300 | — |

E7a and E7b (IID) also had zero malicious selections. Every recorded selection equals the lowest recorded Krum scores by client ID (V8, 2,170 rounds).

## 6. Investigation: identical Krum and Multi-Krum selections across attacks

**Observation.** For every seed, the scaling, sign-flip and label-flip runs of Krum selected the same clients in every round and ended with the same final-model hash; likewise for Multi-Krum (`krum_identical_selection_check.csv`: 30/30 for each). The historical baseline showed the same pattern without an explanation.

**Candidate causes and evidence:**

| Candidate cause | Test | Result |
|---|---|---|
| Output or data reuse (the same run written three times) | For all 60 attacked-vs-attacked pairs: configuration hashes, start times and malicious clients' submitted update norms | Ruled out. 60/60 have distinct config hashes and start times; malicious submissions differ in every round of all 60 pairs. |
| Attack not activated | Per-round check of every attacked run (V7) | Ruled out. Scaled norms are exactly ×10; sign-flip and label-flip norms are preserved as specified; honest submissions are never altered. FedAvg runs with the same attacks differ strongly. |
| Implementation error in scoring/selection | Selection vs recomputed arg-min of recorded scores by client ID (V8); unit tests of Krum, Multi-Krum and feasibility | Ruled out. 2,170/2,170 rounds consistent. |
| Configuration (oracle *f* varying by condition) | `f_assumed` in every config | Ruled out. *f* = 2 and *m* = 6 in every arm (the historical confound C-3 is removed). |
| **Expected behaviour: perfect exclusion + matched client randomness** | Honest clients' submitted norms across the three attacked runs; selection of malicious clients | **Confirmed.** In 60/60 pairs the honest submissions are identical in every round, and no malicious update is ever selected. The aggregate is therefore a function of the same honest updates in each attacked run, so the trajectories coincide. |

**Clean runs differ** because the two would-be attackers then submit honest updates that can be selected: clean and attacked runs matched in only 3/30 Krum comparisons (all seed 51) and 0/30 Multi-Krum comparisons.

**Consequences for the analysis.** (i) Within Krum or Multi-Krum, the three attacked cells are one experiment; they are not reported as three independent confirmations. (ii) Krum's attack impact is slightly negative (−0.14 pp, n.s.) because under attack it chooses among eight honest updates rather than ten. (iii) Under non-IID data the pattern breaks, as expected, because Multi-Krum sometimes selects attackers there.

## 7. Exploratory analyses

Uncorrected; labelled exploratory in the protocol.

- **Non-IID (E5, n = 5):** Krum − FedAvg clean −17.28 pp [−20.06, −14.50]; Multi-Krum − FedAvg clean −3.42 pp [−7.01, −1.41]; under scaling Multi-Krum − FedAvg +42.28 pp [31.10, 54.74]; under sign flip +7.96 pp [0.82, 16.22]. The smallest attainable exact *p* with 5 seeds is 0.0625. Source: `reports/protocol_v2/exploratory_noniid_tests.csv`.
- **Malicious fraction (E7a, n = 3):** FedAvg under scaling 94.33% (fraction 0.1) and 15.57% (0.3); Krum 94.08 / 93.79%; Multi-Krum 94.59 / 94.51%.
- **Multi-Krum m (E7b, n = 3):** clean 94.31 / 94.42% and attacked 93.98 / 94.55% for *m* = 2 / 4.

## 8. Multi-Krum m = 6 pilot (historical 3-round settings)

**Status:** executed 2026-12-09, 8/8 runs completed (return code 0), through the provenance-gated CLI (`scripts/run_pilot_mk_m6.py`; log `reports/PILOT_MK_M6_RUN_LOG.csv`; table `reports/PILOT_MK_M6_RESULTS.csv`). Settings are the pre-v2 pilot settings — 3 rounds, CPU, no validation split, legacy global RNG, *f* = 2, *m* = 6, seeds 43–44 — so these runs are comparable only with the 26 historical pilot runs in `results_pilot/`, never with protocol v2. Feasibility and descriptive only; no test is applied to *n* = 2.

| Condition | Multi-Krum *m* = 6 accuracy (s43 / s44) | Malicious selected | Historical FedAvg (s43 / s44) | Historical Krum (s43 / s44) |
|---|---|---|---|---|
| none (clean) | 89.60 / 89.87 | — | 89.60 / 90.24 | 87.66 / 88.98 |
| identity (attackers submit honest models) | 89.60 / 89.87 | 5/18 and 2/18 (honest models) | 89.60 / 90.24 | 87.66 / 88.98 |
| sign flip | 89.95 / 89.96 | 0/18, 0/18 | 87.18 / 87.40 | 87.66 / 88.82 |
| scaled sign flip (×10) | 89.95 / 89.96 | 0/18, 0/18 | **1.36 / 2.38** | 87.66 / 88.82 |

Observations, all consistent with §6:

- **identity = clean, bit for bit** (per-round global-state hashes identical for both seeds): designated attackers that submit their honest model leave the run unchanged, which checks the attack bookkeeping.
- **sign flip = scaled sign flip, bit for bit**: Multi-Krum excludes the attackers in both, so the same honest updates are averaged.
- Multi-Krum is not hurt by either attack; FedAvg collapses under the scaled sign flip.
- The clean Multi-Krum and historical FedAvg values coincide at seed 43 in final accuracy only (8,960/10,000 correct in both); their per-round accuracies (74.07/86.49 vs 73.74/86.50) and macro-F1 differ.
- **CPU determinism:** an earlier execution of `pilot_mnist_multi_krum_m6_none_seed43` and the logged one have identical per-round global-state hashes and metrics.

## 9. Reproducibility of the statistics

`scripts/analyze_protocol_v2.py` is deterministic (fixed bootstrap seed, exact tests), so the same inputs give byte-identical tables. `tests/test_analysis_v2.py` checks the statistical functions against hand-computed values. `scripts/verify_final_results.py` recomputes the confirmatory statistics with an independent implementation.
