# Literature Review

This review is limited to sources used to define the project's threat model, baselines, and honest research contribution. It distinguishes peer-reviewed conference/journal publications from arXiv preprints and describes implementation limitations rather than inferring unsupported claims.

## 1. Federated learning baselines

McMahan et al. introduced Federated Averaging (FedAvg) in **Communication-Efficient Learning of Deep Networks from Decentralized Data** (AISTATS 2017; arXiv:1602.05629). It aggregates local model updates using communication-efficient client sampling and sample-count weighting. FedAvg is not itself Byzantine robust.

Li et al. introduced FedProx in **Federated Optimization in Heterogeneous Networks** (MLSys 2020; arXiv:1812.06127). FedProx adds a proximal local objective to improve robustness under systems and statistical heterogeneity. It is an optimization baseline, not a Byzantine defense.

Kairouz et al.'s **Advances and Open Problems in Federated Learning** (2021) provides a broad authoritative survey of federated optimization, heterogeneity, privacy, robustness, and open research problems (arXiv:1912.04977).

## 2. Byzantine-robust aggregation

Blanchard et al. introduced Krum and derived Byzantine-failure conditions in **Byzantine-Tolerant Machine Learning** (NeurIPS 2017; arXiv:1703.02757). Krum scores each update by summing the squared distances to its nearest neighbors and selects the lowest-scoring update. Multi-Krum averages several lowest-scoring updates. Both depend on the assumed Byzantine bound and on distance properties that can fail under adaptive or heterogeneous updates.

Yin, Chen, Kannan, and Bartlett studied coordinate-wise median and trimmed mean in **Byzantine-Robust Distributed Learning: Towards Optimal Statistical Rates** (ICML 2018; arXiv:1803.01498). These methods are important comparison baselines but are not yet implemented in this repository.

El Mhamdi, Guerraoui, and Rouault proposed Bulyan as a combination of gradient selection and robust averaging in **The Hidden Vulnerability of Distributed Learning in Byzantium** (arXiv:1802.07927), not as a simple Krum variant. It is absent from the current implementation and should not be reported as a completed comparison.

## 3. Byzantine attacks and implementation fidelity

Baruch, Gilad-Baruch, and Goldberg proposed ALIE (**A Little Is Enough: Circumventing Defenses For Distributed Learning**, arXiv:1902.06156). It constructs a coordinated perturbation based on benign update statistics and is not equivalent to a sign-flip or fixed scale factor. The repository has an ALIE-style coordinate-wise `mean - z * population_std` transform, supplied with the benign local states seen by the simulation. This is a prototype with an explicit high-information attacker view; tests exercise the arithmetic but do not establish fidelity to the paper's distributional assumptions or evasion condition.

Xie, Koyejo, and Gupta proposed inner-product manipulation in **Fall of Empires: Breaking Byzantine-tolerant SGD by Inner Product Manipulation** (arXiv:1903.03936). The repository's IPM-style transform subtracts `epsilon` times the mean benign update direction from the current global state. Its explicit use of the complete benign participant set is an omniscient/high-information assumption. The utility is wired into the simulation, but source-level equivalence and end-to-end attack outcomes remain unverified.

Fang et al. studied local model poisoning against Byzantine-robust federated learning in **Local Model Poisoning Attacks to Byzantine-Robust Federated Learning** (USENIX Security 2020). This literature distinguishes optimization-aware attacks from the repository's simple sign-flip and scaling transformations.

## 4. Data poisoning and non-IID behavior

Label flipping is a basic targeted or untargeted data-poisoning strategy. It must be distinguished from model-poisoning update transformations because label-flip behavior depends on local training, the source/target classes, and client data composition.

Non-IID label partitions can interact strongly with robust aggregation. The repository's Dirichlet partition implementation supports an experimental IID/non-IID comparison, but the final study should pin the seed, concentration parameter, sample-size constraints, and validation/test isolation before interpreting heterogeneity results.

## 5. Reproducibility and reporting

Kairouz et al. and the broader FL reproducibility literature emphasize documenting data splits, client sampling, participation, malicious-client identities, seed control, software versions, attack assumptions, and run-level metadata. The working copy now contains raw MNIST SHA-256 values and a source-content manifest; a fresh check found all eight dataset hashes match. Historical run summaries do not all contain the same metadata, and the recovered project has no Git history, so exact source-revision provenance for historical runs cannot be reconstructed. The previous source manifest had stale entries and included its own output; the generator has been corrected to omit the manifest itself.

## 6. Source-status and claim boundary

The arXiv identifiers listed in `REFERENCES.bib` were checked against their arXiv records during the 2026-12-05 audit. Venue metadata is treated as peer-reviewed only where an official proceedings/publisher record was directly verified; other entries are identified as arXiv records rather than silently promoted to peer-reviewed status. The Krum arXiv record uses the title “Byzantine-Tolerant Machine Learning,” while the NeurIPS proceedings title in the bibliography is “Machine Learning with Adversaries: Byzantine Tolerant Gradient Descent”; these are distinct version/record titles for the cited work and should both be cross-checked before submission.

## 7. Current gap

The literature supports a carefully scoped empirical comparison of established methods under a controlled threat model. It does not justify describing SecureFLResearch as a novel secure-FL system or broad Byzantine-robustness study. The defensible contribution remains a baseline/diagnostic laboratory, contingent on completing the revised protocol, end-to-end counterfactual validation, and fixed-parameter comparisons.
