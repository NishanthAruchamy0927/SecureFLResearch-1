# healthcare_frontend: SecureFL Agent workspace

A chat web page for the SecureFL Research Agent. It uses React 19, Vite 8 and TypeScript 7, the same versions as the original dashboard. It runs on **http://127.0.0.1:5174**, and the agent API runs on port 8100.

> Research prototype on MNIST, not a clinical system. Do not enter patient data.

## Run

You need two terminals.

```powershell
# 1. the agent server (port 8100)
cd D:\SecureFLResearch-healthcare\healthcare_extension
.venv\Scripts\python.exe -m securefl_agent.api

# 2. the web page (port 5174)
cd D:\SecureFLResearch-healthcare\healthcare_frontend
npm install        # first time only
npm run dev
```

Then open http://127.0.0.1:5174.

## Check

```powershell
npm run typecheck
npm test           # 21 tests, mocked API; no server and no Gemini quota needed
npm run build      # production build in dist/, with a strict Content Security Policy
npm run preview    # serves dist/ on 5174 with the same /api proxy
```

## Pages

- **Research chat**
  - Conversations, with answers formatted as Markdown.
  - Citation chips: green means the backend verified the citation; amber means no tool returned it.
  - Clicking a chip shows the exact quoted lines, with a check that the file hasn't changed since the tool read it.
  - Warnings appear under each answer.
  - The activity panel shows tools, sources, timing and tokens.
  - On a quota or rate-limit error, a retry countdown runs.
- **Knowledge search:** direct search of the local index, with no Gemini call.
- **Status:** model and key state (never the key itself), index, limits, and the 12 tools.

## Structure

```
src/api.ts                 typed client for /api (Vite forwards it to 127.0.0.1:8100); error explanations
src/types.ts               backend response shapes
src/citations.ts           citation normal form and verification lookup (same rules as the backend)
src/components/Answer.tsx  safe Markdown rendering and citation chips
src/components/EvidencePanel.tsx, ActivityPanel.tsx
src/pages/ChatPage.tsx, SearchPage.tsx, StatusPage.tsx
src/styles.css             design tokens copied from the original frontend/src/styles.css
src/test/                  vitest + Testing Library tests with a stubbed fetch
```

Nothing is imported from the original project's `frontend/`, and nothing in it is changed. Design and security notes are in `../healthcare_docs/FRONTEND.md`.
