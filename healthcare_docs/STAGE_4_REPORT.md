# Stage 4 report: LLM-powered SecureFL Research Agent (Gemini by default)

> **Addendum (2026-12-18): provider switched to Google Gemini at the user's request.** A `GeminiProvider` (google-genai 3.11.1) was added behind the same `LLMProvider` interface; `AGENT_LLM_PROVIDER=gemini` with `GEMINI_API_KEY` and `GEMINI_MODEL` (no built-in default model). The Claude provider below is unchanged and only used with `AGENT_LLM_PROVIDER=anthropic`. Setup: `GEMINI_API_SETUP.md`. Tests: `tests/test_gemini_provider.py` (35, real SDK over a mocked transport: request shape, thought-signature round trip, function-calling mode `NONE` on the final round, finish reasons, usage, error mapping 400/403/404/429/503/timeout/network, redaction, and the full agent loop with the real tools). **Live check (2026-12-18, run by the user through `POST /agent/chat`):** one research question, with the configured Gemini model. The run used 2 model rounds and made 2 tool calls (`compare_aggregation_algorithms` and `analyse_malicious_client_impact`), plus the knowledge-base prefetch. Usage was 12,336 prompt tokens and 3,509 output tokens, and the request took 24.9 s. This confirms that the key, the model and the tool loop work against the real API. It does not evaluate answer quality. After the user removed the stray `.env` and `.vscode/`, the original-project integrity check returned `ok: true`.

**Status:** implemented and tested with a mocked Anthropic API. The live API call has **not** been made yet: it needs your approval and a key in `healthcare_extension\.env`.

**Scope kept:**
- no frontend;
- no experiments executed;
- no clinical capability;
- nothing written into the original project by the extension.

Design: `AGENT_ARCHITECTURE.md`. Setup: `GEMINI_API_SETUP.md` (Gemini, default) and `CLAUDE_API_SETUP.md` (optional Claude). Tools: `AGENT_TOOLS.md`. Security: `SECURITY.md`.

## 1. Files

All files are in `D:\SecureFLResearch-healthcare\`.

**New: source** (`healthcare_extension/src/securefl_agent/`, about 1,500 lines)

| File | Purpose |
|---|---|
| `llm/base.py` | Provider interface, normalised response, error taxonomy |
| `llm/anthropic_provider.py` | Official SDK, request settings, error mapping, fallback handling |
| `llm/offline.py` | Offline provider, which never answers |
| `llm/redaction.py` | Secret masking and the logging filter |
| `llm/__init__.py` | Provider factory |
| `agent/prompts.py` | Fixed system prompt and notices |
| `agent/orchestrator.py` | Controlled tool loop, message checks, patient-data guard, prefetch |
| `agent/evidence.py` | Citation ledger and answer validation |
| `agent/conversations.py` | Session store |
| `agent/__init__.py` | Agent factory |
| `api/app.py`, `api/__main__.py`, `api/__init__.py` | FastAPI app on 127.0.0.1:8100 |

**New: tests and scripts**

| File | Purpose |
|---|---|
| `tests/fake_anthropic.py` | The real SDK with a mocked HTTP transport |
| `tests/test_llm_provider.py` | 22 tests |
| `tests/test_agent.py` | 27 tests |
| `tests/test_api.py` | 17 tests |
| `scripts/live_smoke_test.py` | One paid call; refuses to run without `--i-approve-a-paid-api-call` |

**New: docs:** `AGENT_ARCHITECTURE.md`, `CLAUDE_API_SETUP.md`, `AGENT_TOOLS.md`, `SECURITY.md`, `STAGE_4_REPORT.md`.

**Changed (extension only):**

| File | Change |
|---|---|
| `config.py` | `.env` reading, `anthropic` provider enabled, `Secret`, `AgentConfig` with every limit |
| `tools/base.py` | `ToolRegistry.spec()`; optional per-call `timeout_s` with the source recorder carried into the worker thread; error type `tool_timeout`. Tool behaviour is unchanged. |
| `tests/test_config.py` | `anthropic` is now enabled; tests for `.env` and settings |
| `tests/conftest.py` | `make_agent` fixture |
| `pyproject.toml`, `requirements-dev.lock.txt` | New dependencies; lock file re-frozen |
| `.env.example` | All the new variables, key left empty |
| `README.md`, `healthcare_docs/README.md`, `ENVIRONMENT.md`, `TOOLS.md` | Stage 4 entries |

## 2. Dependencies added

Installed in the extension environment only; nothing was installed in the original project.

| Package | Version | Use |
|---|---|---|
| anthropic | 2.22.0 | The official Claude SDK (built on httpx2) |
| fastapi | 0.168.2 | API (with starlette 1.10.0) |
| uvicorn | 0.58.0 | ASGI server |
| httpx | 0.29.0 | Dev only: FastAPI `TestClient` |
| google-genai | 3.11.1 | Gemini SDK (addendum; Apache-2.0). Brought in google-auth, requests, tenacity, websockets, cryptography and their dependencies |

They also brought in jiter, distro, docstring_parser and sniffio as dependencies.

## 3. API integration status

| Item | Status |
|---|---|
| SDK integration and request shape | Done. Verified against the real SDK's request builder with a mocked transport. |
| Default model | `claude-opus-5-5`, configurable with `AGENT_LLM_MODEL`; effort `medium`; 16k output tokens; prompt caching; refusal fallback `"default"` |
| Error handling | Done; mapping tested for 401, 402, 403, 404, 413, 400, 429 (with Retry-After), 500, 529, timeout and connection failure |
| Offline mode | Done. The real server was started with no key: `/health` and `/provider/status` returned `offline`, chat returned `503 llm_unavailable`, and tools and search worked. |
| Live smoke test | **Not run.** It needs your explicit approval and `ANTHROPIC_API_KEY` in **`healthcare_extension\.env`**, which does not exist yet (see §6). |

## 4. Tests

| Suite | Result |
|---|---|
| Extension, all tests | **278 passed, 1 skipped**, 1 deselected, in 5 min 21 s. The skip is the Stage 2 symlink test, which needs admin rights. The deselected test is the original-integrity test, which fails only because of the two user-added files in §6. |
| `ruff check .` | All checks passed |
| New in Stage 4 | 77 tests: provider 22, agent 27, API 17, config 11 |

### Coverage of the requirement 11 items

| Requirement | Tests |
|---|---|
| API connectivity | Request shape (model, max_tokens, effort, cache_control, fallbacks and beta header); `check=true` through the Models API; SDK retry of a transient 529 |
| Invalid API key | 401 gives `llm_auth_error` (provider, and API returns 502); connectivity check reports it |
| Missing API key | Provider reports offline with a reason; no request is made; `api_key_configured: false` |
| Offline mode | The agent never answers; API chat returns 503 `llm_unavailable`; `/tools` and `/knowledge/search` work offline |
| Natural-language questions and tool selection | A scripted model chooses `compare_aggregation_algorithms`; the real tool runs through the audited registry; its result reaches the model with the matching `tool_use_id` |
| Multiple tool calls | Three parallel calls; all results returned in one message, in order |
| Tool limits | Tool-call cap (third call refused, final round with `tool_choice: none` and a note); round cap; 1 s tool timeout gives `tool_timeout` |
| Permissions | `run_experiment` and `bash` requested by the model are refused and never invoked; the registry rejects write tools |
| Tool argument validation | Invalid arguments come back to the model as `invalid_arguments` with `is_error`; API `/tools` returns 422 |
| RAG citation preservation | Prefetch evidence ids resolve to path, lines and SHA-256, and the SHA-256 matches the real file; row citations from tools are verified; fabricated `FILE#L999` and `K7.E1` are flagged as unverified |
| Insufficient evidence | An off-topic question gives a "found no passage" prefetch notice |
| Conversation history | Append-only prefix, thinking blocks echoed unchanged, sessions isolated, reset and delete, failed and refused turns not committed, turn limit |
| API errors and rate limits | 429 returns `Retry-After` and `retry_after`; 402 credits; 529 overloaded; structured bodies with no traceback |
| Secret redaction | `Secret` repr; redaction patterns; logging filter (formatting kept); no key in any API response or header, audit log or usage log |
| Input security | Patient identifiers rejected before any API call; body over 64 KiB gives 413; unknown fields and bad ids give 422 with no echo of the input; CORS only for localhost:5174 |
| Original integrity | See §5 |

