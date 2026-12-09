# Limitations — SecureFLResearch

What the evidence in this repository does **not** establish, and why. These limits apply to every claim in `RESULTS_ANALYSIS.md`, `RESEARCH_FINDINGS.md` and `FINAL_RESEARCH_PAPER.md`.

## Scope of the threat model

1. **Non-adaptive attacks only.** Scaling, sign flip and label flip are the cases in which distance-based selection works best. Attacks constructed against Krum — "A Little Is Enough" (Baruch et al., 2019), inner-product manipulation (Xie et al., 2020) and optimisation-based local model poisoning (Fang et al., 2020) — were not evaluated. ALIE and IPM transformations exist in `attacks.py` but were not part of protocol v2. Zero malicious selections must not be read as robustness to them.
2. **No collusion beyond a shared rule**, no knowledge of other clients' updates, no backdoor triggers.
3. **Honest server; full participation.** No client sampling, dropouts or stragglers.

## Scale and generality

4. **One dataset and one model.** MNIST with a small CNN. Results for harder tasks or larger models are not established.
5. **Ten clients.** Cross-device federations with hundreds of clients and partial participation behave differently.
6. **Fixed 10-round budget.** Clean IID arms are still improving at round 10; effect sizes, particularly Krum's clean-data cost, may change with longer training. Results describe the budget, not convergence.

## Statistics

7. **Few seeds outside E1–E4.** E5 has 5 seeds (smallest attainable exact *p* = 0.0625), E6–E7 have 3. Their intervals are wide and they are exploratory.
8. **Floor effects.** Most confirmatory Holm *p*-values sit at the floor of the exact test (0.0234); they indicate that all seeds agreed, not effect size.
9. **Identical attacked runs.** For Krum and Multi-Krum under IID data the three attacked conditions produce bit-identical models per seed, so they are one observation, not three independent confirmations.
10. **No equivalence testing.** "No significant difference" (e.g. Multi-Krum vs FedAvg under label flip) is not evidence of equivalence.

## Measurement

11. **Shadow aggregate not evaluated.** The C1/C2 pairs show whether the attack changed the aggregate, not how much accuracy the change cost.
12. **One hardware platform.** Bitwise reproducibility was shown on one GPU, driver and PyTorch build. Other hardware can differ in the last bits.

## Engineering

13. **FedAvg has no guard against non-finite model values.** A NaN or infinite tensor from a client propagates into the FedAvg average (Krum and Multi-Krum exclude a single non-finite update). This is pinned by `tests/test_release_regressions.py`. The hashed experiment source was deliberately kept byte-identical to the campaign revision; every protocol-v2 run was verified to contain only finite updates.
14. **Simulation, not deployment.** No network transport, secure aggregation, differential privacy or formal guarantee.
15. **No external provenance anchor.** The frozen experiment commit is not yet signed or timestamped externally (audit L-6; requires the repository owner).

## Historical data

16. The baseline runs in `results/` used 3 rounds and an oracle *f*. They are kept as evidence of the project's history; no claim rests on them.
