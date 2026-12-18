# Gemini API setup

The agent's language model is **Google Gemini**, called through Google's official `google-genai` SDK (3.11.1, Apache-2.0). The API key is read only by the backend on 127.0.0.1:8100. It is never sent to a browser, logged or returned by the API. A missing key or model puts the agent in offline mode: tools and knowledge search still work, and chat returns `503 llm_unavailable`.

The Claude provider from the original Stage 4 build is still in the code, but it is not used unless `AGENT_LLM_PROVIDER=anthropic`.

## 1. Credentials

1. Create a key in Google AI Studio (API keys page). Note which Google Cloud project and plan the key belongs to, because quota and billing depend on that.
2. Create **`D:\SecureFLResearch-healthcare\healthcare_extension\.env`** by copying `.env.example`. The agent reads only this file and the real environment. It does **not** read `D:\SecureFLResearch-main\.env`.
3. Set three lines:

   ```
   AGENT_LLM_PROVIDER=gemini
   GEMINI_API_KEY=<your key>
   GEMINI_MODEL=<model id from AI Studio>
   ```

   - There is **no built-in default model**. Use the exact model id that AI Studio lists for your key. If you set `AGENT_LLM_MODEL`, it overrides `GEMINI_MODEL`.
   - Choose a model that supports function calling, because the agent works through tools.
4. `.env` is git-ignored. Never paste the key into chat, code, issues or the frontend.

The SDK can also read `GOOGLE_API_KEY` or `GEMINI_API_KEY` from the environment by itself. The agent does not rely on that: it passes the key from its own settings explicitly.

## 2. Settings that apply to Gemini

| Variable | Default | Meaning |
|---|---|---|
| `GEMINI_MODEL` / `AGENT_LLM_MODEL` | none | Model id; required |
| `AGENT_LLM_MAX_OUTPUT_TOKENS` | 16000 | `maxOutputTokens` per call. Thinking tokens count against it on thinking models. |
| `AGENT_LLM_TIMEOUT_S` | 120 | HTTP timeout per call |
| `AGENT_LLM_MAX_RETRIES` | 2 | SDK retries on 429/500/502/503/504 (attempts = retries + 1) |
| `AGENT_MAX_LLM_ROUNDS`, `AGENT_MAX_TOOL_CALLS`, `AGENT_TOOL_*`, `AGENT_MAX_*`, `AGENT_RAG_PREFETCH*` | see `.env.example` | Agent loop and conversation limits; the same for every provider |

`AGENT_LLM_EFFORT`, `AGENT_LLM_FALLBACKS` and `AGENT_ANTHROPIC_AUTH` apply only to Claude and are ignored for Gemini.

## 3. How the requests look

- One `generateContent` call per agent round, on API version `v1beta`, with the key in the `x-goog-api-key` header (never in the URL).
- `systemInstruction` carries the fixed system prompt, and `tools` carries the 12 read-only tool declarations (JSON Schema).
- Automatic function calling in the SDK is **disabled**. The agent's own loop validates, permits, times out and audits every call. On the last round, or when the tool cap is reached, the function-calling mode is set to `NONE`, so the model must answer.
- Gemini replies are stored in the conversation exactly as returned, including thought signatures, and sent back unchanged on the next round. Gemini needs those signatures for multi-step function calling.
- Finish reasons are mapped as follows:
  - `MAX_TOKENS` becomes a truncated answer;
  - `SAFETY`, `PROHIBITED_CONTENT`, `BLOCKLIST`, `SPII`, `RECITATION` and a blocked prompt become a refusal, which is not committed to the history.
- Token usage is logged to `var/audit/llm_usage.jsonl` with prompt, cached and output (plus thinking) token counts, never message text.

## 4. Start and check

```powershell
cd D:\SecureFLResearch-healthcare\healthcare_extension
.venv\Scripts\python.exe -m securefl_agent.api
# in another terminal:
curl http://127.0.0.1:8100/health
curl "http://127.0.0.1:8100/provider/status"            # no network call
curl "http://127.0.0.1:8100/provider/status?check=true" # one model-metadata request, no tokens
```

`/provider/status` shows `provider: gemini`, the model, `api_key_configured` (true or false, never the key) and, when offline, the reason.

## 5. Live smoke test (one real call, needs approval)

```powershell
.venv\Scripts\python.exe scripts\live_smoke_test.py --i-approve-a-paid-api-call
```

- One research question, at most 3 rounds, 3 tool calls and 2,000 output tokens.
- It uses the free-tier quota or the key's billing, depending on your plan. The script prints usage but no cost estimate for Gemini.

## 6. Troubleshooting

| Error type | Likely cause |
|---|---|
| `llm_unavailable` with reason "GEMINI_API_KEY is not set" / "GEMINI_MODEL is not set" | The `.env` is missing, in the wrong folder, or incomplete |
| `llm_auth_error` | Key invalid or revoked (`API_KEY_INVALID`) |
| `llm_permission_denied` | The key's project lacks access to the API or model (403) |
| `llm_model_not_found` | Wrong `GEMINI_MODEL`, or the model is not available to this key |
| `llm_rate_limited` | Requests per minute exceeded; `retry_after` is given when Google provides it |
| `llm_credits_exhausted` | Quota or billing limit reached (429 mentioning quota or billing). The agent never buys credits or raises limits. |
| `llm_overloaded` | 5xx from Google after the SDK's retries |
| `llm_timeout` / `llm_network_error` | No connection, proxy, or a slow response; check `AGENT_LLM_TIMEOUT_S` |

## Data leaving the machine

Each Gemini call sends the following to Google:
- the system prompt and the tool definitions;
- the user's messages, after the patient-identifier guard;
- retrieved project passages;
- aggregate tool results.

No raw dataset, source code, `.env` content or patient record is sent. Google's Gemini API terms apply. Under some unpaid plans, Google may use submitted content to improve its products, so check the terms for your key's plan before entering anything sensitive. This is a research prototype, not a clinical system.