**Defects found and fixed during testing:**
- The log-redaction filter cleared log-record arguments, which broke uvicorn's access-log formatter. It now redacts each argument instead. Found by starting the real server; a regression test was added.
- `GET /conversations/{id}` overwrote the turn count with the history list under the same key. The history is now returned as `history`.

## 5. Original project integrity

Command: `verify_original_integrity.py --provenance --tests`.

| Check | Result |
|---|---|
| Baseline files (Stage 0 manifest) | 2,688 / 2,688 **unchanged**; 0 changed, 0 removed |
| Added files | **2, not created by the agent or by me:** `.env` (285 B, created 2026-12-17 23:49) and `.vscode/settings.json` (44 B, created 23:29) |
| Git | HEAD `2ec1c713…` unchanged. Status shows only `?? .vscode/`; `.env` is ignored by the original's `.gitignore`. |
| Provenance gate | Valid, 567 files; the added files are not source files |
| Original test suite | 385 passed |

The overall check reports **not ok** only because of these two added files. I have not read, moved or deleted them, because the original project is off-limits to changes and `.env` may contain a credential.

## 6. Action needed from you

1. **`D:\SecureFLResearch-main\.env`:** it holds `GEMINI_API_KEY` and `GEMINI_MODEL` (names only were inspected), which is the wrong place. The agent reads only `D:\SecureFLResearch-healthcare\healthcare_extension\.env`.
   - Create that file from `.env.example` with `AGENT_LLM_PROVIDER=gemini`, `GEMINI_API_KEY` and `GEMINI_MODEL` (see `GEMINI_API_SETUP.md`).
   - Then delete or move the `.env` in the original project yourself.
   - Also decide what to do with `.vscode/settings.json`. Until both files are gone, the integrity check stays not ok.
2. **Live smoke test:** after step 1, approve one real call (free-tier quota or billing, depending on the key's plan). Command: `scripts\live_smoke_test.py --i-approve-a-paid-api-call`.

## 7. Limitations

- **No real API call yet.** All behaviour was verified against the real SDK with recorded-format mock responses. Real-model behaviour has not been observed: tool choice, citation discipline and cost.
- **Pattern-based answer checks.** They verify that citations exist and that their line ranges were returned. They do not verify that the cited text supports the claim. Clinical-claim and uncited-number checks are heuristics.
- **Pattern-based patient-data guard.** It catches common identifiers only.
- **Memory only.** Conversations are lost on restart. That is intentional, so no message text is stored.
- **No authentication on the API.** It is bound to localhost only.
- **Abandoned tool calls.** A timed-out tool thread cannot be killed; it is read-only and its result is discarded.
- **No streaming.** Non-streaming requests mean a long answer arrives all at once.
- **Rough cost estimate** ($0.05–0.35 per research question on Opus 5.5), to be measured in the live test.
