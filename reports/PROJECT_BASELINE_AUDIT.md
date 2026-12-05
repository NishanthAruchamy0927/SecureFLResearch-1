# SecureFLResearch Project Baseline Audit

**Audit date:** 2026-12-04  
**Original root:** `D:\SecureFLResearch_recovered_20261128`  
**Approved working copy:** `D:\SecureFLResearch_v2`  
**Audit mode:** Read-only inspection of the original; working copy created after approval.

## Executive baseline

SecureFLResearch is a Python federated-learning baseline laboratory rather than a complete research platform or publication-ready novel-study repository. The implementation contains FedAvg, FedProx-compatible local training, Krum, Multi-Krum, MNIST/CIFAR loading, IID and Dirichlet partitions, and three update/label attacks. A substantial 4-seed MNIST robustness analysis, diagnostic artifacts, figures, and a draft report also exist.

Estimated baseline completion: **64%**.

## Existing functionality

### Source package

- `src/securefl/aggregators/aggregation.py`: FedAvg, Krum, and Multi-Krum implementations; FedAvg weight validation and Krum feasibility checks.
- `src/securefl/clients/train.py`: local SGD training and FedProx proximal objective.
- `src/securefl/clients/models.py`: MNIST CNN and CIFAR-10 CNN.
- `src/securefl/data/datasets.py`: MNIST/CIFAR-10 loading and file-manifest generation.
- `src/securefl/data/partition.py`: IID and Dirichlet partitions.
- `src/securefl/attacks/attacks.py`: label flip, update scaling, sign flip, malicious-client sampling.
- `src/securefl/evaluation/metrics.py`: accuracy and macro-F1.
- `src/securefl/server/simulation.py`: experiment loop, participant selection, attack dispatch, aggregation, output persistence.
- `src/securefl/cli.py`: download and run commands.

### Configurations and experiments

- 64 YAML configurations are present.
- 63 experiment result directories are present, excluding the `.gitkeep` placeholder.
- Historical outputs cover FedAvg, FedProx, Krum, and Multi-Krum under clean and attacked MNIST conditions.
- The canonical revised analysis contains 96 metric records and 960 Krum diagnostic records across seeds 43–46.

### Tests

Six test modules cover partitioning, attacks, aggregation, FedAvg weight validation, Krum feasibility, and simulation integration. The pytest cache from the original workspace had 171 node IDs and no `lastfailed` cache. Cache contents are not current execution evidence.

### Reports and figures

- `reports/SecureFLResearch_Final_Report.md`: structured draft report.
- Three PNG/PDF figure pairs in `reports/figures/`.
- `reports/figure_manifest.json`: input/output SHA-256 manifest.
- Canonical metrics and diagnostic CSVs.
- Final-verified dataset manifest.

## Completed work

- Core baseline implementation.
- FedAvg, Krum, and Multi-Krum source implementations.
- FedAvg and Krum input/feasibility corrections.
- Label-flip, scaling, and sign-flip utilities.
- MNIST experiment outputs and analysis.
- Canonical 4-seed Krum/Multi-Krum verification dataset.
- Three publication-oriented figures.
- Draft research report.
- Synthetic, no-download simulation integration tests.

## Incomplete work

- No literature review, bibliography, formal novelty assessment, or final citations.
- No independent clean rerun of the revised experiment protocol.
- No lockfile or exact dependency environment file.
- Dataset manifest lacks raw MNIST content hashes.
- Historical source revision provenance is incomplete.
- The 5-seed and 4-seed analysis sets are mixed in historical reporting and must be distinguished.
- No functional web UI or REST API.
- No CI workflow was found.
- No final manuscript PDF or publication submission package.
- No final complete ZIP or ZIP verification report.

## Technical debt and correctness risks

- `run_experiment` does not currently expose counterfactual replay or identity-attack tests.
- ALIE and IPM attacks are not implemented.
- Assumed Byzantine counts and actual malicious participants are not always represented independently in the metadata.
- DataLoader and model randomness are controlled only within the existing seed setup; independent reproducibility needs a clean rerun.
- Dirichlet partitioning has balancing behavior that should be treated as a specific partition implementation, not a universal non-IID benchmark.
- The Krum implementation uses the participating malicious count as `f`; this is a run-level design choice that should remain clearly documented.
- FedProx support is limited to the local proximal objective; the complete protocol metadata and UI are absent.
- CIFAR-10 support is configured but lacks a verified canonical experiment set.

## Research limitations

- The canonical report uses only MNIST.
- It uses 10 clients, full participation, 3 rounds, 1 local epoch, and 4 seeds.
- Four seeds provide limited statistical power.
- No exact permutation test reached 0.05 in the canonical analysis.
- The report does not establish resistance to arbitrary attacks or formal Byzantine guarantees.
- Scale and label-flip historical/evaluation behavior must not be assumed independent of the inspected code and implementation bugs.

## Reproducibility problems

- `pyproject.toml` and `requirements.txt` use lower-bound versions rather than exact locks.
- Raw dataset files exist locally, but the manifest records names and sizes, not SHA-256 content hashes.
- The original workspace has no Git repository, according to the inspected session context, so commit provenance cannot be recovered for all historical runs.
- Figure outputs have hashes and inputs, but not a complete independent archive verification.
- No fresh current test output exists in the audit evidence.

## UI status

No frontend, backend API, HTML application, React project, or functioning GUI exists in the project source. The existing Matplotlib and static report artifacts are plots/documents, not a user interface.

## Release status

No final project ZIP exists. No `SHA256SUMS.txt`, `RELEASE_NOTES.md`, or final ZIP verification report exists.

## Working-copy baseline

- Original and working copy must remain independently identifiable.
- Virtual environments and Python caches were excluded from the first working-copy creation to avoid copying derived cache files.
- Historical experiment results and source files were intended to be copied unchanged.
- The original project was not modified during the audit or working-copy creation.
