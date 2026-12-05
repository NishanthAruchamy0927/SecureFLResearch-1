# Secure Federated Learning Under Malicious Client Updates
## Experimental Evaluation of Krum and Multi-Krum on MNIST

**Status:** Research report draft — results and analysis verified; manuscript review pending  
**Project:** SecureFLResearch  
**Evaluation seeds:** 43, 44, 45, 46

---

## Abstract

Federated learning enables multiple clients to train a shared model without centrally collecting their local training data. However, malicious or compromised clients may submit manipulated model updates that degrade collaborative training. This study evaluates two distance-based Byzantine-robust aggregation methods, Krum and Multi-Krum, under clean training and three malicious-update conditions: sign-flip, update scaling, and label-flipping attacks.

Experiments were conducted on MNIST using ten clients, three communication rounds, and four random seeds. The verified analysis dataset contains 96 evaluation records and 960 client-level Krum diagnostic records. Both robust aggregators excluded the designated malicious clients in the inspected diagnostic runs. At the final communication round, Krum achieved a clean mean accuracy of 88.86% and Multi-Krum achieved 90.04%. The observed attack-minus-clean differences were generally small, although some round-specific differences were present.

The results are descriptive and exploratory. Four seeds provide limited statistical power, and the experiments do not establish robustness against arbitrary attacks, datasets, model architectures, or participation settings.

---

## 1. Introduction

Federated learning (FL) trains a shared model across distributed clients while keeping their local datasets at the clients. This setting reduces the need to centralize raw data, but the server must aggregate updates received from potentially unreliable participants.

A Byzantine client may submit updates designed to disrupt optimization. Robust aggregation methods attempt to reduce the influence of abnormal client updates. Krum selects an update using distances to other client updates, while Multi-Krum selects and combines multiple updates according to a related distance-based criterion.

This project studies the empirical behavior of Krum and Multi-Krum under a controlled MNIST configuration. The emphasis is on reproducible implementation, verified experiment outputs, client-selection diagnostics, and appropriately cautious statistical interpretation.

### Research questions

1. How do Krum and Multi-Krum perform over the tested communication rounds?
2. How do their evaluation metrics change under the tested malicious-update conditions?
3. Are designated malicious clients selected by the robust aggregators in the inspected diagnostic runs?
4. What limitations prevent these observations from supporting a broader robustness claim?

---

## 2. Experimental Setup

### 2.1 Dataset and clients

The experiments use MNIST through the project's torchvision dataset pipeline. The simulated federation contains ten clients with client identifiers 0–9.

The analyzed seeds are 43, 44, 45, and 46. Each configuration was evaluated over three communication rounds.

The dataset manifest records the source, file names, and byte sizes of the MNIST files. It does not contain content hashes for the raw dataset files; exact byte-level identity of the dataset is therefore not independently established by that manifest.

### 2.2 Aggregation methods

The evaluation compares:

- **Krum:** selects a client update based on its distances to other updates.
- **Multi-Krum:** selects multiple updates using the Krum-style scoring procedure and aggregates the selected updates.

The analysis focuses on the robust aggregation methods and their behavior under the tested conditions.

### 2.3 Attack conditions

Each aggregator was evaluated under a clean condition and three attack conditions:

- **Sign-flip:** malicious clients reverse the direction of their trained updates.
- **Scale:** malicious clients amplify their updates.
- **Label-flip:** malicious clients train with the configured label transformation.

The experiment configuration uses a malicious fraction of 0.20, corresponding to two malicious clients among ten clients. The malicious client identities are seed-dependent and were independently checked against the diagnostic records.

### 2.4 Training configuration

The recorded experiment configuration used:

| Parameter | Value |
|---|---:|
| Dataset | MNIST |
| Number of clients | 10 |
| Malicious fraction | 20% |
| Clients per round | 10 |
| Communication rounds | 3 |
| Local epochs | 1 |
| Local learning rate | 0.01 |
| Local batch size | 64 |
| Random seeds | 43, 44, 45, 46 |

All clients participate in each round in this configuration. These findings should not be assumed to hold under partial participation or different client populations.

---

## 3. Data Verification and Analysis Procedure

The canonical evaluation dataset is:

`reports/final_verified_metrics_4seeds.csv`

It contains 96 evaluation records covering four seeds, two aggregators, four conditions, and three rounds.

The canonical client-level diagnostic dataset is:

`reports/final_verified_krum_scores_4seeds.csv`

It contains 960 records across 96 diagnostic groups, with ten client records per group.

