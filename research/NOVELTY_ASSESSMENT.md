# Novelty Assessment

## Conclusion

SecureFLResearch does **not** currently contain a sufficiently novel algorithm or demonstrated methodological contribution to justify claims of a novel Byzantine-robust defense. The primary defensible contribution is a reproducible empirical methodology and implementation laboratory comparing established baselines on a documented MNIST threat model.

## Existing claims that are supported

- FedAvg, FedProx-compatible local training, Krum, and Multi-Krum can be implemented and executed in one reproducible package.
- MNIST client partitions and controlled label/sign/scale attacks can be configured and evaluated.
- In the inspected four-seed canonical runs, the historical implementation of Krum/Multi-Krum did not select the designated malicious clients in the reported diagnostic groups.
- The historical evaluation data support limited descriptive, exploratory four-seed comparisons.

## Claims that are not supported

- Universal Byzantine robustness.
- General superiority of Krum or Multi-Krum over FedAvg.
- Robustness against arbitrary, adaptive, optimization-aware, or unknown attacks.
- Robustness across datasets, models, partitions, participation patterns, or Byzantine fractions.
- Statistical significance based on four seeds and three rounds.
- A novel aggregation contribution.
- Differential privacy or cryptographic secure aggregation.

## Possible defensible contribution framing

Position the project as:

1. **A reproducible comparative empirical study** of established FL aggregation baselines under explicit attacks.
2. **A diagnostic benchmark** that records malicious-client selection, not only final accuracy.
3. **A reproducibility engineering study** that validates configuration, source, dataset, result, and figure provenance.

## Required change for a novel-claim contribution

A novel algorithm would require:

- A clearly defined and distinct theoretical or practical objective.
- Pseudocode and threat-model assumptions.
- Correct implementation and unit tests.
- Fair baselines under matched partitions and attacks.
- Ablation and sensitivity experiments.
- Independent reruns and sufficient seed counts.
- Comparisons against relevant literature defenses.

Until those requirements are met, all manuscript language should remain descriptive and exploratory.
