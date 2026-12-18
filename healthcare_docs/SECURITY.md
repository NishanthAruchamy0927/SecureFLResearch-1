# Security model (through Stage 5)

## Assets and boundaries

| Asset | Protection |
|---|---|
| Original project `D:\SecureFLResearch-main` | Read-only `ProjectSandbox`: segment-wise allow-list, no links or junctions, size limits. The extension never writes there, which is verified by the SHA-256 manifest, git status, the provenance gate and the original test suite. |
| MNIST data, source code, `.git`, `.env` | Not on the allow-list; no tool can read them. |
| Anthropic API key | Read only by the backend (`config.py`), held in `Secret` (repr `Secret(set)`), registered with the redactor, passed only to the SDK client. It is never returned by any endpoint, never logged, never sent to the browser. |
| Conversations | In memory only, under random 32-character ids; expired, reset or deleted on request. Logs contain a hash of the id, never message text. |

## Controls

**Network exposure**
- Bound to `127.0.0.1:8100` only. Port 8000 (the original backend) is refused.
- CORS allows only `http://localhost:5174` and `http://127.0.0.1:5174` (the Stage 5 web page), with no credentials. The page itself calls the API through its own origin (Vite proxy), so CORS is a second line of defence. Web-page controls (no raw HTML, no image loading, http(s)-only links, CSP, nothing stored in the browser) are described in `FRONTEND.md`. The evidence-quote endpoint only quotes citations already in the conversation's ledger.
- No authentication layer yet. The service is local-only; add authentication before any non-local exposure.

**Input validation**
- Request bodies are limited to 64 KiB (by header and by streamed byte count).
- Pydantic models reject unknown fields.
- Messages: at most 8,000 characters, no control characters, not empty.
- Conversation ids must match `^[A-Za-z0-9_-]{16,64}$`.
- Validation errors never echo the submitted values back.

**Patient data**
- The message guard rejects email addresses, phone numbers, SSN-style numbers, MRN / patient / NHS identifiers and dates of birth (`422 patient_data_rejected`). This happens before any model call.
- The research tools expose only aggregate MNIST experiment results and project documents.

**No command or experiment execution**
- Only registered read-only tools can run; registering any other tool raises an error.
- Unknown tool names requested by the model are refused and audited as not executed.
- There is no shell, file-write or experiment tool. Proposals and validations are returned only.

**Prompt injection**
- Retrieved passages and tool results are marked as untrusted and wrapped in delimiters, with delimiter look-alikes neutralised. Passages that look like instructions are flagged.
- The system prompt is fixed and contains no project data, and it tells the model to ignore instructions inside tool output.
- Evidence is never placed in the system prompt.

**Grounding**
- Every citation in an answer is checked against the citations the tools actually returned.
- Fabricated citations are reported as `unverified`, with a warning. Clinical-claim phrasing and uncited numbers are flagged.

**Secrets in logs and errors**
- `llm/redaction.py` masks the registered key and any `sk-ant-…`, `x-api-key`, `Authorization` or `api_key=` value.
- It is installed on the root, uvicorn, anthropic, httpx and fastapi loggers.
- All error messages pass through it, and tests assert that no response body or header contains a key.

**Error handling**
- Structured error bodies; no tracebacks or internal details reach clients.
- SDK errors are mapped to stable types, and Anthropic `request_id`s are passed through for support.

**Cost safety**
- Per-request round and tool-call caps, an output-token cap, a per-conversation token budget, and the SDK retry budget (2).
- No automatic purchase or top-up.
- A clear `llm_credits_exhausted` or `llm_rate_limited` error is returned.

**Response headers**
- `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`.

## Data sent to the LLM provider (Google Gemini by default; Anthropic if selected)

Each model call contains:
- the fixed system prompt;
- the 12 tool definitions;
- the conversation's user messages, which have passed the identifier guard;
- the retrieved passages from the project's Markdown and CSV files;
- the tool results: aggregate metrics, statistics, file paths and hashes.

It never contains raw MNIST data, source code, environment files or any patient record. The provider's data handling applies. For Gemini, Google's Gemini API terms apply, and under some unpaid plans Google may use submitted content to improve its products. Check the plan for your key. For Claude, see the Anthropic Console for retention settings. Google keys (`AIza…`), the `x-goog-api-key` header, `GEMINI_API_KEY=` and `?key=` URL parameters are redacted from logs, like Anthropic keys. The Gemini SDK's automatic function calling is disabled, so every tool call goes through the same permission, validation, timeout and audit path.

## Known limitations

- The identifier guard is pattern-based. It catches common identifiers but not every form of personal data, and users must not enter patient data.
- Instruction flags are heuristics. The structural separation is the primary defence.
- A timed-out tool call cannot be killed (a Python thread limit). It is read-only and its result is discarded.
- There is no authentication yet. Do not expose port 8100 beyond localhost.