The consolidation and independent audit checked:

- expected configuration and round coverage;
- uniqueness of metric and client-score keys;
- complete client coverage and rank coverage;
- finite Krum scores;
- consistency of malicious-client labels with the expected seed-specific identities;
- consistency of selection flags and selected counts;
- absence of malicious-client selections in the consolidated diagnostic data;
- agreement between original experiment metrics and diagnostic-run metrics.

The original-versus-diagnostic comparison covered 96 evaluation comparisons and found exact agreement within the specified numerical tolerance.

The canonical files and figure outputs are recorded in SHA-256 manifests. These checks establish integrity of the analyzed files, but do not by themselves establish bitwise identity of historical model weights or the exact source revision used for every original run.

---

## 4. Results

### 4.1 Final-round performance

Values are mean ± sample standard deviation across the four seeds. Accuracy and Macro-F1 are reported as percentages.

| Aggregator | Condition | Accuracy (%) | Macro-F1 (%) |
|---|---|---:|---:|
| Krum | Clean | 88.86 ± 0.84 | 88.67 ± 0.90 |
| Krum | Sign-flip | 88.52 ± 0.69 | 88.33 ± 0.74 |
| Krum | Scale | 88.52 ± 0.69 | 88.33 ± 0.74 |
| Krum | Label-flip | 88.52 ± 0.69 | 88.33 ± 0.74 |
| Multi-Krum | Clean | 90.04 ± 0.34 | 89.89 ± 0.36 |
| Multi-Krum | Sign-flip | 90.13 ± 0.20 | 89.99 ± 0.22 |
| Multi-Krum | Scale | 90.13 ± 0.20 | 89.99 ± 0.22 |
| Multi-Krum | Label-flip | 90.13 ± 0.20 | 89.99 ± 0.22 |

Multi-Krum had higher final-round mean accuracy and Macro-F1 than Krum in this configuration. This is an empirical comparison for the tested setup, not a general ranking of the algorithms.

**Figure 1.** Training performance across communication rounds. Error bars show mean ± sample SD across four seeds. The attacked curve represents sign-flip; the other two attack conditions had identical evaluation metrics at the seed, aggregator, and round level.

File: `reports/figures/figure1_training_performance.pdf`

### 4.2 Paired attack effects

Attack effects were computed as the attacked metric minus the clean metric for the same seed, aggregator, and round. Differences are expressed in percentage points (pp).

| Aggregator | Round | Accuracy difference (pp) | Macro-F1 difference (pp) |
|---|---:|---:|---:|
| Krum | 1 | −1.015 ± 2.635 | −1.226 ± 2.864 |
| Krum | 2 | −0.098 ± 0.312 | −0.066 ± 0.252 |
| Krum | 3 | −0.338 ± 0.364 | −0.339 ± 0.368 |
| Multi-Krum | 1 | −0.330 ± 0.577 | −0.342 ± 0.688 |
| Multi-Krum | 2 | −0.795 ± 0.426 | −0.801 ± 0.428 |
| Multi-Krum | 3 | +0.090 ± 0.146 | +0.094 ± 0.142 |

Entries show mean paired difference ± sample SD across four seeds. All three attack conditions had identical seed-level evaluation metrics in the canonical dataset, so the paired results are identical across sign-flip, scale, and label-flip.

The largest consistent negative paired difference in this table occurs for Multi-Krum in round 2. The small positive round-3 Multi-Krum difference should not be interpreted as an attack improving the model.

**Figure 2.** Paired attack-minus-clean differences with 95% paired t-confidence intervals.

File: `reports/figures/figure2_paired_attack_effects.pdf`

### 4.3 Statistical inference

Paired t-confidence intervals were calculated using four seed-level paired observations and three degrees of freedom. An exact two-sided sign-flip permutation test was also used, with 16 possible sign assignments for four paired observations.

The exact permutation p-values were:

| Aggregator | Round | Accuracy p-value | Macro-F1 p-value |
|---|---:|---:|---:|
| Krum | 1 | 1.000 | 1.000 |
| Krum | 2 | 1.000 | 1.000 |
| Krum | 3 | 0.250 | 0.250 |
| Multi-Krum | 1 | 0.375 | 0.375 |
| Multi-Krum | 2 | 0.125 | 0.125 |
| Multi-Krum | 3 | 0.375 | 0.375 |

No exact permutation test reached the conventional 0.05 threshold. With only four seeds, the smallest attainable two-sided exact p-value is 0.125. The confidence intervals and p-values should therefore be interpreted as exploratory; the analysis is underpowered for strong inferential claims. The comparisons are also exploratory and were not adjusted for multiple testing.

