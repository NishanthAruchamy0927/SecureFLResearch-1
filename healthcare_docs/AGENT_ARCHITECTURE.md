# Agent architecture (Stage 4)

The SecureFL Research Agent is a conversational research assistant. Its language model sits behind a provider-independent interface. **Google Gemini** (`llm/gemini_provider.py`, see `GEMINI_API_SETUP.md`) is the configured provider; the Anthropic Claude provider described in parts of this document stays available with `AGENT_LLM_PROVIDER=anthropic`. The orchestrator stores history in one neutral, Messages-style format, and each provider translates it. Gemini replies are kept verbatim, thought signatures included, in a `gemini_content` block. It uses the 12 read-only research tools from Stages 2–3 and the local knowledge index. It runs on the researcher's machine as a FastAPI service on `127.0.0.1:8100`.

> **Research prototype on MNIST.** It is not a clinical system. It does not diagnose and it does not run experiments.

## 1. Components

```
 client ──HTTP──► api/app.py (FastAPI, 127.0.0.1:8100)
                    │  body limit · validation · structured errors · CORS (localhost:5174)
                    ▼
               agent/orchestrator.py  ResearchAgent.chat()
                    │  message checks · RAG prefetch · tool loop · limits · answer validation
        ┌───────────┼────────────────────────────┬──────────────────────────┐
        ▼           ▼                            ▼                          ▼
 llm/ (provider)  tools/ ToolRegistry.invoke   agent/evidence.py       agent/conversations.py
 Anthropic SDK    12 read-only tools,           citation ledger,        in-memory sessions,
 or offline       audit log, timeouts           answer checks           append-only history
                    │
                    ▼
   ProjectSandbox (read-only) ──► D:\SecureFLResearch-main     rag/ (local index, Stage 3)
```

| Module | Role |
|---|---|
| `config.py` | Settings from the environment and `healthcare_extension/.env`. The API key is held in `Secret`, which never prints its value. Defines every limit. |
| `llm/base.py` | Provider interface (`LLMProvider.complete`), normalised `LLMResponse`, and the error taxonomy. |
| `llm/anthropic_provider.py` | The official `anthropic` SDK (2.22.0). One non-streaming `messages.create` per round, with SDK retries only, effort, prompt caching and refusal fallback. Maps errors. |
| `llm/offline.py` | Offline mode. It never produces an answer. |
| `llm/redaction.py` | Masks secrets in logs, error messages and responses. |
| `agent/prompts.py` | The fixed system prompt and the fixed notices. |
| `agent/orchestrator.py` | The controlled tool loop. |
| `agent/evidence.py` | Citation ledger and answer validation. |
| `agent/conversations.py` | Session store: in memory, isolated, with expiry. |
| `api/app.py`, `api/__main__.py` | HTTP API; `python -m securefl_agent.api` starts it. |

## 2. One chat turn

1. **Validate the message.**
   - The message is NFC-normalised and checked: not empty, at most `AGENT_MAX_MESSAGE_CHARS` (8,000), no control characters.
   - The **patient-data guard** rejects messages containing email addresses, phone numbers, SSN-style identifiers, MRN / patient / NHS numbers or dates of birth. Rejection happens **before** anything is sent anywhere.
2. **Offline check.** In offline mode the agent returns `llm_unavailable` and never makes up an answer.
3. **Get the conversation.** It is looked up or created. Only one request may run per conversation at a time; a second one gets `conversation_busy`. Turn and token limits are checked here.
4. **Prefetch evidence** (`AGENT_RAG_PREFETCH`, on by default).
   - `search_knowledge_base` runs locally on the question, through the registry, so it is audited.
   - The passages are attached to the user turn after the question. Each sits in `<<<EVIDENCE id=K1.E1 path=… lines=… sha256=…>>>` delimiters, under a header saying it is untrusted data.
   - When nothing passes the relevance threshold, the turn says so instead.
