# SecureFLResearch

A reproducible simulation study of **Byzantine-robust aggregation in federated learning**. It compares FedAvg, Krum and Multi-Krum on MNIST under three model-poisoning attacks: update scaling, sign flipping and label flipping. The study comes with a provenance-checked experiment runner, a statistical analysis pipeline, a FastAPI backend and a research dashboard.

> **Scope.** This repository evaluates *established* aggregation rules under a frozen, pre-registered protocol. It does not propose a new defence. It is a simulation, not a deployment: there is no secure aggregation, no differential privacy and no formal guarantee.

| Document | Purpose |
|---|---|
| [`EXPERIMENTAL_PROTOCOL.md`](EXPERIMENTAL_PROTOCOL.md) | Protocol v2.0: hypotheses, design, metrics and statistics, all fixed before any run |
| [`RESULTS_ANALYSIS.md`](RESULTS_ANALYSIS.md) | Results of the protocol-v2 campaign, with tables, figures and tests |
| [`FINAL_RESEARCH_PAPER.md`](FINAL_RESEARCH_PAPER.md) | The paper |
| [`PROJECT_COMPLETION_AUDIT.md`](PROJECT_COMPLETION_AUDIT.md) | What was wrong in the published baseline and how each problem was handled |
| [`REPRODUCIBILITY_GUIDE.md`](REPRODUCIBILITY_GUIDE.md) | How to verify or reproduce every number |
| [`API_DOCUMENTATION.md`](API_DOCUMENTATION.md) | Backend endpoints |
| [`FINAL_TEST_REPORT.md`](FINAL_TEST_REPORT.md) | Test results for this release |
| [`CHANGELOG.md`](CHANGELOG.md) | Changes since the baseline |

---

## Study design in brief

| Item | Setting |
|---|---|
| Data | MNIST: 55,000 training images split among 10 clients (IID, or Dirichlet α = 0.5), a 5,000-image validation set and the 10,000-image test set |
| Model | Small CNN (two convolutional layers, two fully connected layers); SGD with learning rate 0.01, batch 64, 1 local epoch, **10 rounds** |
| Aggregators | FedAvg (weighted by sample count), Krum, Multi-Krum (m = 6). **f_assumed = 2 in every arm**, clean or attacked |
| Attacks | 2 of 10 clients are malicious. Attacks: scaling (update ×10), sign flip (update reversed, ×−1), label flip (class 1 → 7) |
| Seeds | 10 paired seeds per cell in the main IID experiments (E1–E4), 5 in non-IID (E5), 3 in E6–E7. Every aggregator sees the same partition, the same attackers and the same client randomness |
| Statistics | Exact paired sign-flip permutation tests, Holm-corrected over 12 confirmatory comparisons, bootstrap 95% CIs, Cohen's d_z |
| Further experiments | non-IID (E5), C1/C2 counterfactual pairs that measure each attacker's influence (E6), sensitivity to the malicious fraction and to m (E7), bitwise reproducibility re-runs |

There are 314 frozen configurations in `configs/protocol_v2/`, each listed with its SHA-256 hash. Results are in `results_v2/`, `results_v2_pairs/`, `results_v2_sensitivity/` and `results_v2_repro/`.

The runs in `results/` are the **historical** baseline experiments. They used 3 rounds and set f from the true number of attackers, so they are kept as evidence only and no claim rests on them. See `PROJECT_COMPLETION_AUDIT.md`, C-3.

---

## Quick start (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0+cu128 torchvision==0.26.0+cu128
pip install -r requirements.lock.protocol_v2.txt
pip install -e ".[dev,web,analysis]"

