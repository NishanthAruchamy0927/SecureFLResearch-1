# Original project: architecture report (Stage 0, read-only inspection)

Inspected 2026-12-17. Project: `D:\SecureFLResearch-main`, branch `completion/research-release`,
HEAD `2ec1c713f784ee848fd23cfa7819625c3908165e`. Nothing in it was modified.

## Purpose
Reproducible simulation of Byzantine-robust aggregation (FedAvg, Krum, Multi-Krum) on **MNIST**
under model-poisoning attacks (release 1.0, 2026-12-09). Not a healthcare project.

## Stack
| Layer | Technology | Defined in |
|---|---|---|
| Core | Python 3.12.13 venv; torch, torchvision, numpy, scipy, scikit-learn, pandas, PyYAML, tqdm | `pyproject.toml`, `requirements*.txt` |
| Backend | FastAPI + uvicorn + pydantic | `src/securefl/api.py` |
| Frontend | React 19.3, Vite 8.4, TypeScript, Recharts, lucide-react | `frontend/package.json` |
| Tooling | pytest (385 tests pass), ruff, GitHub Actions | `.github/workflows/ci.yml` |

## Entry points
- CLI `python -m securefl.cli` / `securefl` (`download`, `run`, `reconcile-pair`).
- API `securefl.api:app` on port 8000 (read routes `GET /api/*`; state-changing `POST /api/runs`,
  `/api/runs/custom`, `/api/runs/{id}/cancel`, which write to `results_api/`).
- Dashboard `frontend/` on port 5173, proxies `/api` to 8000.
- 22 scripts in `scripts/` (campaign runner, analysis, verification, manifests, paper build).

## Algorithms and modules
- Aggregators (`aggregators/aggregation.py`): `fedavg`, `krum` / Multi-Krum, `krum_scores`,
  `check_krum_feasibility` (n > 2f + 2; 1 ≤ m ≤ n − f − 2).
- Local training (`clients/train.py`): SGD with optional FedProx term; models `MNISTCNN`, `CIFAR10CNN`.
- Attacks (`attacks/attacks.py`): scaling, sign flip, label flip (1→7) used in the study; scaled
  sign flip, ALIE and IPM also implemented.
- Simulation (`server/simulation.py`): `run_experiment(cfg)`; refuses to run if the provenance gate
  or dataset identity fails or the output folder exists. Krum receives only `f_assumed`.
- Evaluation (`evaluation/metrics.py`): accuracy, macro-F1, loss, confusion, targeted flip rate,
  source-class recall.
- Counterfactuals (`counterfactual.py`, `counterfactual_pair.py`); config validation
  (`validation.py`); provenance (`provenance.py`).

## Data and results
- MNIST in `data/raw/MNIST/raw` (git-ignored, about 66 MB); CIFAR-10 config only, no data.
- 314 frozen protocol-v2 configs in `configs/protocol_v2/` with a SHA-256 manifest.
- Run records `results_v2*/<run>/`: `config.json`, `summary.json`, `metrics.csv`,
  `round_diagnostics.jsonl`, `run_status.json`.
- Release tables at the root: `FINAL_RESULTS.csv`, `AGGREGATOR_COMPARISON.csv`,
  `ATTACK_ANALYSIS.csv`, `CLIENT_SELECTION_ANALYSIS.csv`; analysis in `reports/protocol_v2/`.

## Integration risks
| Risk | Mitigation |
|---|---|
| Provenance gate fails on any new source-type file inside the repo | Extension lives in a sibling folder |
| `POST /api/runs*` writes `results_api/` into the repo | Experiment execution not enabled; separate decision |
| Ports 8000 / 5173 in use | Extension uses 8100 / 5174 |
| Installing into the original `.venv` | Separate venv |
| Importing `securefl` may import torch | Import only `provenance`, `validation`; check in Stage 2 |
| Run summaries hold absolute paths from another folder (`D:\SecureFLResearch-exp`) | Resolve files relative to the project root |
| Presenting MNIST results as healthcare results | Agent states the real dataset; see SAFETY_AND_SCOPE.md |

## Safe read-only integration points
Release CSVs, `reports/protocol_v2/*.csv`, per-run records, `configs/protocol_v2/manifest.json`,
project Markdown docs, `securefl.provenance.verify_source_manifest`,
`securefl.validation.validate_config`, and the original API's `GET` routes.
