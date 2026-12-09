# System Architecture — SecureFLResearch

This document describes how the code is organised and how data moves through it. For the experimental design see `METHODOLOGY.md` and `EXPERIMENTAL_PROTOCOL.md`; for endpoints see `API_DOCUMENTATION.md`.

## 1. Overview

SecureFLResearch is a single-process federated-learning **simulation**. One Python process plays the server and all ten clients; there is no network transport, no secure aggregation and no differential privacy. Around the simulator sit three layers: provenance gates that a run must pass before it starts, an analysis and verification pipeline that turns saved runs into statistics, and a read-mostly FastAPI service with a React dashboard.

```text
 configs/protocol_v2/*.yaml ──► validation.py ──► server/simulation.py ──► results_v2*/<run>/
   (SHA-256 manifest)            (schema, f, m,      │  round loop                config.json
                                  feasibility)       │                            summary.json
 data/raw/MNIST ──► data/datasets.py (byte identity) │                            metrics.csv
                    data/splits.py  (55k/5k/10k)     │                            round_diagnostics.jsonl
                    data/partition.py (IID/Dirichlet)│                            run_status.json
 provenance.py (source manifest gate) ───────────────┘                            counterfactual.jsonl (pairs)
                                                                                        │
            scripts/analyze_protocol_v2.py ◄────────────────────────────────────────────┤
              → reports/protocol_v2/*.csv, reports/figures/protocol_v2/*.png|pdf        │
            scripts/verify_final_results.py ◄───────────────────────────────────────────┘
              → reports/FINAL_INDEPENDENT_VERIFICATION.json, FINAL_RESULTS.csv, …
                                   │
            src/securefl/api.py (FastAPI) ──► frontend/ (React 19 + Vite + Recharts)
```

## 2. Package layout (`src/securefl`)