python -m securefl.cli download --config configs/mnist_iid.yaml    # MNIST into data/raw (checked against its byte hashes)
python scripts/create_source_manifest.py --verify                  # provenance gate must print "valid": true
python -m pytest -q
```

On a machine without CUDA, install the CPU builds of torch and torchvision instead and set `device: cpu`.

### Rebuild the analysis from the saved runs
```powershell
python scripts/analyze_protocol_v2.py
```
This writes tables to `reports/protocol_v2/` and figures, as PNG and PDF, to `reports/figures/protocol_v2/`.

### Run experiments
```powershell
python -m securefl.cli run --config configs/protocol_v2/main_iid/v2_iid_krum_scale_s43.yaml   # one run
python scripts/run_protocol_v2.py status                                                     # campaign progress
python scripts/run_protocol_v2.py run --workers 3                                            # all pending runs (resumable)
```
A run refuses to start in three cases:
- the source tree does not match `reports/SOURCE_REVISION_MANIFEST.json`;
- the MNIST bytes do not match `data/mnist_dataset_identity.json`;
- its output folder already exists.

Finished results are never overwritten. See `REPRODUCIBILITY_GUIDE.md`.

### Dashboard
```powershell
python -m uvicorn securefl.api:app --host 127.0.0.1 --port 8000      # terminal 1
cd frontend; npm ci; npm run dev -- --host 127.0.0.1                 # terminal 2 → http://127.0.0.1:5173
```
Copy `.env.example` to `.env` when a non-default frontend origin or API configuration is required. The example contains placeholders and no credentials.
The dashboard has nine pages:

| Page | Contents |
|---|---|
| Overview | Headline results |
| Architecture | Simulation pipeline and threat model |
| Configuration | Parameterised run builder |
| Simulation | Live log, plus round-by-round replay of client selection and update norms |
| Attacks | Attacked run compared with the matching clean run |
| Comparison | Statistical tables and small multiples |
| Results | Run explorer, file downloads, figure gallery |
| Provenance | Manifest and dataset checks, campaign log, reproducibility checks |
| Documentation | The project documents |

Every value on these pages comes from the API, which reads the saved results. Screenshots are in `reports/ui_screenshots/` (`bash scripts/capture_ui_screenshots.sh` regenerates them).

---

## Repository layout

```text
configs/protocol_v2/      Frozen protocol-v2 configs and their SHA-256 manifest
configs/*.yaml            Historical and example configurations
src/securefl/
  data/                   MNIST loading, byte-identity check, train/validation split, IID/Dirichlet partitions
  clients/                Local training (one RNG stream per client)
  server/                 Simulation loop, per-round diagnostics, run records
  aggregators/            FedAvg, Krum, Multi-Krum (with feasibility checks)
  attacks/                Scaling, sign flip, label flip, and further attacks
  evaluation/             Accuracy, macro-F1, loss, confusion matrix, targeted flip rate
  counterfactual*.py      C0–C3 counterfactual conditions and C1/C2 pair verification
  provenance.py           Source manifest (schema 2)
  api.py                  FastAPI research API
scripts/
  run_protocol_v2.py      Campaign generator and runner (resumable)
  analyze_protocol_v2.py  Statistics, tables and figures
  create_source_manifest.py
  capture_ui_screenshots.sh
frontend/                 React 19 + Vite dashboard
results/                  Historical baseline runs (kept unchanged)
results_v2*/              Protocol-v2 runs
reports/                  Analysis outputs, figures, audits and earlier reports
research/                 Literature review, references, protocol v1.1 (superseded)
tests/                    pytest suite
```

## Scientific safeguards built into the code

1. Clients train only on the 55k training portion. Model selection may use only the validation set; the test set is used for reporting only.
2. Arms are compared on the same partition, the same attacker identities and the same client random streams, so differences come from the aggregator.
3. Krum and Multi-Krum use a fixed `f_assumed` from the config. The true number of attackers is never passed to them.
4. Every run records hashes of its config, source revision, dataset, split, partition and execution id. Each round records Krum scores, client update norms, selections and the global-state hash.
5. Hypotheses and tests were fixed before data collection. The analysis reports every confirmatory comparison, significant or not.

## Limitations

The study uses one dataset, one small model, 10 clients and 10 rounds. Attackers are not adaptive and do not collude beyond using the same attack. Results may not carry over to larger models, cross-device settings or adaptive attacks. See `FINAL_RESEARCH_PAPER.md`, Limitations.

## License

The repository has no license file, so reuse needs the authors' permission. MNIST is not included here; it is downloaded from its original source.