---

## 5. Krum Diagnostic Findings

The consolidated diagnostic data contain 960 client-level records across 96 groups. Each group includes ten clients, with verified score ranks from 1 to 10.

Across the inspected attacked diagnostic groups:

- designated malicious clients were never selected;
- malicious clients consistently occupied ranks 9 or 10;
- the selected client sets were identical across the three attack conditions within corresponding seed, aggregator, and round configurations;
- benign-client score and rank patterns were unchanged across the three attack conditions in the verified comparisons.

For the representative sign-flip condition used in Figure 3, each aggregator contributes 24 malicious-client records and 96 benign-client records: four seeds × three rounds × two malicious clients, and four seeds × three rounds × eight benign clients.

**Figure 3.** Malicious-client selection frequency and Krum score-rank distributions for the representative attack condition.

File: `reports/figures/figure3_krum_diagnostics.pdf`

These diagnostics support the conclusion that the implemented robust aggregators excluded the designated malicious updates in the tested configuration. They do not establish resistance to all Byzantine strategies.

---

## 6. Discussion

The experiments show that both Krum and Multi-Krum achieved progressively higher evaluation performance over the three communication rounds. Multi-Krum had higher final-round mean performance than Krum in the analyzed runs.

The diagnostic results provide direct evidence that malicious clients were not selected in the inspected runs. However, exclusion of malicious clients does not necessarily imply identical benign-client aggregation or identical global model trajectories. In particular, Multi-Krum selected a different number of updates in clean and attacked configurations in the inspected experiments, which may affect the aggregate even when malicious clients are excluded.

The identical evaluation metrics across the three attack conditions are an important empirical property of this experiment set. They should not be treated as evidence that the attack implementations are generally equivalent. The observed equality is tied to the tested random seeds, selection behavior, and training configuration.

---

## 7. Limitations

The following limitations apply:

1. **Small seed count:** Four seeds provide limited statistical power and do not characterize the full distribution of outcomes.
2. **Limited training horizon:** The experiments cover three communication rounds.
3. **Single dataset:** Only MNIST was evaluated in this analysis.
4. **Fixed federation:** Ten clients and full participation were used.
5. **Limited attack family:** The tested attacks do not represent every possible Byzantine or adaptive attack.
6. **Historical provenance:** The project does not contain a Git commit identifying the exact historical source revision for all original runs.
7. **Dataset integrity:** The dataset manifest records file names and sizes but not raw dataset content hashes.
8. **No universal guarantee:** Empirical exclusion of malicious clients in these runs is not a formal proof of Byzantine robustness.

Future work should increase the number of independent seeds, evaluate additional datasets and models, vary client participation and malicious fractions, test adaptive attacks, and preserve source revision and dataset-content provenance for each experiment.

---

## 8. Reproducibility Artifacts

The following artifacts support the analysis:

| Artifact | Purpose |
|---|---|
| `reports/final_verified_metrics_4seeds.csv` | Canonical evaluation metrics |
| `reports/final_verified_krum_scores_4seeds.csv` | Canonical client-level diagnostic scores |
| `reports/final_verified_dataset_manifest.json` | Consolidation provenance and validation record |
| `reports/figures/figure_manifest.json` | Figure input/output hashes and environment |
| `scripts/create_final_research_figures.py` | Figure-generation script |
| `reports/figures/figure1_training_performance.pdf` | Training-performance figure |
| `reports/figures/figure2_paired_attack_effects.pdf` | Paired attack-effect figure |
| `reports/figures/figure3_krum_diagnostics.pdf` | Client-selection diagnostic figure |

The figure outputs passed independent file-existence, size, hash, and format checks.

---

## 9. Conclusion

In the evaluated MNIST federated-learning configuration, Krum and Multi-Krum excluded the designated malicious clients in the inspected diagnostic runs and maintained strong final-round performance. Multi-Krum achieved higher final-round mean accuracy and Macro-F1 than Krum in this experiment set.

The observed attack-related metric differences were generally modest, but the four-seed analysis is exploratory and does not establish statistical significance or broad robustness. The findings are best understood as a reproducible empirical study of a specific implementation and configuration, with clearly documented evidence and limitations.

---

## Draft status

This document is a structured research report draft. Before submission or publication, review the algorithm descriptions against the implementation, add relevant literature and formal citations, inspect all figure captions and formatting, and verify the final claims against the canonical artifacts.
