# Research Findings — SecureFLResearch

A short statement of what the protocol-v2 study found, with the evidence for each finding. Full numbers: `RESULTS_ANALYSIS.md` and `FINAL_STATISTICAL_ANALYSIS.md`; paper: `FINAL_RESEARCH_PAPER.md`. Every value below was re-derived from raw run records by `scripts/verify_final_results.py` (15/15 checks passed).

**Setting:** MNIST, 10 clients, 2 malicious, 10 rounds, *f* = 2 and Multi-Krum *m* = 6 in every arm. Confirmatory claims use E1–E4 (IID, 10 paired seeds, Holm-corrected); everything else is exploratory.

## Confirmatory findings (IID, n = 10 seeds)

| # | Finding | Evidence |
|---|---|---|
| F1 | A ×10 scaling attack by 2 of 10 clients collapses FedAvg to **29.91% ± 11.47** (clean 94.58%); Krum (93.82%) and Multi-Krum (94.51%) are unaffected. | `AGGREGATOR_COMPARISON.csv`: Krum − FedAvg +63.90 pp, Multi-Krum − FedAvg +64.59 pp, 10/10 seeds, Holm *p* = 0.023 |
| F2 | Sign flipping costs FedAvg **1.69 pp**; the robust rules recover it (Krum +0.92 pp, Multi-Krum +1.62 pp over FedAvg). | `ATTACK_ANALYSIS.csv`; `AGGREGATOR_COMPARISON.csv` |
| F3 | Label flipping 1→7 costs FedAvg only **0.12 pp** overall but raises its 1→7 confusion about sevenfold (0.08% → 0.57%); Krum and Multi-Krum show no change. Multi-Krum and FedAvg do not differ significantly in overall accuracy (Holm *p* = 0.27). | `cell_summary.csv` (targeted flip rate); `AGGREGATOR_COMPARISON.csv` |
| F4 | Robustness has a price without attack: Krum **−0.90 pp**, Multi-Krum **−0.105 pp** relative to FedAvg; Multi-Krum beats Krum by 0.80 pp. | `AGGREGATOR_COMPARISON.csv` (clean rows) |
| F5 | H1, H2 and H3 are all supported; 11 of 12 confirmatory contrasts are significant. | `reports/protocol_v2/confirmatory_tests.csv` |

## Mechanism

| # | Finding | Evidence |
|---|---|---|
| F6 | Under IID data Krum and Multi-Krum selected **0 of 2,100** malicious slots, in every round, seed and attack (also 0 in E7a/E7b). | `CLIENT_SELECTION_ANALYSIS.csv`; verifier V8, V14 |
| F7 | A sign-flipped update has the same norm as an honest one (0.333 vs 0.331) yet is always excluded: Krum scores distances, not norms. | `CLIENT_SELECTION_ANALYSIS.csv`; Fig. 8 |
| F8 | For each seed, all three attacked Krum runs are **bit-identical** (same selections every round, same final model hash), and likewise for Multi-Krum (30/30 each). Cause: attackers are never selected and honest clients use matched random streams. This explains the identical columns and the previously unexplained "same selections under every attack". | `krum_identical_selection_check.csv` |
| F9 | In C1/C2 pairs the attack changed the Krum aggregate in 3–6 of 10 rounds and the Multi-Krum aggregate in 9–10 of 10, always through a changed *selection*: robustness is paid for by excluding honest contributors similar to the attackers, not by admitting poisoned updates. | `pairs_summary.csv`; all 27 pair manifests re-validate (V15) |

## Exploratory findings

| # | Finding | Evidence |
|---|---|---|
| F10 | Under Dirichlet α = 0.5, Krum's clean cost rises to **17.3 pp**; Multi-Krum costs 3.4 pp but stays best under scaling (+42.3 pp) and sign flip (+8.0 pp). | `exploratory_noniid_tests.csv` (n = 5) |
| F11 | Under non-IID data Multi-Krum **admits** label-flipped updates in 47 of 300 slots (15.7%) and sign-flipped ones in 5 of 300; Krum admits none. | `CLIENT_SELECTION_ANALYSIS.csv` |
| F12 | With 3 of 10 attackers, scaling drives FedAvg to 15.6%; Krum and Multi-Krum still select no attacker. | `cell_summary.csv` (E7a, n = 3) |
| F13 | Multi-Krum improves slightly with larger *m* (attacked: 93.98% at *m* = 2, 94.55% at *m* = 4, 94.51% at *m* = 6). | `cell_summary.csv` (E7b, n = 3) |

## Reproducibility

| # | Finding | Evidence |
|---|---|---|
| F14 | Two re-executed runs reproduced every per-round global-state hash and metric exactly (same hardware and software). | `reproducibility_check.csv` |
| F15 | All 314 runs share one source revision, one dataset identity and one validation split; every configuration hash, attack activation, Krum selection, FedAvg weight and hash chain re-verifies. | `reports/FINAL_INDEPENDENT_VERIFICATION.json` |

## What these findings do not show

Robustness to adaptive attacks, behaviour beyond 10 rounds, other datasets or models, or cross-hardware bit identity. See `LIMITATIONS.md`.
