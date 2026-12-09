# Contributing — SecureFLResearch

This repository holds the evidence for a frozen, pre-registered study. Contributions are welcome, but some rules exist to keep that evidence trustworthy.

## Rules that protect the evidence

1. **Never edit or delete results.** `results/`, `results_pilot*/`, `results_v2*/` and the tables under `reports/protocol_v2/` are records. A new analysis goes into a new file.
2. **Never edit `configs/protocol_v2/`** or `EXPERIMENTAL_PROTOCOL.md` §1–13. A change to any parameter, endpoint, seed set, hypothesis or analysis family is a new protocol version (v2.1) with a new output root. Errata are appended, dated, and leave the original text in place.
3. **Never weaken a test to make it pass.** Fix the code, or document why the expected behaviour changed.
4. **Never report a number you did not compute from saved runs.** The dashboard must not contain hard-coded results.
5. **Do not commit datasets, model checkpoints, `.env` files or credentials.** `.gitignore` excludes `data/raw/`; check `git status` before committing.

## Workflow

```powershell
git switch -c feature/<short-name>
# edit
python -m pytest -q
cd frontend; npm run typecheck; npm run build; cd ..
python scripts/verify_final_results.py
python scripts/create_source_manifest.py --preserve-existing reports/archive/SOURCE_REVISION_MANIFEST.<yyyy-mm-dd>.json
python scripts/create_source_manifest.py --verify
```

The last two steps are required after any change to a tracked source, configuration or document file; otherwise every new run refuses to start. Keep the archived manifest so earlier runs stay verifiable.

## Code style

- Python: type hints on public functions, `ruff check` clean for new code (line length 100). Existing frozen experiment files carry some legacy style findings (audit L-4); do not reformat them, because that changes their hashes.
- Validation fails closed: raise a clear error rather than clamping or silently falling back.
- Every bug fix comes with a regression test that fails before the fix.
- Frontend: TypeScript strict mode; colours from the tokens in `styles.css`; every page needs loading, error and empty states.

## Commit messages

Imperative mood, one logical change per commit, e.g. `Fix cwd-dependent dataset-root check in pair reconciliation`. Reference audit finding IDs (e.g. `R-1`) where relevant.

## Reporting a problem

Open an issue with the exact command, the full output and the output of `python scripts/create_source_manifest.py --verify`. For a suspected result error, name the run directory and the field.
