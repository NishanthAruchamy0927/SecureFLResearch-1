# SecureFL Research API

A local FastAPI service that serves experiment results, analysis outputs and provenance checks to the dashboard. It can also launch new simulation runs. It is meant for a trusted research workstation: there is no authentication. CORS allows the Vite dev origins by default and can be overridden with `SECUREFL_CORS_ORIGINS`.

- **Source:** `src/securefl/api.py`
- **Start:** `uvicorn securefl.api:app --port 8000`. Run it from the repository root with the project virtual environment active.
- **Interactive schema:** `http://127.0.0.1:8000/docs` (Swagger UI) and `/openapi.json`.
- **Tests:** `tests/test_api.py` (baseline endpoints) and `tests/test_api_v2.py` (endpoints added in this release).

Set allowed frontend origins as a comma-separated environment variable before starting Uvicorn:

```powershell
$env:SECUREFL_CORS_ORIGINS="http://localhost:5173,http://127.0.0.1:5173"
python -m uvicorn securefl.api:app --host 127.0.0.1 --port 8000
```

All paths start with `/api`. Responses are JSON unless marked otherwise. Errors use FastAPI's `{"detail": "..."}` body with these status codes:

| Status | Meaning |
|---|---|
| 400 | malformed identifier, such as a path outside the allowed folder or a bad figure name |
| 404 | the experiment, run, file or report does not exist |
| 409 | the configuration is valid but cannot run here: provenance gate, dataset identity, or output folder already exists |
| 422 | a request field fails validation |

---

## 1. Status

### `GET /api/health`
Returns `{"status": "ok", "root": "<repository path>"}`. The dashboard calls this before anything else.

### `GET /api/system`
Returns the Python, torch, CUDA and device details, plus the versions of the main packages installed in the running environment.

### `GET /api/provenance`
Checks the source and the data on demand. The result is cached for 30 s.

| Field | Content |
|---|---|
| `git_head` | Commit id read from `.git` (`null` outside a git checkout) |
| `source_manifest` | `schema_version`, `created_at_utc`, `file_count`, `aggregate_sha256`, `source_revision_sha256`, `valid`, `errors`, and the first 50 `changed_files` / `missing_files` / `unexpected_files` (paths as strings) |
| `dataset_identity` | `valid`, `errors`, `manifest_sha256`, `dataset`, `artifact_count`: MNIST file bytes compared with `data/mnist_dataset_identity.json` |
| `protocol_v2` | `protocol_version`, `generated_at_utc`, `config_count` (314), `configs_by_group` |
| `checked_at_unix` | Time of the check |

Experiments refuse to start while `source_manifest.valid` is `false`. Editing any tracked source, document or config file makes it `false` until the manifest is regenerated: `python scripts/create_source_manifest.py --preserve-existing <archive path>`.

---

## 2. Experiments (saved runs)

An *experiment* is a completed or failed run folder under `results/` (historical), `results_pilot*/` and `results_smoke/` (pilots), `results_v2*/` (protocol v2) or `results_api/` (started from the dashboard).

### `GET /api/experiments`
Returns a list of run summaries. Optional query filters:

| Filter | Matches |
|---|---|
| `q` | substring of the run name |
| `status` | run status |
| `aggregator` | aggregator id |
| `attack` | attack id |
| `seed` | seed |
| `dataset` | dataset name |
| `evidence_class` | `protocol_v2`, `protocol_v2_pairs`, `protocol_v2_sensitivity`, `protocol_v2_repro`, `historical`, `pilot`, `smoke`, `interactive` |

Each item includes the name, status, aggregator, attack, seed, partition, `f_assumed`, m, rounds, the final metrics and the evidence class. Historical runs report `f_assumed: null`, because those runs never recorded it (`PROJECT_COMPLETION_AUDIT.md`, C-3).

### `GET /api/experiments/{name}`
Returns one run: its configuration, summary, per-round metrics and provenance hashes (config, source revision, dataset, split, partition, execution id), where the run recorded them.

### `GET /api/experiments/{name}/clients`
Returns each client's role (honest or malicious), sample count and how often it was selected. For v2 runs it adds `krum_scores` per round from `round_diagnostics.jsonl` and sets `scores_available: true`.

