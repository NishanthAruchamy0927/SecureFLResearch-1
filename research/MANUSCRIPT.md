# An Exploratory MNIST Baseline Study of Federated Aggregation Under Malicious Client Updates

## Abstract

This incomplete manuscript describes an exploratory historical evaluation of FedAvg, FedProx, Krum, and Multi-Krum in a simulated MNIST federation. It does not propose a new defense and does not provide privacy, security, or general Byzantine-robustness guarantees. The historical four-seed analysis contains 96 metric records and 960 client-level diagnostic records. Some inspected Krum-family runs report no designated malicious client selected, but the available comparisons have limited seeds and legacy Multi-Krum configurations can vary in effective `f` and `m` between clean and attacked conditions. These results are descriptive only. The revised m=6 pilot and confirmatory study have not been executed.

## 1. Introduction

Federated learning enables multiple clients to train a shared model without centralizing raw data. The server still receives potentially unreliable updates, so Byzantine-robust aggregation is necessary for defensive evaluation [blanchard2017krum]. This manuscript does not propose a novel aggregation algorithm.

## 2. Related work

FedAvg [mcmahan2017communication] is the baseline federated optimizer. FedProx [li2020fedprox] improves heterogeneous local optimization but is not itself a Byzantine defense. Krum and Multi-Krum [blanchard2017krum] select or average updates by distance. Median and trimmed mean [yin2018byzantine] provide additional coordinate-wise baselines not yet implemented in this project.

ALIE [baruch2019little] and IPM [xie2019empire] are advanced model-poisoning references. The repository has ALIE-style and IPM-style code paths, but their research fidelity and attacker-knowledge assumptions have not been validated against the papers. Label-flip and fixed scale/sign transformations are simpler data/model poisoning controls, not equivalent to ALIE or optimization-aware attacks.

## 3. Threat model

The server is honest, synchronous, and receives model updates from participating clients. At most two clients are designated malicious in the ten-client historical design. The revised protocol distinguishes actual malicious participants from an assumed Byzantine bound. It also excludes cryptographic secure aggregation, differential privacy, and formal security guarantees.

## 4. Methodology

The revised protocol document proposes matched partitions, client identities, model initialization, random seeds, and participant schedules. C0 is specified as a ten-client honest baseline, C1 as the attacked trajectory, C2 as an on-trajectory honest replay with a shadow aggregate, and C3 as a separate eight-client sensitivity experiment. In the current implementation these are helper-level definitions, not an integrated experiment entry point; this methodology is not yet executed evidence. The proposed 55,000/5,000/10,000 data split is not implemented by the current loader, which uses torchvision's standard train and test datasets.

## 5. Experiments

Historical experiments use MNIST and three communication rounds with seeds 43–46 for the canonical four-seed analysis. New confirmatory runs reserve seeds 43–52 and must remain separate from historical outputs. No confirmatory claim should be based on the 2-client CPU smoke run.

## 6. Results

The canonical historical output files contain 96 evaluation records and 960 diagnostic records. The generated paired-statistics table has 12 comparisons with four seeds per row. However, the legacy Multi-Krum table does not encode `f_assumed` or effective `m`, and its default `m=n-f-2` means clean and attacked conditions may use different values. The reported Multi-Krum paired differences therefore confound attack condition with aggregator parameters and must not be interpreted as fixed-parameter attack effects. The four-seed p-values and intervals are exploratory; no confirmatory result is available.

## 7. Limitations

Evidence is limited to MNIST, a small four-seed historical set, full historical participation, three rounds, and limited attack families. Counterfactual replay is not integrated into the simulation, deterministic per-client streams are not used by local training, and complete current-source provenance is unavailable for historical runs. The evidence does not establish optimality, general robustness, privacy, security, statistical confirmation, or resistance to adaptive attacks.

## 8. Conclusion

SecureFLResearch is defensible as a reproducible comparative baseline and diagnostic platform. It is not defensible as a novel secure-Federated-Learning defense or a general Byzantine-robustness claim without additional implementation, experiments, and independent verification.

## References

Use `research/REFERENCES.bib` as the primary bibliography source.
