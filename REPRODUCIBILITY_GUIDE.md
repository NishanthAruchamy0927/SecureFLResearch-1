# Reproducibility Guide

This guide explains how to check and reproduce the protocol-v2 results of SecureFLResearch. There are three levels. Each one takes more time than the one before.

| Level | What you check | Time | Hardware |
|---|---|---|---|
| A | The analysis, figures and tables come from the saved runs | ~1 min | any machine |
| B | One or two runs reproduce bit for bit | ~10 min per run | CUDA GPU (CPU works, but you should not expect bit identity) |
| C | The whole 287-item campaign | many hours (see `run_log.csv` for measured run times) | CUDA GPU, mains power |

The experiment design is fixed in `EXPERIMENTAL_PROTOCOL.md` (v2.0, including the dated erratum at the end). Do not edit `configs/protocol_v2/`. Every file there is listed with its SHA-256 in `configs/protocol_v2/manifest.json`.

---

## 1. Environment

### The environment used for the reported runs
| Item | Version |
|---|---|
| OS | Windows 11 |
| Python | 3.12.13 |
| torch / torchvision | 2.11.0+cu128 / 0.26.0+cu128 |
| GPU | NVIDIA GeForce RTX 5050 Laptop GPU, driver 592.27 |
| Node.js / npm (dashboard only) | 25.9.0 / 11.12.1 |

The full frozen package list is `requirements.lock.protocol_v2.txt`.

> **Two lock files.** `requirements.lock.txt` comes from the baseline and pins torch 2.15.0. The protocol-v2 runs did **not** use it: they ran with torch 2.11.0+cu128, the CUDA 12.8 build needed for this GPU. To reproduce the reported numbers, use `requirements.lock.protocol_v2.txt`. A different torch, CUDA or GPU can change floating-point results in the last bits. Small differences in accuracy are then expected, and they are not a reproduction failure.

### Setup (PowerShell)
```powershell
git clone <repository URL> SecureFLResearch
cd SecureFLResearch
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0+cu128 torchvision==0.26.0+cu128
pip install -r requirements.lock.protocol_v2.txt
pip install -e ".[dev,web,analysis]"
```
On a machine without CUDA, install the CPU wheels of the same torch version and use `device: cpu`. CPU results will not be bit-identical to the GPU results.

### Line endings
`.gitattributes` makes text files check out with LF line endings. The source manifest hashes text files after converting CRLF to LF (schema 2), so a checkout with either line ending still verifies. Do not reformat tracked files, because any change to their content breaks the provenance gate (§3).

---

## 2. Data

```powershell
python -m securefl.cli download --config configs/mnist_iid.yaml
```
This puts MNIST under `data/raw/`. Every run compares those bytes with `data/mnist_dataset_identity.json` and **refuses to start** if they differ. To check by hand:
```powershell
python -c "from pathlib import Path; from securefl.data.datasets import verify_dataset_identity as v; r=v(Path('data/mnist_dataset_identity.json'), Path('data/raw')); print(r['valid'], r.get('errors'))"
```
How the data is split:
- 55,000 training images, divided among 10 clients;
- 5,000 validation images, a fixed split with seed 0;
- the 10,000-image MNIST test set.

The split indices and the client partition are hashed and saved in each run's `summary.json`.

---

## 3. Provenance gate

Before training, every run checks that the source tree matches `reports/SOURCE_REVISION_MANIFEST.json`:
```powershell
python scripts/create_source_manifest.py --verify
```
`"valid": true` is required.

If you edit any tracked source, document or config file, the check fails. That is deliberate: a result must point to exactly the code that produced it. After an intentional edit, regenerate the manifest and keep the old one:
```powershell
python scripts/create_source_manifest.py --preserve-existing reports/archive/SOURCE_REVISION_MANIFEST.<date>.json
```

**How the reported campaign was isolated.** The campaign ran from a separate `git worktree` checked out at commit `1ace30f`. That is the commit holding the frozen configs, the runner and the manifest. Documentation work in the main tree therefore could not affect the runs. To do the same:
```powershell
git worktree add ..\SecureFLResearch-exp 1ace30f
cd ..\SecureFLResearch-exp
$env:PYTHONPATH = "$PWD\src"
..\SecureFLResearch\.venv\Scripts\python.exe scripts\run_protocol_v2.py status
```

