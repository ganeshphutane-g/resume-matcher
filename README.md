# Resume Matcher

Upload resumes, paste a job description, and get a ranked shortlist of your own candidates, with the evidence
behind every score. Several companies (orgs) share the app; each sees only its own data.

## Documents

| Document | What's in it |
|---|---|
| [docs/DESIGN.md](docs/DESIGN.md) ([HTML with diagrams](docs/DESIGN.html)) | Architecture, tech stack, AI choice, tokens and cost, data model, every flow, queue, scaling, trade-offs, measured results |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Every line of the brief → where it's built → the test or measurement that proves it |
| [docs/DEFENCE.md](docs/DEFENCE.md) | 33 likely interview questions with short answers |
| [docs/DEMO.md](docs/DEMO.md) | 8-minute demo runbook, plus what to do if something goes wrong |

## Stack

React (Vite) · Python + FastAPI · PostgreSQL + pgvector · Google Gemini (3.1 Flash-Lite + gemini-embedding-001)

## Run it

1. Start the database (Docker / Colima):
   ```bash
   docker compose up -d db
   ```
2. Put your Gemini key in `.env` (never commit it):
   ```
   GEMINI_API_KEY=...
   ```
   `.env` also needs `ENCRYPTION_KEY` and `HASH_SECRET`; see `.env.example`.
3. Install, build the React app, create the demo orgs and sample resumes:
   ```bash
   uv sync && (cd frontend && npm install && npm run build) && uv run python -m backend.seed
   ```
4. Start everything (API + background worker) with one command, then open http://localhost:8000:
   ```bash
   uv run uvicorn backend.main:app --port 8000
   ```

No Gemini key yet? Start with `AI_PROVIDER=fake` to use a rule-based stand-in (for trying the screens only; it is
not a real AI and the header shows "offline demo").

For React development with hot reload: `cd frontend && npm run dev` (opens on :5173 and talks to the API on :8000).

## Demo organisations

| Org | Key |
|---|---|
| Acme Recruiting | `acme-demo-key` |
| Globex Talent | `globex-demo-key` |

Login is out of scope in the brief, so the org key stands in for it.

## Tests

```bash
uv run pytest -q
```

58 tests. They use a separate database (`matcher_test`) and the stand-in AI, so they are fast and free.

## Folders

```
backend/   main.py (API) · worker.py (background queue) · ingest.py (build the library) · search.py
           validate.py (file checks) · redact.py · ai.py (Gemini) · prompts.py · scoring.py · criteria.py
           db.py · schema.sql · security.py · files.py · routes/ (library, roles, share)
frontend/  src/pages: Library, Roles (criteria + search), Results, Shared (hiring manager), Audit
tests/     unit tests, queue tests, end-to-end flow tests
docs/      DESIGN.md, DESIGN.html, diagrams/
```

## Load test

```bash
uv run python -m backend.bench
```

This uses its own database (`matcher_bench`) and a slow, flaky stand-in AI, never the Gemini quota. It seeds 5,000 + 300 resumes, then measures:
- retrieval time;
- a burst of 35 searches;
- a warm re-run;
- a worker killed mid-search.

Results go to `data/bench/simple-results.json`; the numbers are in DESIGN.md §15.

## Scaling up

Extra workers are the same code started on its own:

```bash
uv run python -m backend.worker
```

Workers share the queue safely (row locks with `SKIP LOCKED`). To run the API without its built-in worker, set
`RUN_WORKER=false`.