5. **Tool loop.** Each round calls the provider with the system prompt, the history and the 12 tool definitions.
   - `tool_use` blocks are executed through `ToolRegistry.invoke`. The registry validates arguments with pydantic (unknown fields are rejected), applies the per-tool timeout, records sources and writes the audit log.
   - All results of one round go back in **one** user message, as `tool_result` blocks. Failures are sent with `is_error: true` and are never dropped.
   - **Permission check:** a tool runs only if it is registered **and** read-only. The registry refuses to register anything else, so there is no command or experiment execution.
   - **Limits:** `AGENT_MAX_LLM_ROUNDS` (6) and `AGENT_MAX_TOOL_CALLS` (12) apply per request. Calls over the limit are answered "not executed". The last allowed round is sent with `tool_choice: none` and a note to answer from the evidence already gathered. The tool list is unchanged on that round, so the cached prefix still matches.
   - **Stop reasons:**
     - `end_turn`: the answer.
     - `max_tokens`: reported as `truncated`; tool calls in a truncated response are not executed.
     - `refusal`: reported as `refused`, and the turn is not committed.
6. **Validate the answer** (`agent/evidence.py`).
   - Every `K#.E#` id and every `FILE#Lx[-Ly]` in the answer is checked against the ledger, which holds what the tools actually returned in this conversation.
   - Unknown citations are listed as `unverified` and produce a warning.
   - Numbers without a verified citation produce a warning.
   - Sentences that look like clinical claims and are not negated produce a warning.
   - The answer text is **never** rewritten.
7. **Commit.** The complete turn is appended to the conversation history. A turn that failed with an API error, or was refused, is not committed, so the history never contains a dangling tool call.

### Response (`POST /agent/chat`)

| Field | Meaning |
|---|---|
| `answer`, `status` | The answer, and one of `complete`, `truncated`, `incomplete`, `refused` |
| `generated_by` | `provider`, `requested_model`, `served_models`, `fallback_used` |
| `tool_activity[]` | For each tool call: tool, arguments (redacted), ok, `error_type`, sources, duration, round; the prefetch is included |
| `citations[]` | Verified citations, each with path, lines and SHA-256 of the source file |
| `validation` | `verified`, `unverified`, `grounded` and warnings |
| `evidence_prefetch` | What the automatic retrieval found |
| `usage` | Tokens for the turn and the conversation, LLM calls, tool calls |
| `limits_hit`, `warnings`, `request_ids` | Limits reached, warnings, and the Anthropic request ids for support |
| `notice` | The research-prototype disclaimer |

## 3. Claude request settings

| Setting | Value |
|---|---|
| Model | `AGENT_LLM_MODEL`, default `claude-opus-5-5`. It is a configuration default, not hard-coded. |
| Thinking | The model default: adaptive on current models. Earlier reasoning blocks are passed back unchanged. |
| Effort | `output_config.effort` = `AGENT_LLM_EFFORT` (default `medium`; `none` omits it) |
| Output limit | `max_tokens` = `AGENT_LLM_MAX_OUTPUT_TOKENS` (16,000) |
| Prompt caching | Top-level `cache_control: ephemeral`. The system prompt and tool list are fixed, so repeat requests read them from the cache. |
| Refusal fallback | `fallbacks: "default"` with beta `server-side-fallback-2026-07-01` (`AGENT_LLM_FALLBACKS`). The model that served each turn is reported, and after a mid-output fallback the declined attempt's blocks are not echoed back. |
| Timeout and retries | `AGENT_LLM_TIMEOUT_S` (120 s). The SDK's own `max_retries` (2) is the only retry. |
| Tools | `tool_choice` is `auto`; forced tool choice is not used, since current models reject it. |

## 4. Context management