Each run records the following in `summary.json` / `config.json`:
- config SHA-256;
- source revision SHA-256;
- dataset identity;
- split and partition SHA-256;
- execution id.

---

## 4. Level A — rebuild the analysis from saved runs

```powershell
python scripts/analyze_protocol_v2.py            # reads results_v2*/, writes reports/protocol_v2/ and reports/figures/protocol_v2/
python -m pytest tests/test_analysis_v2.py -q    # checks the statistics code against hand-computed values
```
Compare `reports/protocol_v2/confirmatory_tests.csv` and `cell_summary.csv` with the tables in `RESULTS_ANALYSIS.md`. The analysis is deterministic: the bootstrap uses seed 0 and 10,000 resamples, and the permutation test is exact (all 2ⁿ sign assignments). The same input therefore gives byte-identical CSV files.

---

## 5. Level B — re-run single cells

The `repro` group runs two main-matrix cells again into a separate root:
- `v2_iid_fedavg_labelflip_s44`
- `v2_iid_multi_krum_scale_s43`

```powershell
python scripts/run_protocol_v2.py run --group repro --workers 1
```
`reports/protocol_v2/reproducibility_check.csv` then compares, for each run:
- the final global-state hash;
- the final metrics;
- the per-round selections.

On the same hardware and software the hashes should be identical. Any run can be re-done the same way. Because finished runs are never overwritten, copy the config to a new output root, or move the existing run folder aside first.

One run with the CLI:
```powershell
python -m securefl.cli run --config configs/protocol_v2/main_iid/v2_iid_krum_scale_s43.yaml
```

### Determinism settings
- `torch.backends.cudnn.deterministic = True`
- `torch.use_deterministic_algorithms(True, warn_only=True)`
- `CUBLAS_WORKSPACE_CONFIG=:4096:8`, set by `securefl.utils` on import
- Each client and round has its own seeded stream, `sha256(seed:"local_training":round:client)`. Adding or reordering clients does not change any other client's randomness.

---

## 6. Level C — the whole campaign

```powershell
python scripts/run_protocol_v2.py status
python scripts/run_protocol_v2.py run --workers 3
```

How the runner behaves:
- **Resumable.** Completed runs (`run_status.json` = `completed`) are skipped. An incomplete run folder is moved to `results_v2_incomplete/<name>.<timestamp>` and the run starts again. Nothing is deleted.
- **Logged.** Every attempt is appended to `reports/protocol_v2/run_log.csv`.
- **Worker count.** The reported campaign used 3 workers on one 8 GB laptop GPU.

**Run on mains power.** On battery, Windows throttles the GPU heavily, and a sleep or hibernate interrupts the runs. Interrupted runs are recovered automatically, but they cost time.

When it finishes, run Level A.

Output roots:

| Folder | Contents |
|---|---|
| `results_v2/` | E1–E5 |
| `results_v2_pairs/` | E6 C1/C2 pairs |
| `results_v2_sensitivity/` | E7 |
| `results_v2_repro/` | reproducibility checks |

---

## 7. Dashboard (optional)

```powershell
python -m uvicorn securefl.api:app --host 127.0.0.1 --port 8000
cd frontend; npm ci; npm run dev -- --host 127.0.0.1     # http://127.0.0.1:5173
```
The Provenance page shows the result of the gate, the dataset identity and the campaign status. Screenshots of every page can be regenerated with `bash scripts/capture_ui_screenshots.sh reports/ui_screenshots dark`. The script needs a local Chrome, and both servers must be running.

---

## 8. Tests

```powershell
python -m pytest -q
python scripts/verify_final_results.py
npm --prefix frontend run typecheck
npm --prefix frontend run build
```
The result recorded for this release is in `FINAL_VERIFICATION_REPORT.md`. Some integration tests run short real simulations; they need the MNIST files from §2 and a valid provenance gate.

---

## 9. Known limits on reproducibility

- Bit identity is only expected on the same GPU model, driver, CUDA build and torch version. `warn_only=True` means a non-deterministic kernel produces a warning instead of stopping the run. `reproducibility_check.csv` shows whether the repeated cells matched on the reporting machine; other hardware is not certified.
- The historical runs in `results/` (3 rounds, f set from the true attacker count) cannot be reproduced exactly with the current code. The baseline code is still available at commit `6f74a1c`. They are kept as historical evidence only (`PROJECT_COMPLETION_AUDIT.md`, C-3).
- There is no external timestamp or signature for the frozen commit (audit L-6).
