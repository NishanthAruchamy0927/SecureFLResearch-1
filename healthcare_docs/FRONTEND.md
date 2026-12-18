# Frontend (Stage 5): SecureFL Agent workspace

`healthcare_frontend/` is a single-page app (React 19, Vite 8, TypeScript 7) on `127.0.0.1:5174`. It is a client of the agent API on `127.0.0.1:8100` and has no logic of its own for answering, citing or calling tools. The backend decides everything; the page only displays it.

## Data flow

```
browser (5174) ──/api/*──▶ Vite dev/preview server ──proxy, /api stripped──▶ agent API (8100) ──▶ Gemini
```

- The browser talks only to its own origin. The proxy forwards `/api` to the backend, so no CORS request is made. The backend's CORS allow-list for 5174 stays as a second line.
- **The Gemini key stays in the backend.** No request from the page carries a key or an `Authorization` header (tested), and no backend response contains the key (checked by hand against the running server).

## What the page shows

| Area | Source |
|---|---|
| Answer text | `answer` from `POST /agent/chat`, rendered as Markdown |
| Citation chips | Citations in the text. Green if the backend listed them as verified (`validation.verified` / `citations`), amber if listed as unverified, grey otherwise. The page uses the backend validator's normal form (`path#L5-L9`). |
| Quoted evidence | `GET /conversations/{id}/evidence?cite=…` (new in Stage 5; see below). Unverified citations are never fetched; the page explains why. |
| Answer badges and warnings | `status`, `validation.grounded`, `warnings`, `seconds`, `usage.turn.total_tokens` |
| Activity panel | `tool_activity`, `generated_by`, `limits_hit`, `usage` |
| Errors | The backend's `{"error": {type, message, retry_after}}`. Each type has a plain title. `retry_after` drives a countdown that blocks the retry button until it ends. |
| Status page | `/health`, `/provider/status`, `/tools`; optional `/provider/status?check=true` (model metadata, no tokens) |
| Knowledge search | `POST /knowledge/search` (local index, no Gemini call) |

Status is polled every 30 s with `/health` and `/provider/status`, which never call Gemini. A chat request is the only action that uses Gemini quota.

## Backend addition: evidence quotes

`GET /conversations/{id}/evidence?cite=K1.E2` or `?cite=FINAL_RESULTS.csv#L22`:

- **What it quotes:** only a citation already in that conversation's citation ledger, meaning a knowledge passage or a file line range that a tool returned. Anything else returns `404 evidence_not_found`, including other files, other ranges and path tricks (tested). It cannot be used to read arbitrary files.
- **How it reads:** through the same read-only, allow-listed sandbox as the tools, at most 80 lines per quote.
- **Integrity check:** it returns the file's current SHA-256 next to the hash recorded when the tool read it (`unchanged: true/false`).

## Rendering model output safely

Answers come from a language model that has read project files, so they are treated as untrusted:

- **Raw HTML** in the answer is not rendered (`skipHtml`). There are no scripts, event handlers or HTML tags (tested).
- **Images are never loaded.** Their alt text is shown instead. A prompt-injected image URL could otherwise send data to another server just by being displayed (tested).
- **Links:** only `http(s)` links are kept, opening in a new tab with `noopener noreferrer`. `javascript:` and `data:` URLs are removed (tested).
- **Citations inside code** are left as text.
- **Production builds** add a strict Content Security Policy: only `self` for scripts, connections, fonts and frames; `object-src 'none'`; `form-action 'none'`. Dev mode omits it because Vite's hot reload needs an inline script.

## Privacy

- **Nothing is stored in the browser:** no localStorage, sessionStorage or cookies. Conversations exist in React state and in the server's memory only; closing the tab or restarting the server forgets them.
- **Deleting** a conversation in the page also deletes it on the server.
- **No external requests:** no fonts, analytics or CDNs. Fonts fall back to system fonts, as in the original dashboard.
- **Patient-data warnings:** the input box says not to enter patient data, and the backend's identifier guard rejects common identifiers. The page shows that rejection without offering a retry.

## Limits

- **No streaming.** An answer appears all at once, after about 10 to 30 s, with an elapsed-time indicator.
- **No authentication.** The servers bind to 127.0.0.1 only. Do not expose ports 5174 or 8100.
- **Not tested in a real browser by automation.** The component tests run in jsdom, and a manual check in a browser is part of the Stage 5 handover.
