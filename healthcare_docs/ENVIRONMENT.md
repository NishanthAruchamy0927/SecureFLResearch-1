# Environment and configuration

## Python
- Interpreter: CPython **3.12.13** (uv-managed, `%APPDATA%\uv\python\cpython-3.12-windows-x86_64-none`),
  the same version as the original project's `.venv`.
- Virtual environment: `healthcare_extension\.venv` (independent; `include-system-site-packages = false`).
- Installed: `securefl-agent` (editable), `pydantic` 2.14.4 (Stage 2, argument validation),
  `onnxruntime` 1.32.0, `tokenizers` 0.23.3 and `numpy` 2.5.5 (Stage 3, local embeddings),
  `anthropic` 2.22.0, `fastapi` 0.168.2 and `uvicorn` 0.58.0 (Stage 4; `httpx` 0.29.0 for tests),
  `pytest`, `ruff` and their dependencies. `tokenizers` pulls in `huggingface_hub` (and httpx,
  tqdm, …); the agent never calls it. Exact versions: `healthcare_extension\requirements-dev.lock.txt`.
- No torch, scipy or pandas. Statistics are pure Python (`securefl_agent/stats.py`); numpy is
  used only for embedding vectors and retrieval scores.
- Audit log: `<AGENT_DATA_DIR>\audit\tool_calls.jsonl` (default `healthcare_extension\var\`).
- Embedding model (Stage 3): `BAAI/bge-small-en-v1.5` (MIT), revision
  `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, ONNX, pinned with SHA-256 in
  `healthcare_extension\config\rag.json`. Stored in `<AGENT_DATA_DIR>\models\` (128 MB), fetched
  only by `python -m securefl_agent.rag download-model`; verified before every load. No API key.
- RAG index (Stage 3): `<AGENT_DATA_DIR>\rag\index.sqlite` (about 4.5 MB). Must be inside
  `AGENT_DATA_DIR` and outside the original project. All of `var\` is git-ignored.

## Environment variables (`healthcare_extension\.env.example`)

| Variable | Default | Meaning | Stage 1 behaviour |
|---|---|---|---|
| `SECUREFL_PROJECT_ROOT` | `D:\SecureFLResearch-main` | Original project, read-only | Must contain `src/securefl`, else error |
| `AGENT_DATA_DIR` | `healthcare_extension\var` | Extension state (index, audit log) | Refused if inside the original project |
| `AGENT_LLM_PROVIDER` | `offline` | `offline` / `anthropic` / `openai_compatible` | Stage 4: `offline` and `anthropic`; `anthropic` without a key runs offline |
| `AGENT_API_PORT` | `8100` | Agent API port (127.0.0.1) | 8000 and 5173 refused (used by the original) |
| `AGENT_FRONTEND_PORT` | `5174` | Future frontend port | as above |
| `GEMINI_API_KEY` | unset | Gemini API key (backend only; default provider) | held in `Secret`, never logged or returned |
| `GEMINI_MODEL` | unset | Gemini model id; required, no built-in default (`AGENT_LLM_MODEL` overrides) | see `GEMINI_API_SETUP.md` |
| `ANTHROPIC_API_KEY` | unset | Claude API key (backend only; optional provider) | Stage 4: held in `Secret`, never logged or returned |
| `AGENT_LLM_*`, `AGENT_MAX_*`, `AGENT_TOOL_*`, `AGENT_RAG_PREFETCH*`, `AGENT_CONVERSATION_TTL_MIN`, `AGENT_ANTHROPIC_AUTH` | see `.env.example` | Model, effort, cost and loop limits | Stage 4; listed in `CLAUDE_API_SETUP.md` |
| `OPENAI_COMPATIBLE_*` | unset | Reserved | Not read |

`.env` files are git-ignored; only `.env.example` (placeholders, no credentials) is kept.
Settings are loaded by `securefl_agent.config.load_settings()`, which reads the environment and
`healthcare_extension\.env` (environment variables win). A `.env` in any other folder, including
the original project, is not read.
