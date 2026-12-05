# Final Acceptance Report — Interim Working-Copy Verification

**Date:** 2026-12-04  
**Status:** Interim, not final release acceptance

## Verified

- The original project remained unchanged during copying and working-copy development.
- The working copy contains the original source and historical outputs plus new development artifacts.
- Fresh pytest execution passed: `176 passed in 13.78s` after API test additions.
- Python `pip check` reported no broken requirements after the working environment was created.
- React production build completed successfully.
- FastAPI health endpoint returned HTTP success and the working-copy root.
- FastAPI overview endpoint returned actual historical data: 62 runs, 62 completed, 4 aggregators, 4 attack/clean categories.
- Vite frontend returned HTTP 200.
- Browser verification confirmed Overview, Configuration, Analytics, and actual backend-derived values rendered in the live UI.
- Raw MNIST SHA-256 values were recorded in the working copy.

## Not yet verified

- Clean environment rebuild from exact lock and fresh package installation.
- Full historical experiment rerun.
- Long-running or GPU experiments.
- Counterfactual replay and identity/ALIE/IPM attacks.
- Complete literature citation verification and formal protocol freeze.
- Frontend interaction tests and backend process-safety tests beyond smoke coverage.
- Final manuscript and PDF formatting.
- Clean extracted ZIP, independent hash verification, and release checksum.

## Known warning

The React production build emitted a large bundle-size warning. It does not indicate a build failure, but code splitting should be considered before release.
