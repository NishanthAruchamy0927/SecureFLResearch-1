# healthcare_docs

| File | Content |
|---|---|
| `ORIGINAL_SHA256_MANIFEST.json` | SHA-256 of every file in the original project at HEAD `2ec1c713…` (2,688 files; aggregate `8fa604eb…ad345138`) |
| `ORIGINAL_SHA256_MANIFEST.json.sha256` | SHA-256 of the manifest file itself, to detect edits to the baseline |
| `ORIGINAL_ARCHITECTURE_REPORT.md` | Stage 0 read-only inspection of the original project |
| `SAFETY_AND_SCOPE.md` | Safety, privacy and research-integrity rules for every stage |
| `ENVIRONMENT.md` | Python environment and environment variables |
| `STAGE_1_REPORT.md` | What Stage 1 created and how it was verified |
| `TOOLS.md` | The 12 research tools (11 from Stage 2 + knowledge search), the sandbox allow-list and the audit log |
| `STAGE_2_REPORT.md` | What Stage 2 created, test results, integrity checks, limitations |
| `RAG_ARCHITECTURE.md` | Stage 3 RAG knowledge engine: sources, chunking, pinned local embedding model, index management, hybrid retrieval, security, evaluation, limitations |
| `RAG_EXAMPLE_RESULTS.md` | Real retrieval output for the 8 research questions, their paraphrases and off-topic queries (generated) |
| `STAGE_3_REPORT.md` | What Stage 3 created, test results, citation verification, integrity checks, limitations |
| `AGENT_ARCHITECTURE.md` | Stage 4 agent: components, chat turn, Claude request settings, context management, offline mode, HTTP API |
| `GEMINI_API_SETUP.md` | Gemini (default provider): key, model, request shape, start-up, smoke test, troubleshooting, data leaving the machine |
| `CLAUDE_API_SETUP.md` | (Optional Claude provider)  Credentials, model and cost settings, start-up, live smoke test, troubleshooting |
| `AGENT_TOOLS.md` | How the model uses the 12 tools; execution policy, limits, audit |
| `SECURITY.md` | Security model through Stage 4: secrets, input validation, patient-data guard, injection, cost safety |
| `STAGE_4_REPORT.md` | What Stage 4 created, tests, API integration status, security checks, integrity |
| `FRONTEND.md` | Stage 5 web page: data flow, what each part shows, the evidence-quote endpoint, safe rendering of model output, privacy, limits |
| `STAGE_5_REPORT.md` | What Stage 5 created, tests, end-to-end check, integrity, limitations |

## Integrity manifest format
`root`, `git_head`, `hashing` (raw bytes, SHA-256), `excluded_dirs`
(`.git`, `.venv`, `.pytest_cache`, `.ruff_cache`, `node_modules`, `__pycache__`), `file_count`,
`tracked_count`, `aggregate_sha256` (SHA-256 over sorted `path\0sha256\n` lines), and `files`
(each with `path`, `sha256`, `bytes`, `git_tracked`).

Check it with `healthcare_extension\scripts\verify_original_integrity.py`.
