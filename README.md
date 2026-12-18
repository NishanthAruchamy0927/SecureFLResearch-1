# SecureFL AI Research Agent (healthcare extension)

An additive, **separate** extension to the SecureFLResearch project
(`D:\SecureFLResearch-main`). It reads the original project **read-only** and never writes into it.

> **Research prototype, not a clinical system.** It does not diagnose, does not make clinical
> decisions and has not been clinically validated. The original project's experiments use
> **MNIST**, not medical data; any "hospital" in this extension is **simulated**. See
> [`healthcare_docs/SAFETY_AND_SCOPE.md`](healthcare_docs/SAFETY_AND_SCOPE.md).

## Status

| Stage | Content | Status |
|---|---|---|
| 0 | Read-only inspection, integrity baseline | Done |
| 1 | Separate folder, Python environment, configuration, docs | Done (`healthcare_docs/STAGE_1_REPORT.md`) |
| 2 | Read-only sandbox, data layer, 11 research tools, audit log | Done (`healthcare_docs/STAGE_2_REPORT.md`, `healthcare_docs/TOOLS.md`) |
| 3 | RAG knowledge engine: local pinned embeddings, hybrid retrieval, incremental index, tool 12 | Done (`healthcare_docs/STAGE_3_REPORT.md`, `healthcare_docs/RAG_ARCHITECTURE.md`) |
| 4 | LLM agent: provider interface (Google Gemini by default / Anthropic / offline), controlled tool loop, citation checks, conversations, FastAPI on 8100 | Done (`healthcare_docs/STAGE_4_REPORT.md`, `healthcare_docs/AGENT_ARCHITECTURE.md`) |
| 5+ | Frontend | Not started; needs approval |

There is **no frontend yet**. The agent API runs on `http://127.0.0.1:8100` (see below). Without an
Anthropic key it runs offline: the 12 tools and knowledge search work, conversation does not.
The tools can also be called from Python:

```python
from securefl_agent.tools import build_registry
registry = build_registry()
result = registry.invoke("compare_aggregation_algorithms", {"experiment": "E1-4_iid"})
print(result.ok, result.sources, result.data["release_cross_check"]["mismatches"])
```

## Layout

```
healthcare_extension/   Python package `securefl_agent` (own venv, own pyproject)
  config/rag.json       pinned embedding model, chunking and retrieval settings
  src/securefl_agent/   config, sandbox, data layer, statistics, audit log, tools/, rag/,
                        llm/ (Gemini / Claude / offline), agent/ (tool loop, evidence, memory), api/
  scripts/              verify_original_integrity.py, rag_examples.py, live_smoke_test.py
  var/                  (git-ignored) audit log, embedding model, RAG index
  tests/
healthcare_frontend/    placeholder; the React app is created in a later stage
healthcare_docs/        integrity manifest, architecture report, safety, environment, tools, stage reports
```

## Set up (Windows PowerShell)

```powershell
cd D:\SecureFLResearch-healthcare\healthcare_extension
# Python 3.12.13, the same interpreter version as the original project
& "$env:APPDATA\uv\python\cpython-3.12-windows-x86_64-none\python.exe" -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.lock.txt
pip install -e ".[dev]" --no-deps
copy .env.example .env      # optional; defaults work without it
```

## Knowledge index (Stage 3)

```powershell
cd D:\SecureFLResearch-healthcare\healthcare_extension
.\.venv\Scripts\python.exe -m securefl_agent.rag download-model   # once, ~133 MB, SHA-256 verified
.\.venv\Scripts\python.exe -m securefl_agent.rag update           # incremental; first build ~1 min
.\.venv\Scripts\python.exe -m securefl_agent.rag search "What conditions are required for Krum to operate?"
.\.venv\Scripts\python.exe -m securefl_agent.rag status
.\.venv\Scripts\python.exe -m securefl_agent.rag verify           # re-check every citation
```

Works offline after the model download. Details: `healthcare_docs/RAG_ARCHITECTURE.md`.
The RAG tests need the downloaded model (they are skipped otherwise) and take about 5 minutes.

## Agent API (Stage 4)

```powershell
cd D:\SecureFLResearch-healthcare\healthcare_extension
# optional: put AGENT_LLM_PROVIDER=gemini, GEMINI_API_KEY=... and GEMINI_MODEL=... in THIS folder's .env
.\.venv\Scripts\python.exe -m securefl_agent.api        # http://127.0.0.1:8100/docs
```

Setup, costs and troubleshooting: `healthcare_docs/GEMINI_API_SETUP.md`. All automated tests
use a mocked Anthropic API; `scripts/live_smoke_test.py` makes one paid call and runs only
with `--i-approve-a-paid-api-call`.

## Check

```powershell
cd D:\SecureFLResearch-healthcare\healthcare_extension
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
# Original project unchanged? (hashes + git; add --provenance --tests for the full check)
.\.venv\Scripts\python.exe scripts\verify_original_integrity.py --provenance --tests
```

Ports: this extension uses **8100** (API) and will use **5174** (frontend). The original project
keeps 8000 and 5173.
