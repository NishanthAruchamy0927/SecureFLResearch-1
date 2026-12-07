# SecureFLResearch Web Completion Audit

Audit date: 2026-12-07

## Existing functionality

- React 19 + Vite frontend with hash routes for overview, architecture, configuration, simulation, attacks, comparison, results, provenance and documentation.
- FastAPI backend serving real saved run summaries, experiment details, client selections, per-round diagnostics, reports, exports, provenance, analysis and campaign data.
- FedAvg, Krum and Multi-Krum implementations, plus scaling, sign-flip and label-flip attacks.
- Protocol-v2 experiment manifests, historical and pilot result directories, source/dataset provenance gates and counterfactual pair records.
- Interactive run launch and cancellation, live process logs, round replay and downloadable run artifacts.
- Responsive dark/light dashboard styling and chart components backed by Recharts.

## Missing or incomplete functionality

- The project is not a deployed multi-user system; it is intentionally a trusted local research dashboard.
- Authentication and role management are not implemented and are not required by the existing local-workstation architecture.
- Main scientific protocol completion depends on the contents and status of the external experiment campaigns, not on missing website code.
- Final C1/C2, M=6 and campaign claims must remain conditional until their saved evidence passes its audit.
- There is no frontend unit-test runner in the current package; backend integration and production build verification are the implemented automated web checks.

## Broken functionality found and corrected

- CSV export could raise `dict contains fields for extra 'error'` because failed experiment rows contain an `error` field while successful rows do not. Export now uses a union of all row keys and safely ignores extras.
- The custom run builder did not expose local epochs, batch size and learning rate even though the backend request model and scientific runner support them. These controls and range validation were added.
- CORS was hard-coded. It now reads `SECUREFL_CORS_ORIGINS` and retains the local Vite origins as the default.

## Frontend and UX

- Existing pages are data-backed and use empty/loading/error states.
- Navigation is usable at desktop, tablet and mobile widths; mobile uses a bottom navigation bar.
- Tables scroll horizontally rather than compressing scientific identifiers.
- Figures and API metrics are sourced from generated reports and result files.
- Remaining product risk is large bundle size and chart-heavy pages with limited frontend unit coverage.

## Backend integration

- Existing routes remain compatible and are read-only for saved artifacts except for session run launch/cancel.
- Incoming custom runs use Pydantic validation and a separate protocol-aware validator.
- Existing configurations are checked for overwrite, source-manifest and Krum feasibility constraints.
- Missing result files and unavailable round diagnostics return explicit unavailable states.
- Real run state is process-backed and remains in memory for the API session.

## Security

- Configuration names and artifact filenames are allowlisted or resolved beneath known roots.
- CORS is configurable and no credentials are required or stored.
- No API key or private environment file is committed.
- Interactive run launch is a local-process feature; it should not be exposed publicly.
- Add authentication, TLS and host restrictions before treating the service as internet-facing.

## Testing requirements

- Run `python -m pytest -q`.
- Run `npm run build`.
- Smoke-test `/api/health`, `/api/overview`, `/api/experiments`, `/api/provenance` and all hash routes.
- Verify CSV/JSON downloads contain only indexed run data.
- Verify no run can overwrite an existing output directory.
- Add component tests and route tests with Playwright or an equivalent runner when browser automation is introduced.
