# Installation — SecureFLResearch

Tested on Windows 11 with Python 3.12.13, Node.js 25.9.0 and npm 11.12.1. Linux and macOS should work with the usual path changes, but only Windows was used for the reported runs.

## 1. Requirements

| Component | Version used | Needed for |
|---|---|---|
| Python | 3.12 (≥ 3.10 supported by `pyproject.toml`) | everything |
| PyTorch / torchvision | 2.11.0+cu128 / 0.26.0+cu128 | training (CPU builds work, but are not bit-identical to the GPU results) |
| NVIDIA GPU + driver | RTX 5050 Laptop, driver 592.27 | bitwise reproduction of the reported runs |
| Node.js / npm | 25.9.0 / 11.12.1 | the dashboard only |
| Microsoft Edge or Chrome | any recent | building the paper PDF only |

## 2. Python environment (PowerShell)

```powershell
git clone <repository URL> SecureFLResearch
cd SecureFLResearch
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
# GPU (as used for the reported runs):
pip install --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0+cu128 torchvision==0.26.0+cu128
# or CPU only:
# pip install torch==2.11.0 torchvision==0.26.0
pip install -r requirements.lock.protocol_v2.txt
pip install -e ".[dev,web,analysis]"
```

`requirements.lock.protocol_v2.txt` is the environment the protocol-v2 runs used. `requirements.lock.txt` is the older baseline lock (torch 2.15.0) and is kept only for the record.

## 3. Dataset

```powershell
python -m securefl.cli download --config configs/mnist_iid.yaml
```

MNIST is placed under `data/raw/` and is **not** committed. Every run checks the eight files against `data/mnist_dataset_identity.json` and refuses to start on a mismatch. The expected hashes are also in `reports/DATASET_SHA256SUMS.txt`.

## 4. Check the installation

```powershell
python scripts/create_source_manifest.py --verify    # must print "valid": true
python -m pytest -q                                  # 385 tests at release 1.0
python scripts/verify_final_results.py               # 15/15 checks against the saved runs
```

If the manifest check fails after you edit a tracked file, that is the provenance gate working; see `REPRODUCIBILITY.md` §3.

## 5. Dashboard

```powershell
python -m uvicorn securefl.api:app --host 127.0.0.1 --port 8000     # terminal 1
cd frontend
npm ci
npm run dev -- --host 127.0.0.1                                     # terminal 2 → http://127.0.0.1:5173
```

`npm run build` produces a static build in `frontend/dist/`; `npm run typecheck` runs the TypeScript checker. Copy `.env.example` to `.env` only if you need a non-default API origin; it contains placeholders, no credentials.

## 6. Paper build (optional)

The paper build needs `python-docx`, which is intentionally not part of the frozen experiment environment. Use a separate environment:

```powershell
py -3.12 -m venv .venv-docs
.\.venv-docs\Scripts\pip install python-docx==1.1.2 matplotlib==3.9.2
.\.venv-docs\Scripts\python scripts\build_paper.py     # → paper/SecureFLResearch_Research_Paper.{docx,html,pdf}
```
