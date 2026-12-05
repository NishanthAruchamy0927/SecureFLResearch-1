# SecureFLResearch

A reproducible baseline laboratory for cross-silo / federated-learning robustness research.
This repository deliberately starts with established baselines. It does **not** claim a novel
defense or implement a final proposed research contribution.

## Included

- Automatic MNIST and CIFAR-10 acquisition through `torchvision`
- IID and Dirichlet label-skew client partitions
- FedAvg, FedProx, Krum and Multi-Krum aggregation
- Label-flipping, scaling, sign-flipping, scaled-sign-flip, identity, ALIE, and IPM attack utilities
- Explicit C0-C3 simulation conditions, deterministic client training streams, and shadow-aggregate diagnostics
- FastAPI backend and React/Vite research dashboard
- Seed-controlled simulations, YAML experiment configuration, CSV/JSON/JSONL results
- Unit tests for partitioning, aggregation and attacks
- Optional FEMNIST acquisition notes (download/conversion is kept separate because
  FEMNIST distributions vary by source and representation)

## Requirements

- Python 3.10 or 3.11 recommended
- CPU works for smoke tests; CUDA is optional
- Internet access on first run to download datasets

## Windows PowerShell setup

```powershell
cd D:\SecureFLResearch_v2
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev,web]"
```

If Python 3.11 is not installed, use `py -0p` to inspect installed versions and create
the environment with an available supported Python version.

## Download and verify data

```powershell
python -m securefl.cli download --config configs/mnist_iid.yaml
python -m securefl.cli download --config configs/cifar10_dirichlet.yaml
```

Datasets are stored under `data/raw/` by default. They are not included in the source ZIP.
The downloader writes `data/manifest.json` with dataset, source, timestamp and basic
file metadata. `torchvision` performs its own download/extraction checks.

## Run a baseline experiment

```powershell
python -m securefl.cli run --config configs/mnist_iid.yaml
```

For a quick CPU smoke test, edit the YAML to use fewer clients, fewer rounds and one local
epoch. Results are written to `results/<run_name>/metrics.csv` and `summary.json`.
Every run uses a new output directory; an existing run directory is rejected rather than overwritten.

## Counterfactual runs

The optional top-level `counterfactual.condition` selects one protocol condition (`C0`, `C1`,
`C2`, or `C3`). Conditions run separately; the simulator does not launch multiple conditions
automatically. C0-C2 require 10 configured clients and full participation. C3 requires 10
configured clients, exactly two designated identities, and `clients_per_round: 8`; it removes
the designated identities and trains only the remaining eight honest clients.

Example configuration fragment for a C2 scaled-sign-flip shadow replay:

```yaml
counterfactual:
  condition: C2
attack:
  type: scaled_sign_flip
  malicious_fraction: 0.2
  scale_factor: 10.0
federation:
  clients_per_round: 10
  f_assumed: 2
```

The complete configuration still needs the ordinary run, data, model, training, and federation
fields. C0 instead requires `attack.type: none` and `malicious_fraction: 0.0`. C1/C2 require
a non-`none` attack that designates exactly two clients, and an explicit `f_assumed`. C3 requires a configured non-`none`
attack only to designate the two identities to remove; it does not apply the attack to retained
clients. Krum-based C3 runs require `f_assumed: 0` or omit it.

For these explicit conditions, local training uses a SHA-256-derived seed for each
`(run seed, round, client ID)` and isolates Python, NumPy, and PyTorch random state. The same
client/round stream is reused for C2 honest replay, enabling matched DataLoader shuffle order.
This does not make attacked and honest examples or global trajectories identical. CPU tests
verify deterministic replay; CUDA kernels and external RNG sources are not certified.

Each run writes `run_status.json`. Explicit C0-C3 runs also write `counterfactual.jsonl` with
client/update/global/shadow hashes, stream IDs and seeds, condition metadata, and failure
records. The protocol is still a draft, and no full MNIST C0-C3 experiment has been run.

## Run tests

```powershell
pytest -q
```

## Start the research dashboard

```powershell
# Terminal 1: backend
cd D:\SecureFLResearch_v2
.\.venv\Scripts\Activate.ps1
python -m uvicorn securefl.api:app --host 127.0.0.1 --port 8000

# Terminal 2: frontend
cd D:\SecureFLResearch_v2\frontend
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. The API is available at `http://127.0.0.1:8000/docs`.

The dashboard displays real historical experiment summaries, configuration files, result history, exports, analytics, client/malicious/selected status, and run controls. It does not fabricate metrics.

## Run reproducibility checks

```powershell
pytest -q
python scripts\create_source_manifest.py
python scripts\run_verified_statistical_analysis.py
npm --prefix frontend run build
```

The latest verified Python suite result is recorded in `reports/TESTING_AND_REPRODUCIBILITY.md`.

## Project layout

```text
configs/                  Reproducible YAML experiment configurations
data/                     Downloaded datasets and manifests (git-ignored)
src/securefl/
  data/                   Dataset loading and client partitioning
  clients/                Local training
  server/                 Federated simulation loop
  aggregators/            FedAvg, FedProx-compatible updates, Krum
  attacks/                Attack transformations
  evaluation/             Metrics
  cli.py                  Download/run commands
  api.py                  FastAPI research API
  counterfactual.py       C0-C3 replay, deterministic stream, and hashing helpers
  validation.py           Configuration validation
frontend/                 React/Vite research dashboard
research/                 Literature, protocol, and novelty documents
experiments/              Experiment notes and entry points
reports/                  Generated reports
results/                  Generated metrics (git-ignored)
tests/                    Unit tests
```

## Important scientific safeguards

1. Keep a clean test set separate from all client training data.
2. Report seeds, partition concentration (`alpha`), malicious fraction and attacker strategy.
3. Do not compare algorithms using different client partitions or attack realizations.
4. Krum's standard assumptions include a bound on the number of Byzantine clients; configure
   `f` consistently with the experiment and ensure the number of clients is sufficient.
5. This starter simulator is a research baseline, not a production secure-FL deployment.
   It does not yet provide cryptographic secure aggregation, differential privacy, or
   formal security proofs.
6. FEMNIST should be evaluated with writer-level grouping; do not randomly mix writers
   and then describe the result as a natural federated partition.
7. Common random numbers in C0-C2 currently mean matching per-client/round random streams
   and DataLoader ordering, not identical trajectories. Full research datasets, GPU execution,
   and external RNG sources still require validation.

## Next research milestone

After baseline validation, reconstruct and faithfully implement the selected closest published
defenses, then freeze the threat model and contribution before adding a proposed algorithm.
