# Stage 5 report: SecureFL Agent web page

**Status:** built and tested with a mocked API. It was checked end to end against the real agent server without making a Gemini call. A hands-on browser check with a real question is left to the researcher, because each question uses Gemini quota.

**Scope kept:**
- no streaming, logins or saved history;
- no clinical features;
- no experiments run;
- nothing in the original project read beyond the existing read-only tools, and nothing written to it.

Design and security: `FRONTEND.md`. Usage: `healthcare_frontend/README.md`.

## 1. Files

**New web page: `healthcare_frontend/`**
- **Project files:** `package.json` and `package-lock.json`; `vite.config.ts` (port 5174 strict, proxy `/api` to 127.0.0.1:8100, CSP for builds, vitest config); `tsconfig.json`; `index.html`.
- **`src/api.ts`:** typed client and plain-language error explanations.
- **`src/types.ts`:** backend response shapes.
- **`src/citations.ts`:** the citation normal form, identical to the backend validator.
- **`src/components/`:** `Answer.tsx` (safe Markdown and citation chips), `EvidencePanel.tsx`, `ActivityPanel.tsx`.
- **`src/pages/`:** `ChatPage.tsx`, `SearchPage.tsx`, `StatusPage.tsx`.
- **`src/App.tsx`, `src/main.tsx`, `src/styles.css`:** the styles use design tokens copied from the original dashboard; nothing is imported from it.
- **`src/test/`:** setup, fixtures, `answer.test.tsx`, `api.test.ts`, `chat.test.tsx`.

**Backend addition: `healthcare_extension/`**
- **`agent/orchestrator.py`:** `ResearchAgent.quote_evidence()` and `EvidenceNotFound` (`evidence_not_found`, 404).
- **`agent/evidence.py`:** exports `FILE_CITE`.
- **`api/app.py`:** `GET /conversations/{id}/evidence?cite=`.
- **`tests/test_api.py`:** two tests for the endpoint (quotes, refusals, path tricks, changed-file detection).

**Docs**
- New: `FRONTEND.md` and this report.
- Updated: `README.md`, `healthcare_docs/README.md`, `AGENT_ARCHITECTURE.md` (endpoint row), `SECURITY.md` (now through Stage 5), `healthcare_frontend/README.md`.

## 2. Dependencies

All are installed only in `healthcare_frontend/node_modules`, which is git-ignored. Nothing was installed in the original project.

| Package | Version | Use | Licence |
|---|---|---|---|
| react, react-dom | 19.3.1 | UI (same as original) | MIT |
| vite, @vitejs/plugin-react, typescript | 8.4.1, 6.3.1, 7.0.2 | Build (same as original) | MIT, MIT, Apache-2.0 |
| lucide-react | 1.87.0 | Icons (same as original) | ISC |
| react-markdown, remark-gfm | 10.1.0, 4.0.1 | Answer formatting, raw HTML disabled | MIT |
| vitest, @testing-library/react, jsdom | 4.1.12, 16.3.3, 29.1.1 | Dev only: tests | MIT |

Every package in the runtime tree is MIT, ISC, Apache-2.0 or BSD-3-Clause, except `lightningcss` (MPL-2.0). That is a Vite build tool and is not shipped in the page.

## 3. Tests

**Frontend: 21 passed** with `npm test`, using a stubbed `fetch`.
- **Rendering of model output:**
  - citations become chips with the backend's verdict;
  - no raw HTML, scripts or event handlers;
  - images are never loaded;
  - only http(s) links survive, and they carry `noreferrer`;
  - citations inside code are left alone;
  - tables render.
- **Citation normal form:** 5 cases.
- **API client:**
  - structured errors and `retry_after` are mapped;
  - an unreachable server gives a clear error;
  - requests go only to `/api`, without credentials, carry only the message, and have no key or authorization header.
- **Chat page:**
  - question, answer, activity panel and quoted evidence;
  - unverified citations are explained and never fetched;
  - follow-up questions reuse the conversation id;
  - the quota error shows a countdown and the retry button stays disabled;
  - the patient-data rejection is shown without a retry;
  - chat is disabled when offline;
  - the banner is always visible;
  - conversations survive switching pages.

**Type-check and build:** `tsc -b` is clean. `vite build` succeeds (418 kB JS, 129 kB gzipped), and the Content Security Policy is present in `dist/index.html`.

**Backend:**
- 164 passed and 1 skipped (a symlink test that needs admin) across the API, agent, Gemini, Claude-provider, config, security and sandbox tests. That includes the 2 new evidence tests. Ruff is clean.
- The 3 tests that use the real knowledge index (prefetch citations, offline mode with tools and search, insufficient evidence) also **passed**, in 56 s.

## 4. End-to-end check (real servers, no Gemini call)

The agent server (8100) and the web page's dev server (5174) were started together, then stopped afterwards.

| Check | Result |
|---|---|
| Page served on 5174 | `<title>SecureFL Research Agent</title>` |
| `/api/health` through the proxy | 200, `content-type: application/json; charset=utf-8`, `llm_mode: online`, index built |
| `/api/provider/status` | `provider: gemini`, model set, `api_key_configured: true` |
| `/api/knowledge/search` | Results with citations |
| `/api/conversations/nope/evidence` | `404 conversation_not_found` |
| Key in `/health`, `/provider/status`, `/tools` responses | Not present |

## 5. Original project integrity

`verify_original_integrity.py --provenance` returned `ok: true`:
- no files added, changed or removed;
- HEAD `2ec1c713…` unchanged;
- provenance valid (567 files);
- `git status` clean.


## 6. Limitations

- **No streaming.** Answers appear after about 10 to 30 s, with an elapsed-time indicator.
- **Not tested in a real browser by automation.** Component tests use jsdom. The researcher should do one manual check.
- **Memory only.** Conversations live in the tab and in server memory; restarting the server empties them, and the page then says so.
- **No authentication.** Both servers bind to 127.0.0.1. Do not expose them.
- **Citation chips reflect the backend's checks.** Those checks confirm that a citation was returned by a tool and show its exact lines. They do not prove that the quoted lines support the sentence; the reader judges that.
- **CSP only in production builds** (`npm run build` / `npm run preview`). Vite's dev mode needs an inline script.