- The history is append-only; earlier turns are never edited or trimmed. Current Claude models check that their earlier reasoning blocks come back unchanged, so silent trimming could cause rejected requests.
- Instead, a conversation has hard limits. When one is reached the API returns `conversation_limit` and the user resets the conversation or starts a new one.

  | Limit | Default |
  |---|---|
  | Turns (`AGENT_MAX_TURNS`) | 30 |
  | Tokens (`AGENT_MAX_TOKENS_PER_CONVERSATION`) | 600k |
  | Tool-result size (`AGENT_TOOL_RESULT_MAX_CHARS`) | 24,000 characters; longer results are truncated with a note to narrow the arguments |

- Conversations live in memory only. They expire after `AGENT_CONVERSATION_TTL_MIN` (120 min) of inactivity, with at most `AGENT_MAX_CONVERSATIONS` (100) open.

## 5. Offline mode

The agent runs offline when `AGENT_LLM_PROVIDER=offline`, or when the provider is `anthropic` but no key is set.
- The server starts normally.
- `/health` and `/provider/status` report `offline` and the reason.
- `/tools/{name}`, `/tools` and `/knowledge/search` work.
- `/agent/chat` returns `503 llm_unavailable`, with a message saying that conversational reasoning is unavailable.

No response is ever generated without the LLM.

## 6. HTTP API

| Method and path | Purpose |
|---|---|
| `GET /health` | Liveness, LLM mode, whether the knowledge index is built |
| `GET /provider/status[?check=true]` | Provider, model, effort, limits, whether a key is configured (never its value). `check=true` calls the Models API, which uses no tokens. |
| `POST /agent/chat` | `{"message", "conversation_id"?}` → answer with evidence (see above) |
| `POST /conversations` | Create a conversation |
| `GET /conversations/{id}` | Summary and history (text, tool activity, validation) |
| `GET /conversations/{id}/activity` | All tool activity and token usage |
| `GET /conversations/{id}/evidence?cite=` | Stage 5: the exact lines behind a citation that a tool returned in this conversation (ledger-checked, read-only sandbox, at most 80 lines, with a file-unchanged check); anything else is `404 evidence_not_found` |
| `POST /conversations/{id}/reset` | Clear history, evidence ledger and usage |
| `DELETE /conversations/{id}` | Delete the conversation |
| `GET /tools`, `POST /tools/{name}` | List tools, or call one directly; works offline |
| `POST /knowledge/search` | Knowledge-base search; works offline |
| `GET /docs` | OpenAPI UI |

Errors always have the form `{"error": {"type": "...", "message": "...", "retry_after"?, "request_id"?}}`.

| HTTP status | Error types |
|---|---|
| 400 | `invalid_request` |
| 402 | `llm_credits_exhausted` |
| 404 | `conversation_not_found`, `unknown_tool`, `not_found` |
| 409 | `conversation_busy`, `conversation_limit`, `index_mismatch` |
| 413 | `request_too_large` |
| 422 | `invalid_request` (schema), `invalid_arguments`, `patient_data_rejected` |
| 429 | `llm_rate_limited` (with a `Retry-After` header), `too_many_conversations` |
| 502 | `llm_auth_error`, `llm_bad_request`, `llm_model_not_found`, `llm_network_error` |
| 503 | `llm_unavailable`, `llm_overloaded` |
| 504 | `llm_timeout`, `tool_timeout` |

## 7. Design decisions

- **Hosting the loop ourselves instead of Managed Agents or the SDK tool runner.** The tools read local files read-only, and offline mode is required. Every tool call also needs a permission check, a timeout, audit logging and per-request caps, and a manual loop is the documented pattern for that.
- **Non-streaming requests.** The Stage 5 web page shows an elapsed-time indicator while waiting, and output per round is limited to 16k tokens, well inside the SDK's HTTP timeouts. Streaming can be added with the frontend.
- **Evidence ids unique per conversation (`K<search>.E<rank>`).** Citations from different searches cannot collide, and every id resolves to one passage, file, line range and SHA-256.