| Module | Responsibility |
|---|---|
| `data/datasets.py` | Loads MNIST (and CIFAR-10 for examples) from local files; verifies the eight MNIST artefacts against `data/mnist_dataset_identity.json` and refuses to run on a mismatch; materialises the normalised tensors in memory. |
| `data/splits.py` | Deterministic hold-out of 5,000 validation images from the official training file (`numpy.random.default_rng(0)`), leaving a 55,000-image training pool; the split is fingerprinted. |
| `data/partition.py` | IID shard partition and Dirichlet label-skew partition (α, minimum samples per client), both seeded by the run seed and hashed. |
| `clients/models.py` | `MNISTCNN` (2 conv + 2 FC layers) and a CIFAR-10 CNN. |
| `clients/train.py` | Local SGD (optionally FedProx's proximal term) with an isolated per-client, per-round random stream. |
| `attacks/attacks.py` | Model-update attacks (scale, sign flip, scaled sign flip, identity, ALIE, IPM) and the client-local `LabelFlippedDataset` view. |
| `aggregators/aggregation.py` | Sample-weighted FedAvg with weight validation; Krum scores; Krum/Multi-Krum selection with `check_krum_feasibility` (`n > 2f + 2`, `1 ≤ m ≤ n − f − 2`), never clamping parameters. |
| `evaluation/metrics.py` | Accuracy, macro-F1, loss, confusion matrix, targeted flip rate and source-class recall. |
| `server/simulation.py` | `run_experiment`: gates, round loop, attack application, aggregation, evaluation, and all run records (summary, metrics, per-round diagnostics, global-state hash chain). |
| `counterfactual.py`, `counterfactual_pair.py` | C0–C3 counterfactual conditions; C1/C2 pair validation, execution, artefact validation and reconciliation. |
| `validation.py` | Configuration schema validation, including explicit `federation.f_assumed`. |
| `provenance.py` | Source-revision manifest (schema 2: CRLF normalised to LF), verification used as a start-up gate. |
| `cli.py` | `securefl download | run | validate-pair | run-pair | reconcile-pair`. |
| `api.py` | FastAPI service: experiments, per-round diagnostics, clients, analysis tables, figures, provenance, reports, and a guarded run launcher. |

## 3. One round of the simulation

For round *t* with global state *w*~t~:

1. **Participants.** All ten clients (full participation). The malicious set is fixed for the run from the seed.
2. **Local training.** Each client trains one epoch from *w*~t~ on its shard, using the random stream SHA-256(seed:"local_training":t:client). A label-flipping client trains on a `LabelFlippedDataset` view of its own shard; the underlying data and the test set are never modified.
3. **Attack.** A scaling or sign-flipping client replaces its honest model *w*~i~ with *w*~t~ + λΔ~i~ or *w*~t~ − Δ~i~. Honest norms and submitted norms are both recorded.
4. **Aggregation.** FedAvg weights submitted models by sample counts. Krum/Multi-Krum score the flattened updates, translate positions into client IDs and average the selected models uniformly. Scores and selections are recorded.
5. **Evaluation.** Test and validation accuracy, macro-F1, loss and the confusion matrix.
6. **Records.** One row in `metrics.csv`; one JSON line in `round_diagnostics.jsonl` with participants, malicious participants, selections, Krum scores, weights, per-client loss and update norms, and the SHA-256 of the global state before and after aggregation.

## 4. Integrity gates (fail closed)

| Gate | Where | Failure |
|---|---|---|
| Source manifest | `provenance.verify_source_manifest`, called by `run_experiment` | run refuses to start if any in-scope file is changed, missing or unmanifested |
| Dataset identity | `datasets.verify_dataset_identity` | run refuses to start on any byte difference |
| Configuration | `validation.validate_config` | invalid schema, missing `f_assumed` for pairs, bad types |
| Feasibility | `check_krum_feasibility` | `KrumFeasibilityError`; no clamping, no fallback |
| Output | `run_experiment` | refuses to write into an existing run directory |
| Pair binding | `counterfactual_pair` | C1/C2 artefacts must share an execution ID, hashes and trajectories |

## 5. Analysis and verification

- `scripts/analyze_protocol_v2.py` reads every protocol-v2 run and writes descriptive tables, the confirmatory and exploratory tests, attack impact, selection summaries, pair summaries, the reproducibility check and Figures 1–9.
- `scripts/verify_final_results.py` re-derives the headline numbers **from raw run directories**, without reading the analysis outputs for its values, and then compares them with the analysis tables (15 checks; see `FINAL_VERIFICATION_REPORT.md`). It also writes the release tables `FINAL_RESULTS.csv`, `AGGREGATOR_COMPARISON.csv`, `ATTACK_ANALYSIS.csv` and `CLIENT_SELECTION_ANALYSIS.csv`.
- `scripts/build_paper.py` builds the paper's DOCX, HTML and PDF from `FINAL_RESEARCH_PAPER.md`.

## 6. API and dashboard

The FastAPI service (`uvicorn securefl.api:app`) reads saved artefacts; it never edits results. The only write path is the run launcher, which starts the same gated `securefl.cli run` subprocess, one run at a time. `POST /api/runs` executes a saved configuration into its configured output directory and refuses a directory that already exists; `POST /api/runs/custom` builds a configuration from validated parameters and writes to `results_api/`, where runs are labelled `interactive` so they are never mixed with protocol evidence.

The React dashboard (`frontend/`, React 19, Vite 8, Recharts 3) has twelve pages:

| Section | Page | Data source |
|---|---|---|
| Research | Overview | `/api/overview`, `/api/analysis` |
| Research | Research objectives | `confirmatory_tests` (verdicts recomputed in the browser) |
| Research | System architecture | static description of this document's pipeline |
| Experiments | Experiment configuration | `/api/configs`, `/api/algorithms`, `POST /api/runs/custom` |
| Experiments | Federated simulation | `/api/runs`, `/api/runs/{id}/log`, `/api/experiments/{name}/rounds` |
| Experiments | Attack simulation | `/api/algorithms`, `/api/experiments/{name}/rounds` |
| Analysis | Aggregation comparison | `/api/analysis`, `/api/analysis/rounds` |
| Analysis | Client analysis | `/api/experiments/{name}/rounds`, `selection_summary` |
| Analysis | Performance dashboard | `cell_summary`, `reproducibility_check`, `/api/campaign` |
| Analysis | Results & statistics | `/api/experiments`, `/api/analysis`, `/api/figures/*` |
| Analysis | Provenance | `/api/provenance`, `/api/system`, `/api/campaign` |
| Reference | Documentation | `/api/reports`, `/api/reports/{id}` |

Every page has loading, error and empty states and a per-page error boundary. No page contains hard-coded result values.

## 7. Output roots

| Root | Contents | Status |
|---|---|---|
| `results_v2/` | E1–E5 (180 runs) | protocol-v2 evidence |
| `results_v2_pairs/` | E6, 27 pairs (54 runs) + `manifests/` | protocol-v2 evidence |
| `results_v2_sensitivity/` | E7a/E7b (78 runs) | protocol-v2 evidence |
| `results_v2_repro/` | 2 bitwise re-executions | protocol-v2 evidence |
| `results_api/` | runs launched from the dashboard | `interactive`, never pooled |
| `results_pilot_mk_m6/` | 8-run Multi-Krum m = 6 pilot (3 rounds, CPU) | pilot, not pooled |
| `results/`, `results_pilot/`, `results_smoke/`, `results_diagnostic_*` | historical baseline and diagnostics | historical, unchanged |
