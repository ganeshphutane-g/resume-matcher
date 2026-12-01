# Demo runbook

An 8-minute walk-through that touches every requirement in the brief, in the order the brief lists them.

## Before the call (15 minutes; do not skip)

1. Connect the external drive. Then start the database:
   ```bash
   colima start && docker compose up -d db
   ```
2. Start the app (API + background worker, one command):
   ```bash
   uv run uvicorn backend.main:app --port 8000
   ```
3. Open http://localhost:8000. The header must say **AI: gemini-3.1-flash-lite**. If it says "offline demo", `AI_PROVIDER=fake` is set somewhere: remove it.
4. The library must already be imported (Acme Recruiting: 63 ready). **Never import live.** On the free tier, 68 files took 7 minutes because Google answered "busy" several times. If the library is empty: Library → Import folder `sample_resumes`, and wait.
5. Run the "Senior Backend Engineer (v2)" search once now. That way the demo re-run is instant, and you have a finished result if Google is slow during the call.
6. Have three more things open:
   - `docs/DESIGN.html` in a browser tab;
   - `docs/DEFENCE.md`;
   - a terminal in the project folder.
7. Free-tier limits reset at midnight Pacific time (13:30 IST). Don't burn the quota rehearsing on demo day: one search of 20 is about 20 calls.

## The walk-through

| # | Time | Do | Say |
|---|---|---|---|
| 0 | 0:45 | `DESIGN.html` → diagram 1 (architecture), then diagram 8 (search) | "Five parts: React, a FastAPI backend with a background worker, Postgres with pgvector, and one Gemini key. The AI reads each resume once. A search filters with SQL, finds the closest X by meaning, and the AI judges only those, with quotes we verify." |
| 1 | 1:00 | **Library** tab. Point at the status chips, then the problem rows. Click one ready resume | "68 files became 63 resumes. An exact copy was caught by its byte fingerprint; the same CV saved in another format by its text fingerprint. The corrupt file, the scanned PDF and a recipe someone uploaded each failed on their own, and the batch carried on. Here is the profile the AI built, and the text the AI saw: name, email, phone, gender and religion are gone. Contact details are stored encrypted." |
| 2 | 1:00 | **Roles & search** → New role → paste a JD → Create. Then add "Preferably male" to must-haves → Save | "One AI call turns the JD into criteria. The recruiter edits them, and this counter shows how many resumes pass the filters without using any AI." Show the refusal: "Criteria about gender, age or religion are refused." Remove it. |
| 3 | 1:30 | **Run search** with X = 20. While it fills in, open the top candidate | "Filtering and semantic search took half a second. Each candidate is one AI call in the background, and results appear as they finish. Every criterion gets 0, 1 or 2, with a quote from the resume. Code checks the quote is really there: no proof, no points. Missing must-haves show in red. The score is simple arithmetic, and must-haves count double." |
| 4 | 0:30 | On a criterion choose **change… → 2**, add a note | "The recruiter can disagree. The score and rank update at once, and the change is kept for later runs and logged." |
| 5 | 0:45 | **Run again**. Then change only the location filter and run again | "Nothing changed: 0 AI calls, 0 cost, instant. A filter change doesn't change the question, so it's still free. If I changed a must-have, the candidates would be judged again, because the question changed. New resumes get a 'New' badge, and rank moves show as arrows." |
| 6 | 0:30 | ★ two candidates → **Share shortlist** → open the link in a private window | "A read-only link that expires. No email or phone. Only a fingerprint of the link is stored, and every view is in the audit log." |
| 7 | 0:20 | Find **Zoya Kapoor** and **Zubin Kapoor** | "Same resume, different name and gender. The AI never sees either, so they get the same score: 53 and 53 with the real model." |
| 8 | 0:20 | Organisation → **Globex Talent** | "Empty. Every row has org_id, the org comes from the key and never from the browser, and every query must filter by org_id or the code refuses to run it. There is a test that tries to read across." Switch back. |
| 9 | 0:30 | Library → delete a candidate by email → **Audit log** tab | "GDPR / DPDP: rows, results and the file are gone, and a fingerprint of the email blocks a re-import. The audit log shows who did what, with no personal data." |
| 10 | 1:00 | Terminal: `uv run pytest -q`. Then DESIGN §15 "Measured at scale" | "58 tests in a few seconds. And a load test: 5,000 resumes in one org, 35 searches at once against a slow, flaky stand-in AI, and a worker killed mid-search. Nothing lost." |
| 11 | 0:30 | DESIGN §17 | "Testing with the real model found two bugs the stand-in couldn't: short quotes like 'python' were wrongly rejected, and 'we are a fintech company' became a filter on candidates. Both fixed, with tests." |

## If something goes wrong

| Problem | What to do |
|---|---|
| Google is slow or says "busy" | Keep talking through step 3; results still arrive. This is the designed behaviour: jobs wait and retry. Or open the search you ran before the call. |
| No internet | The AI steps can't run. Show the finished search from before the call. As a last resort, restart with `AI_PROVIDER=fake` and **say it is a stand-in**. |
| "Search not found" / API unreachable | The app stopped: restart step 2 and reload. |
| Docker not running | `colima start` then `docker compose up -d db`. Data survives a restart. |
| Drive ejected | Reconnect, then repeat steps 1–2. |

## Optional extras, if they ask

- **Kill a worker mid-search:** start a search, stop the app with Ctrl+C after a few results, start it again. Finished candidates stay; the rest continue.
- **The load test:** `uv run python -m backend.bench` (about 5 minutes; it uses its own database and never touches the Gemini quota).
