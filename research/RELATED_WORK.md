# Related Work

| Area | Work | Official identifier | Status | Relevance |
|---|---|---|---|---|
| Federated optimization | McMahan et al., Communication-Efficient Learning of Deep Networks from Decentralized Data | arXiv:1602.05629 | AISTATS 2017 | FedAvg baseline; sample-count weighted aggregation |
| Heterogeneous federated optimization | Li et al., Federated Optimization in Heterogeneous Networks | arXiv:1812.06127 | MLSys 2020 | FedProx baseline and heterogeneity framing |
| Distance-based robustness | Blanchard et al., Byzantine-Tolerant Machine Learning | arXiv:1703.02757 | NeurIPS 2017 | Krum and Multi-Krum primary background |
| Coordinate-wise robustness | Yin et al., Byzantine-Robust Distributed Learning | arXiv:1803.01498 | ICML 2018 | Median/trimmed mean methods absent from current implementation |
| ALIE attack | Baruch, Baruch, Goldberg, A Little Is Enough | arXiv:1902.06156 | 2019 preprint | Proposed ALIE implementation and testing target |
| IPM attack | Xie, Koyejo, Gupta, Fall of Empires | arXiv:1903.03936 | 2019 arXiv record; venue status unverified here | IPM-style implementation; paper-equivalence still requires review |
| Multi-Krum family | El Mhamdi, Guerraoui, Rouault, The Hidden Vulnerability of Distributed Learning in Byzantium | arXiv:1802.07927 | 2018 preprint | Bulyan context; method not currently implemented |
| Federated survey | Kairouz et al., Advances and Open Problems in Federated Learning | arXiv:1912.04977 | Foundations and Trends 2021 | Overall FL, heterogeneity, privacy, and reproducibility framing |
| Attack literature | Fang et al., Local Model Poisoning Attacks to Byzantine-Robust Federated Learning | USENIX Security 2020 | Peer-reviewed | Local model-poisoning threat model |

## Relationship to the current project

The source currently contains FedAvg, FedProx local training, Krum, and Multi-Krum, plus targeted label flipping, historical sign flip, fixed scaling, scaled sign flip, identity, ALIE-style, and IPM-style update transformations. The ALIE/IPM paths are wired into the simulation loop, but their research fidelity is not established by utility-level tests alone: attacker knowledge, formulas, and behavior need a source-grounded review and controlled integration tests. They must not be presented as validated reproductions of the papers yet.

The counterfactual module contains C2 replay/shadow-aggregate helpers, deterministic NumPy stream construction, state hashing, and C3 client-ID selection. These helpers are not called by the main simulation loop; C0-C3 is therefore not an executed or end-to-end validated experiment design.

The current four-seed MNIST evidence supports only a limited, descriptive historical characterization. In particular, legacy Multi-Krum configurations leave `m` unset and let it default to `n-f-2`; with the legacy run-level `f`, clean and attacked conditions can use different effective parameters. Those pairs are not attack-only comparisons under a fixed Multi-Krum configuration. Coordinate-wise median, trimmed mean, and Bulyan remain absent as executable baselines.