### `GET /api/experiments/{name}/rounds`
Returns the per-round diagnostics from `round_diagnostics.jsonl`: selected clients, Krum scores, client update norms, malicious participation, and global-state hashes before and after aggregation. Runs without that file return `{"available": false, "reason": "..."}` instead of an error.

### `GET /api/experiments/{name}/files`
Lists the downloadable files that exist in the run folder, with `filename`, `size_bytes` and `media_type`.

### `GET /api/experiments/{name}/files/{filename}`
Downloads one file. Only these names are served: `config.json`, `summary.json`, `run_status.json`, `metrics.csv`, `round_diagnostics.jsonl`, `counterfactual.jsonl`. Any other name returns 404, and the resolved path must sit directly inside the run folder. The file is saved as `<run>__<filename>`.

### `GET /api/export/csv` and `GET /api/export/json`
Download every run summary as `experiments.csv` or `experiments.json`.

### `GET /api/overview`, `GET /api/analytics`
Return counts and recent runs for the Overview page, and simple aggregates over all runs. These come from the baseline and are kept unchanged.

---

## 3. Analysis (protocol v2)

These endpoints read the files that `scripts/analyze_protocol_v2.py` writes to `reports/protocol_v2/` and `reports/figures/protocol_v2/`. The API serves those saved files and does not compute statistics itself. If the analysis has not been run, they return `{"available": false}`.

### `GET /api/analysis`
Returns:
- `overview`: the content of `analysis_overview.json`, with run counts per experiment, seeds and generation time.
- `tables`: each CSV converted to a list of records. Empty cells become `null`, and NaN or infinite values become `null`. Tables:
  - `confirmatory_tests`
  - `cell_summary`
  - `attack_impact`
  - `selection_summary`
  - `pairs_summary`
  - `reproducibility_check`
  - `krum_identical_selection_check`
  - `exploratory_noniid_tests`
- `figures`: the PNG file names listed in `figure_manifest.json`.

### `GET /api/analysis/rounds?experiment=E1-4_iid`
Returns per-round mean and SD across seeds for each (aggregator, attack) series. Metrics: `accuracy`, `macro_f1`, `test_loss`, `val_loss`, `train_loss`, `targeted_flip_rate`. Each point also carries `n`, the number of seeds. Valid `experiment` values: `E1-4_iid`, `E5_noniid`. Sensitivity rows, which have a `condition`, are left out.

### `GET /api/figures/{filename}`
Serves a figure file. The name must match `^[a-z0-9_]+\.(png|pdf)$`, otherwise the API returns 400.

### `GET /api/campaign`
Returns the progress of the protocol-v2 campaign, built from `configs/protocol_v2/manifest.json` and `reports/protocol_v2/run_log.csv`:
- `items`: 287 work items. One pair counts as one item, although it uses two configs.
- `groups`: counts per status for each group.
- `status_counts`: the same counts across all groups.
- `recent_attempts`: the 15 most recent attempts.

Items are keyed by `group:item`, because the reproducibility items reuse names from the main matrix.

---

## 4. Running simulations

At most one simulation runs at a time. A run submitted while another is running is marked `failed` with the log line "Another experiment is already running". Run state is held in memory and is lost when the API restarts. The run's own output folder is kept.

### `GET /api/configs`
Lists the YAML files under `configs/`, with their key parameters and whether each can run here.

### `POST /api/runs`
Request body: `{"config": "<path relative to configs/>"}`. Starts that configuration as it is written. The path must resolve inside `configs/` and end in `.yaml` or `.yml`.

### `POST /api/runs/custom`
Builds a configuration from protocol-v2 base settings plus the parameters in the request, validates it, and starts it.

