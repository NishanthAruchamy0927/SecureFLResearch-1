# SecureFLResearch Research Workstation

The React/Vite dashboard reads real run summaries and metrics from the local FastAPI service. It does not generate synthetic metrics. Historical, pilot, and smoke evidence are labeled separately; confirmatory evidence is shown only when actual confirmatory result files exist.

## Start the services

From `D:\SecureFLResearch_v2` in PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn securefl.api:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
cd D:\SecureFLResearch_v2\frontend
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` calls to `http://127.0.0.1:8000`. API documentation is available at `http://127.0.0.1:8000/docs`.

Build the static frontend with:

```powershell
cd D:\SecureFLResearch_v2\frontend
npm run build
```

## Pages

- **Overview:** indexed run counts and statuses, observed metric means, aggregator distribution, evidence class counts, recent activity, datasets, and attack conditions.
- **Experiment explorer:** search and filter actual run records by aggregator, seed, attack, dataset, and status; inspect configuration, timestamps, hashes, metrics, and output references; export CSV or JSON.
- **Aggregator comparison:** observed final accuracy and Macro-F1 means, sample SD and sample count, seed-level groups, and a per-run training curve. Multi-Krum records are grouped separately by `m` and `f_assumed`; historical `m=8, f=0` is not silently combined with `m=6, f=2`.
- **Byzantine diagnostics:** malicious-client flags and persisted Krum/Multi-Krum selections. Scores, rejected-client IDs, or counterfactual values are displayed only when recorded; unavailable diagnostics are not reconstructed.
- **Experiment runner:** lists YAMLs under `configs/`, validates aggregation feasibility, reports blocked configs, and guards against output overwrite. A real experiment starts only after the user selects a runnable config, clicks Submit, and confirms the destination.
- **Research reports:** previews allowlisted protocol, analysis, provenance, and report files from the workspace.
- **System & reproducibility:** Python/platform/dependency versions, manifest presence, dataset hash-entry count, and configuration run eligibility.

Navigation uses URL hash routes (`#/overview`, `#/experiments`, `#/comparison`, `#/diagnostics`, `#/runner`, `#/reports`, and `#/system`) and supports browser history.

## API integration

The dashboard uses:

- `GET /api/health`, `/api/overview`, `/api/experiments`, `/api/configs`, `/api/analytics`
- `GET /api/experiments/{name}`, `/api/experiments/{name}/clients`
- `GET /api/reports`, `/api/reports/{report_id}`, `/api/system`
- `POST /api/runs`, `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/runs/{run_id}/cancel`
- `GET /api/export/csv`, `/api/export/json`

Report content is served by fixed report IDs, not user-provided paths. Config lookup is constrained to files under `configs/`; output locations must resolve to direct children of the project root. The API rejects infeasible Krum parameters and refuses runs whose output directory already exists.

The experiment registry is in-memory and is cleared when the API process restarts. Long-running production execution still requires a durable job store and process supervisor.

## Known limitations

- This dashboard is a local research workstation, not a production multi-user application.
- Results are read from the configured result roots: `results/`, `results_pilot/`, `results_smoke/`, and `results_pilot_mk_m6/`.
- The existing run artifacts do not contain per-client Krum scores or a complete rejected-client set. The UI explicitly reports those fields as unavailable.
- “Present” integrity checks do not claim independent hash verification at page-load time.
- No confirmatory result is implied by displaying a pilot or historical run.
