# Claude API setup (optional provider)

> The default provider is now Google Gemini; see `GEMINI_API_SETUP.md`. This page applies only with `AGENT_LLM_PROVIDER=anthropic`.

The agent works without any key, in offline mode: the tools and knowledge search are available but there is no conversation. To enable conversation, give the **backend** access to the Anthropic API.

## 1. Credentials

There are two options. Never paste a key into a chat, an issue, the frontend or code.

**A. API key in `.env`** (the default, `AGENT_ANTHROPIC_AUTH=api_key`):

```powershell
cd D:\SecureFLResearch-healthcare\healthcare_extension
copy .env.example .env      # if .env does not exist yet
notepad .env
```

Set these two lines:

```
AGENT_LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=<your key from the Anthropic Console>
```

- The file must be **`D:\SecureFLResearch-healthcare\healthcare_extension\.env`**. A `.env` anywhere else, for example in the original project, is not read.
- Windows Notepad may save the file as `.env.txt`. Check with `dir /a .env*`.
- `.env` is git-ignored. Real environment variables override values in `.env`.

**B. Anthropic Console sign-in instead of a key** (`AGENT_ANTHROPIC_AUTH=profile`):
1. Run `ant auth login` yourself, in your own terminal. This is a Claude Console account, separate from claude.ai.
2. Set `AGENT_LLM_PROVIDER=anthropic` and `AGENT_ANTHROPIC_AUTH=profile` in `.env`. The SDK then uses that sign-in profile.

> If Claude Code warns that its own `/login` is expiring or has ended, run `/login` first. Otherwise Claude Code can switch to this Console sign-in without asking, which sends the conversation so far to the Console organisation and bills it.

## 2. Model and cost settings (in `.env`)

| Variable | Default | Notes |
|---|---|---|
| `AGENT_LLM_MODEL` | `claude-opus-5-5` | Opus 5.5 is $4 / $20 per million input/output tokens. `claude-sonnet-5-5` ($2 / $10) and `claude-haiku-5-5` ($0.10 / $0.50) are cheaper. |
| `AGENT_LLM_EFFORT` | `medium` | `low` to `max`. Lower means fewer thinking tokens and lower cost. `none` omits the setting. |
| `AGENT_LLM_MAX_OUTPUT_TOKENS` | 16000 | Output tokens per model call, including thinking |
| `AGENT_MAX_LLM_ROUNDS` / `AGENT_MAX_TOOL_CALLS` | 6 / 12 | Per request |
| `AGENT_MAX_TOKENS_PER_CONVERSATION` | 600000 | Hard budget per conversation |
| `AGENT_RAG_PREFETCH` | true | Adds about 2–4k input tokens per turn of local evidence |
| `AGENT_LLM_FALLBACKS` | true | If the model declines, the API retries once on Anthropic's recommended fallback model. The response reports the model that answered. |
| `AGENT_LLM_TIMEOUT_S` / `AGENT_LLM_MAX_RETRIES` | 120 / 2 | The SDK's retry budget |

**Rough cost** (an estimate, not measured): a question that takes 2–4 tool rounds on Opus 5.5 is roughly $0.05–0.35. Prompt caching lowers repeat costs. Every model call's token usage is logged to `healthcare_extension/var/audit/llm_usage.jsonl` and returned in each response.

**Credits:** the agent never buys credits. When credits or a spend limit run out, the API returns `llm_credits_exhausted` (HTTP 402) with instructions. On a rate limit it returns `llm_rate_limited` (429) with `Retry-After`. Automatic credit reload is a Console billing setting; this project does not enable it.

## 3. Start and check

```powershell
cd D:\SecureFLResearch-healthcare\healthcare_extension
.\.venv\Scripts\python.exe -m securefl_agent.api                 # http://127.0.0.1:8100
# in another terminal:
curl http://127.0.0.1:8100/health
curl "http://127.0.0.1:8100/provider/status?check=true"         # Models API; uses no tokens
curl -X POST http://127.0.0.1:8100/agent/chat -H "content-type: application/json" ^
     -d "{\"message\": \"How does Multi-Krum select client updates?\"}"
```

`/provider/status` shows `api_key_configured: true/false` and never the key itself.

## 4. Live smoke test (paid, about one cent to a few cents)

Run this only after approval:

```powershell
.\.venv\Scripts\python.exe scripts\live_smoke_test.py --i-approve-a-paid-api-call
```

It asks one short question, limited to 3 rounds, 3 tool calls, 2,000 output tokens and low effort. It prints the answer, tool activity, citation check, token usage and an estimated cost.

## 5. Troubleshooting

| Error type | Meaning and fix |
|---|---|
| `llm_unavailable` | Offline: the provider is `offline`, or the key is missing. Check `.env` location and contents and `/provider/status`. |
| `llm_auth_error` | The key was rejected (401). Create a new key in the Console. |
| `llm_permission_denied` | The key's workspace does not allow this model or feature (403). |
| `llm_model_not_found` | Wrong `AGENT_LLM_MODEL`, or the model is not available to the organisation. |
| `llm_credits_exhausted` | Add credits or raise the spend limit in the Console. |
| `llm_rate_limited` | Wait for `Retry-After`. |
| `llm_overloaded`, `llm_timeout`, `llm_network_error` | Temporary; retry later. |