| Field | Type / range | Default |
|---|---|---|
| `aggregator` | `fedavg` \| `krum` \| `multi_krum` | required |
| `attack` | `none` \| `scale` \| `sign_flip` \| `label_flip` | required |
| `partition` | `iid` \| `dirichlet` | `iid` |
| `dirichlet_alpha` | > 0, ≤ 100 | 0.5 |
| `seed` | 0 … 2³¹−1 | 43 |
| `rounds` | 1 … 30 | 3 |
| `local_epochs` | 1 … 5 | 1 |
| `num_clients` | 4 … 30 | 10 |
| `malicious_fraction` | 0 ≤ x < 0.5; set to 0 when `attack` is `none` | 0.2 |
| `f_assumed` | 0 … 14; Krum needs n > 2f + 2 | 2 |
| `m` | ≥ 1, Multi-Krum only | n − f − 2 |
| `scale_factor` | > 0, ≤ 1000 | 10 |
| `flip_source`, `flip_target` | 0 … 9, must differ | 1, 7 |
| `learning_rate` | > 0, ≤ 1 | 0.01 |
| `batch_size` | 8 … 1024 | 64 |
| `device` | `auto` \| `cpu` \| `cuda` | `auto` |

Fixed settings, which the request cannot change:
- MNIST with a 5,000-sample validation split (seed 0);
- per-client RNG streams;
- every client takes part in every round;
- momentum 0.

The API returns 422 if:
- an attack selects no malicious client;
- `flip_source` equals `flip_target`;
- Krum is infeasible for the given n and f, or m is out of range;
- the schema validator rejects the configuration.

The generated config is saved to `results_api/_requests/<name>.yaml`, outside the source-manifest scope, so creating it does not break the provenance gate. Output goes to `results_api/<name>/`. Names look like `api_<aggregator>_<attack>_<partition>_s<seed>_<8 hex>`.

Response: the run state object (see below), plus `custom: true` and the `parameters` that were submitted.

### `GET /api/runs` and `GET /api/runs/{run_id}`
Return the run state(s) for this API session:

| Field | Content |
|---|---|
| `run_id` | id of the run |
| `status` | `queued` \| `running` \| `completed` \| `failed` \| `cancelled` |
| `config` | the configuration that was started |
| `run_name`, `output_reference` | run name and its output folder |
| `submitted_at_unix` | submission time |
| `return_code` | exit code, once the run has finished |
| `log` | full log |

### `GET /api/runs/{run_id}/log?offset=N`
Returns log lines from position N onwards, with `next_offset` to pass on the next request. This lets the dashboard poll without downloading the whole log each time. A negative offset returns 400.

### `POST /api/runs/{run_id}/cancel`
Stops a running process, or prevents a queued run from starting. In both cases the status becomes `cancelled` and stays `cancelled`; the worker thread no longer overwrites it.

---

## 5. Reference content

### `GET /api/algorithms`
Returns the definition, formula, parameter constraints and original reference of each aggregator, and the definition and parameters of each attack. The Configuration and Attack pages use it.

### `GET /api/reports` and `GET /api/reports/{report_id}`
Return the list of whitelisted Markdown documents, and the raw text of one of them. The ids include:

| Id | Document |
|---|---|
| `protocol-v2` | Experimental protocol v2.0 |
| `results-analysis` | Results analysis |
| `completion-audit` | Project completion audit |
| `final-verification-report` | Final verification report (release 1.0) |
| `research-paper` | Research paper |
| `final-statistical-analysis` | Final statistical analysis |
| `research-findings` | Research findings |
| `methodology` | Methodology |
| `system-architecture` | System architecture |
| `limitations` | Limitations |
| `reproducibility`, `installation`, `contributing` | Release how-to documents |
| `execution-log` | Project execution log |
| `reproducibility-guide` | Reproducibility guide |
| `api-documentation` | This document |
| `changelog` | Changelog |
| `experimental-protocol` | v1.1 draft, superseded |

The list also includes the earlier pilot and audit reports. A document that does not exist yet is left out of the list.

---

## 6. Security notes

- The API is designed to run only on `127.0.0.1`. It has no authentication; do not expose it to a network.
- Every file the API serves is resolved and checked to sit inside its allowed folder. Run files and figures are additionally limited to fixed names or a fixed name pattern.
- Runs are started as `python -m securefl.cli run --config <file>`, with the arguments passed as a list and never through a shell. Request values reach the simulator only through a YAML file that has been validated first.
