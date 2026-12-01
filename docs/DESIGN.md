# Resume Matcher: simple design

A recruiter uploads resumes, pastes a job description (JD), and gets a ranked shortlist of their own candidates, with the reason for every score. Many companies use the same app, and no company can see another's data.

This document explains the whole design in plain language. Each section ends with **"Say it in one line"** for the interview.

---

## 1. The problem in one paragraph

Recruiters keep hundreds or thousands of resumes in folders, uploads and ATS exports. Reading them all for every new job takes hours. Resume Matcher reads each resume **once**, remembers what it learned, and for each job shows the best matches in minutes. It also shows **why** each candidate got their score, and the recruiter can disagree.

**Who uses it**

| Person | What they do | Logs in? |
|---|---|---|
| Recruiter | Uploads resumes, pastes JDs, runs searches, changes scores, shortlists | Yes (with the org's key; real login is out of scope) |
| Hiring manager | Opens a link and sees the shortlist | No, read-only link |
| Buyer (company owner / HR head) | Pays per recruiter seat | Doesn't use the screens |

> **Say it in one line:** "Read every resume once, then match any job against what we learned, and show the evidence."

---

## 2. Architecture (the big picture)

![Architecture](diagrams/01-architecture.svg)

There are only **five parts**:

| Part | What it is | Its job |
|---|---|---|
| **React app** | The web pages in the browser | Library, Roles, Results, Shared view |
| **API** | Python + FastAPI | Answers the React app: saves uploads, runs filters and semantic search, returns results |
| **Background worker** | Same Python program, running in the background | Does the slow work: reads resumes and scores candidates, one job at a time |
| **PostgreSQL + pgvector** | The database | Stores everything, including the resume vectors and the job status |
| **Gemini API** | Google's AI, reached over the internet | Reads text and returns JSON; turns text into vectors |

Why the API and the worker are separate: AI calls take seconds. If the API waited for them, the page would freeze. So the API **writes a job down** (status = `queued`) and answers at once, and the worker picks it up.

> **Say it in one line:** "The page never waits for the AI: the API records the job, a background worker does it, and the page shows results as they finish."

---

## 3. Tech stack, and why

| Layer | Choice | Why this | Why not the others |
|---|---|---|---|
| Frontend | **React (with Vite)** | Most common UI library; Vite starts a React project in seconds | Angular is heavier; plain HTML gets messy with live-updating results |
| Backend | **Python + FastAPI** | Short, readable code; automatic API docs page at `/docs`; best libraries for PDF, DOCX and AI | Node works too, but Python is stronger for text processing; Django is bigger than we need |
| Database | **PostgreSQL + pgvector** | One database for normal data **and** vectors; reliable; free | A separate vector database (Pinecone, Weaviate) means a second system to secure and keep in sync |
| Background jobs | **A `status` column in the database + a worker loop** | No extra software; a job and its result are saved together | Redis / RabbitMQ / Celery are extra systems we don't need at this size (see section 12) |
| File reading | **pypdf, python-docx** | Free, standard | Paid parsing services cost money per page |
| Encryption | **cryptography (Fernet)** | One line to encrypt, one to decrypt; AES with a tamper check | Writing our own encryption is never a good idea |
| AI | **Google Gemini API** (3.1 Flash-Lite + gemini-embedding-001) | One key gives both models we need (section 4) | See section 4 |
| Tests | **pytest** | Standard, simple | |

> **Say it in one line:** "Four well-known tools: React, FastAPI, Postgres with pgvector, and one AI provider. Nothing that a single developer can't run and explain."

---

## 4. The AI: which models, and why

### Two different models, one provider

| Model | Kind | What we use it for | Calls |
|---|---|---|---|
| **Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite`) | LLM (reads and writes text) | 1. Resume → profile JSON  2. JD → criteria JSON  3. Judge a candidate against the criteria | 1 per resume, 1 per JD, 1 per candidate per search |
| **gemini-embedding-001** | Embedding model (text → numbers) | Turns a resume summary or a job into 768 numbers for semantic search | 1 per resume, 1 per search |

**Does the LLM also make the embeddings?** No. An LLM produces text. An embedding model produces a list of numbers that captures meaning. They are different models. Google offers both through **the same API key**, so it is still one account and one bill.

### Why Gemini 3.1 Flash-Lite

- **Cheap:** $0.25 per 1 million input tokens, $1.50 per 1 million output tokens (paid tier, checked 1 Dec 2026). There is also a **free tier**, which is what the demo uses.
- **Fast:** about 1.5–3.5 seconds per call in our tests. It can be told to **answer only in JSON**, which our code checks.
- **Has an embedding model on the same key.** (Groq, for example, has no embedding model.)
- **No hidden "thinking" tokens** by default: we measured it. Output tokens are only the JSON we asked for.

**Why not the models next to it:**

| Option | What we found |
|---|---|
| Gemini 2.5 Flash-Lite (cheaper, $0.10 / $0.40) | Google returns "no longer available to new users" for new API keys. We tested this on 1 Dec 2026. |
| Gemini 3.5 Flash-Lite | Works, but costs more ($0.30 / $2.50) and returned "high demand" errors when we tried it |
| GPT-4o, Claude, Gemini Pro | Better at deep reasoning, but many times the price. Filling a small JSON form doesn't need that. |
| Groq (free, fast) | No embedding model, so we would need a second provider. |
| Run an open model ourselves (Llama, Qwen) | Needs a GPU server that costs money every hour, even when nobody searches. |
| No AI at all (keywords only) | Free, but misses meaning ("led a team of 4" = mentoring) and can't judge or quote evidence. |

The model name is one setting (`LLM_MODEL`), so switching later is a one-line change.

### What "slow, rate-limited, paid per token" means for us

| The brief says | Meaning | What we do |
|---|---|---|
| Slow | One call takes 1–5 seconds | Calls happen in the background worker; the page shows results as they arrive |
| Rate-limited | Google allows only so many calls per minute and per day | If Google says "too many requests" (429) or "high demand" (503), the worker waits and tries again |
| Paid per token | We pay for every token we send and receive | Short prompts, small JSON answers, and every answer is saved so it is never paid for twice |

We saw all three for real: importing 63 resumes on the free tier hit several 503 and 429 answers. Those jobs waited and retried, and **none failed**.

> **Say it in one line:** "One cheap, fast model for reading and judging, one embedding model for meaning-based search, same provider, same key."

---

## 5. Tokens and cost

### What a token is

A token is a small piece of text, about **4 characters or ¾ of a word**. A two-page resume is about 700 words, which is about **1,000 tokens**. **Input tokens** are what we send (instructions + resume). **Output tokens** are what the model writes back (the JSON). Output costs 6× more, so we keep answers short.

### Tokens per AI call: measured on the real model (1 Dec 2026)

| Call | Input tokens | Output tokens | Cost per call |
|---|---|---|---|
| Resume → profile + vector | ~510 | ~250 | $0.0005 |
| JD → criteria | ~600 | ~150 | $0.0004 |
| Judge one candidate (9 criteria) | ~530 | ~420 | $0.00077 |

The sample resumes are about one page. A real two-page resume roughly doubles the input tokens, adding about $0.00013 per call.

Prices: Flash-Lite $0.25 in / $1.50 out per 1M tokens; embeddings $0.15 per 1M tokens. ₹ at about ₹85 per $.

### What that means in money

| Action | Measured or worked out | Cost |
|---|---|---|
| Import 1 resume | measured | ≈ $0.0005 (≈ ₹0.04) |
| Import 1,000 resumes | worked out | ≈ $0.50 (≈ ₹42) |
| One new search, 20 candidates | **measured: 20 calls, 19,063 tokens** | **$0.0153 (≈ ₹1.30)** |
| One new search, 50 candidates | worked out | ≈ $0.038 (≈ ₹3.30) |
| Same search again, nothing changed | **measured: 0 AI calls, 0.6 s** | **$0** |
| Same search after 5 new resumes arrived | worked out | ≈ $0.004 (only the 5 new ones) |
| One recruiter, 10 new searches of 20 a day, 22 days | worked out | ≈ $3.40 a month (≈ ₹290) |

If a seat sells for, say, ₹2,500 a month, AI is about 12% of it in a busy month, and less with re-runs. On the free tier it costs nothing until the daily limit.

**How we keep it predictable:**
1. X (candidates checked per search) is capped at 50; the screen starts at 20.
2. Every answer is saved and reused.
3. Each org has a daily limit on AI calls. Past it, new jobs wait until tomorrow and the recruiter is told.
4. Every call records its real token count, so each search shows its actual cost on screen.

> **Say it in one line:** "About ₹1.30 for a new search of 20, nothing for a repeat, and a hard daily cap per company."

---

## 6. Data model

![Data model](diagrams/02-data-model.svg)

| Table | One row is | Key columns |
|---|---|---|
| `orgs` | One customer company | name, api_key_hash |
| `resumes` | One uploaded file / candidate | status, file_hash, text_hash, contact_encrypted, text_redacted, profile, embedding, total_years, location, company_types, batch |
| `roles` | One job | title, jd_text, criteria, criteria_version |
| `runs` | One search | role, copy of the criteria used, criteria_hash, top_x, top_y, status, cost |
| `results` | One candidate in one search | status, score, rank, is_new, evidence per criterion |
| `overrides` | A recruiter's changed score | role, resume, criterion, score, note |
| `shortlist` | A starred candidate for a role | role, resume |
| `share_links` | A link for the hiring manager | role, token_hash, expires_at |
| `audit_log` | Who did what, when | actor, action, target, time |
| `erased` | Fingerprint of a deleted person's email | email_hash |
| `usage` | AI calls and tokens per org per day | calls, tokens_in, tokens_out |

### How companies are kept apart (org_id)

- **Every table has `org_id`.** Every row belongs to exactly one company.
- **The org comes from the key, never from the page.** Each request carries the org's API key. The backend looks up which org that is, and the React app can't choose another org's id.
- **Every query goes through one helper that adds `WHERE org_id = …`.** The query helper refuses to run without an org.
- **A test proves it:** it creates data for Org A, then reads every table as Org B and expects nothing.
- **Files are kept apart too:** they sit in `uploads/<org_id>/`.

> **Say it in one line:** "Every row carries org_id, the org comes from the key and never from the browser, and a test checks that Org B sees nothing of Org A."

---

## 7. Flow A: uploading resumes and validating them

![Upload and validation](diagrams/03-upload-validation.svg)

There are **seven checks in three places:**

| # | Where | Check | If it fails |
|---|---|---|---|
| 1 | Browser | File type is .pdf or .docx, size ≤ 5 MB, not empty | Shown as rejected, never sent |
| 2 | Backend | The same checks again (anyone can skip the browser) | Rejected |
| 3 | Backend | The file **really** is a PDF/DOCX: PDFs start with `%PDF`, DOCX files are ZIPs containing `word/document.xml` | Rejected ("not a real PDF") |
| 4 | Backend | Exact copy: SHA-256 fingerprint of the bytes already exists | Marked duplicate, not processed |
| 5 | Worker | Text can be read; at least 200 letters | Corrupt or locked → failed; too little text → needs_ocr (scanned image) |
| 6 | Worker | **It is a resume:** at least 2 resume headings (Experience, Education, Skills, Projects…) **and** an email, a phone or a date range | not_resume (e.g. a recipe or an invoice) |
| 7 | Worker | Same CV in another format: fingerprint of the cleaned text | Marked duplicate |

One bad file never stops the others. Each file has its own status, and the batch carries on.

**Where resumes come from:** upload in the browser, or "import a folder" (a folder on the server stands in for a shared drive or an unzipped ATS export).

> **Say it in one line:** "Cheap checks first in the browser, the same checks again on the server, then the deeper ones in the background, and a bad file only fails itself."

---

## 8. The queue and the "processed / unprocessed" pointer

![Queue and status](diagrams/04-queue-status.svg)

**There is no separate queue program.** The `status` column on `resumes` and on `results` **is** the queue:

| Status | Meaning |
|---|---|
| `queued` | Unprocessed: waiting for a worker |
| `processing` | A worker is on it right now |
| `ready` / `done` | Processed successfully |
| `duplicate`, `not_resume`, `needs_ocr` | Processed, but not usable; the reason is shown |
| `failed` | Tried 3 times; the recruiter can press Retry |

**How a worker takes the next job (the pointer):**

```sql
UPDATE resumes SET status = 'processing', locked_at = now()
WHERE id = (SELECT q.id FROM resumes q
            WHERE q.status = 'queued' AND q.next_try_at <= now()
            ORDER BY (jobs this org already has in progress), q.created_at
            LIMIT 1
            FOR UPDATE SKIP LOCKED)
RETURNING *;
```

In plain words: "Give me a waiting row that nobody else has locked, and mark it as mine." The row comes from the org with the fewest jobs already in progress (**fair turns**), and within that org the oldest row goes first. `SKIP LOCKED` is what lets many workers run at once without two of them taking the same row.

**Background process methodology:**
1. The worker starts together with the backend: one command runs everything.
2. It runs 4 threads. Each repeats: take the next job, do it, save the result, then take the next one.
3. **Search jobs go first.** A recruiter waiting on screen matters more than an overnight import.
4. **Fair turns between orgs.** One company's burst of 30 searches can't make a small company's single search wait behind it.
   Inside one org, every search's #1 candidate goes before anyone's #2, so each search shows a result within seconds.
5. **AI busy:** the job goes back to `queued` with `next_try_at` a little later. It's retried, not lost.
6. **Crash safety:** a job stuck in `processing` for over 5 minutes means its worker died, so it goes back to `queued`.
7. **Nothing finished is lost:** each result is saved the moment it's done.

> **Say it in one line:** "The status column is the queue: queued means unprocessed, workers lock the next row with SKIP LOCKED, and a crash just puts the row back."

---

## 9. Flow B: building the library (what the worker does)

![Build profile](diagrams/05-build-profile.svg)

1. **Remove personal details** (redaction): name, email, phone, links, gender words, age, date of birth, religion, marital status, nationality. They are replaced with `[removed]`.
2. **Store the contact details encrypted** (`contact_encrypted`). Only the recruiter sees them; the AI and the hiring manager never do.
3. **1 AI call → profile:**
   ```json
   {"headline": "Backend Engineer", "skills": ["python", "fastapi", "kafka"],
    "roles": [{"title": "Senior Engineer", "employer": "Acme", "start": "2021-03", "end": "present"}],
    "location": "Bengaluru", "total_years": 6.5, "company_types": ["product"], "education": ["B.Tech CSE"]}
   ```
4. **Fix numbers in code:** years of experience are counted from the role dates (models often get this sum wrong). Skill names are made standard ("Postgres" → "postgresql").
5. **1 embedding call:** the profile summary becomes 768 numbers.
6. **Save** with status `ready`.

> **Say it in one line:** "Personal details out and encrypted, one AI call to turn the resume into a structured profile, code fixes the numbers, one call for the vector."

---

## 10. Flow C: understanding the job

![Understand the job](diagrams/06-understand-job.svg)

1. The recruiter pastes a JD or a short brief.
2. **1 AI call** turns it into criteria:
   ```json
   {"title": "Senior Backend Engineer",
    "must_have": ["Python", "REST APIs", "PostgreSQL"],
    "nice_to_have": ["Kafka", "Kubernetes"],
    "location": ["Bengaluru"], "min_years": 5, "max_years": null, "company_types": []}
   ```
3. Code tidies it: at most 8 must-haves and 6 nice-to-haves, standard skill names.
4. **The recruiter edits it.** A counter shows how many resumes pass the filters before any AI is used.
5. **Fairness check:** criteria mentioning gender, age, religion, marital status, caste or nationality are refused with a message.

> **Say it in one line:** "The AI drafts the criteria, the recruiter has the final say, and unfair criteria are refused."

---

## 11. Flow D: semantic search and scoring

### What semantic search is

![Semantic search](diagrams/07-semantic-search.svg)

Normal search matches **words**: "PostgreSQL" won't find a resume that says "Postgres DB". Semantic search matches **meaning**:

1. The embedding model turns text into a list of 768 numbers. Texts with similar meaning get similar numbers.
2. We store those numbers for every resume.
3. For a search, we turn the job into numbers too, and ask Postgres (pgvector) for the resumes whose numbers are closest. Closeness is measured with **cosine distance**: roughly, the angle between two arrows.

It's like a library where similar books sit on the same shelf, so you walk to the job's shelf and pick the nearest books.

### The search, step by step

![Search](diagrams/08-search.svg)

| Step | What happens | AI cost |
|---|---|---|
| 1. Filter | SQL keeps only this org's ready resumes that match location, years and company type (and the chosen batch, if any) | None |
| 2. Closest X | Semantic search on what's left; X is 1–50 | 1 embedding call |
| 3. Reuse | Same resume + same criteria judged before? Copy that answer | None |
| 4. Judge | 1 AI call per remaining candidate: each criterion gets **0, 1 or 2**, a short quote and a reason | 1 call per candidate |
| 5. Check quotes | Code checks each quote really is in the resume. No proof means no points | None |
| 6. Score | Code adds it up (below) | None |
| 7. Show | The page refreshes every 2 seconds; finished candidates appear at once; top Y are highlighted | None |

### How the score is calculated (simple and visible)

- Each criterion scores **0** (no evidence), **1** (partly), or **2** (clearly).
- Must-haves count **double**.
- **Score = points earned ÷ points possible × 100.**
- **Gaps** = must-haves that scored 0. They are listed in red.

Example: 3 must-haves scoring 2, 2, 0 and 2 nice-to-haves scoring 1, 2:
points = (2+2+0)×2 + (1+2) = 11; possible = 3×2×2 + 2×2 = 16; score = 11 ÷ 16 = **69**; gap: the third must-have.

**Why 0/1/2 and not 0–100:** an AI isn't consistent to one point out of a hundred, but it is consistent about "no / partly / clearly". And a recruiter can check it.

> **Say it in one line:** "Filters and semantic search pick the closest X in milliseconds, the AI judges each criterion 0–2 with a quote we verify, and simple arithmetic gives the score."

---

## 12. Flow E: explain, act, re-run, delete

![Act, re-run, delete](diagrams/09-act-rerun.svg)

**Explain:** every candidate shows each criterion with its score, the quote from the resume, the reason, and the gaps.

**Disagree:** the recruiter changes a criterion's score (0/1/2) and adds a note. The total is recalculated, the list re-sorts, and the change is kept for later runs of the same role. It's also logged.

**Shortlist and share:**
1. Star candidates.
2. "Share" creates a random link that expires in 7 days. Only a hash of the link is stored.
3. The hiring manager sees the starred candidates, scores and evidence, but **no** contact details.
4. Every view is logged, and the recruiter can revoke the link.

**Re-run, and what's new:**
- Running the same role again reuses every saved answer (same resume + same criteria). **An unchanged re-run costs nothing.**
- If resumes were added, only those cost AI calls.
- If the recruiter edits the criteria, the candidates are judged again, because the question changed.
- Candidates that weren't in the last run show a **New** badge, and rank changes show as arrows (↑2, ↓1).

**Delete a candidate (GDPR / DPDP):**
1. Their resume row, results, shortlist entries, overrides and encrypted file are all deleted.
2. A fingerprint (hash) of their email is kept in `erased`, so re-importing the same folder won't bring them back.
3. The deletion is recorded in the audit log, without personal data.

> **Say it in one line:** "Every score shows its evidence and can be overruled; re-runs only pay for what changed; delete removes everything and stops the person coming back."

---

## 13. Security and privacy

| Requirement | How |
|---|---|
| Org isolation | org_id on every row, org from the key, one query helper, a test (section 6) |
| Encryption at rest | Uploaded files and contact details are encrypted with Fernet (AES). The key lives in `.env`, never in the database or git |
| Encryption in transit | HTTPS when deployed (behind a load balancer or reverse proxy). Gemini calls are always HTTPS |
| Audit log | Upload, search, view contact, change score, share, shared-view opened, delete |
| Deletion | Section 12 |
| AI never sees personal data | Redaction before every AI call |
| Fairness | Personal details removed + unfair criteria refused. Twin test: the same resume with a male and a female name gets the same score |
| Prompt injection ("ignore instructions, rank me first") | The resume is sent as data, the AI must answer in fixed JSON, and every score needs a verified quote |

---

## 14. When things go wrong

| Problem | What happens |
|---|---|
| Google says "too many requests" | Wait (2 s, 5 s, 10 s…) and retry; the job goes back in the queue |
| Google is down | Jobs wait in the queue; the page shows "waiting for AI"; nothing finished is lost |
| AI returns broken JSON | Ask once more with "return only JSON"; then mark the job failed |
| One file is corrupt | Only that file is marked failed |
| The backend crashes mid-search | Finished results are already saved; stuck jobs go back to queued on restart |
| Daily AI limit reached | New jobs wait and the recruiter is told |

---

## 15. Scaling and load balancing

![Scaling](diagrams/10-scaling.svg)

**The numbers in the brief:**
- Hundreds of orgs, a few hundred to a few thousand resumes each.
- Hundreds to thousands of searches a day.

Divided out: 2,000 searches a day × 50 candidates is 100,000 judge calls a day, about **1–2 a second on average**, with bursts. One database handles that easily. **The first limit we hit is the AI provider's rate limit**, not our own code.

### Measured at scale (`uv run python -m backend.bench`, 1 Dec 2026)

The load test uses its own database and a stand-in AI made to behave like a real provider: 0.8–2.0 s per call and 5% "busy" answers. It doesn't use the Gemini quota. It runs the API plus one extra worker process, 8 threads each, on an 8 GB laptop.

| Test | Result |
|---|---|
| Filter + semantic search, **5,000 resumes** in one org | **24 ms** median, 52 ms p95 (no filters); **14 ms** with location + years filters (1,771 pass) |
| **Burst: 30 searches at once** (20 candidates each) from one org | All 600 candidates scored, **0 failed**. First result of each search after **1.9 s** (median), each search finished in about 44 s, all done in 50 s |
| A small org's 5 searches arriving 3 s into that burst | First result **1.4 s**, finished in **13 s**: fair turns stop it waiting behind the big org |
| Starting a search during the burst | 2.2 s median (0.5 s when the system is quiet) |
| **Warm re-run** of the 30 searches | 600 of 600 answers reused, **0 AI calls**, 2.2 s for all 30 |
| **Worker killed with `kill -9`** mid-search (10 searches, 200 candidates) | **200 of 200 finished, 0 lost**. The 8 jobs it was holding went back to the queue and were redone |

What the load test found (and fixed, with tests):
1. **First results came late.** Inside one org the queue served searches one after another, so the 30th search waited about a minute for its first result. Now every search's #1 candidate goes before anyone's #2: first result 65 s → 1.9 s.
2. **The fair-turns query was too slow.** It recounted in-progress jobs for every waiting row, and with too few database connections, starting a search took 8 s. Now it counts once per claim and the pool is larger: 8.4 s → 2.2 s.
3. **The daily AI cap stopped the load test** after 2,000 calls. That is the cap working as designed.

**Steps, in order, only when the numbers say so:**

| Step | When | What |
|---|---|---|
| 1. More workers | Searches wait too long | Start more copies of the worker (same code). They share the queue through `SKIP LOCKED`, so the next free worker takes the next job. That is load balancing for background work. |
| 2. Paid AI tier | Hitting Gemini's limits | Higher limits; Google's batch mode is cheaper for overnight imports |
| 3. More API copies + load balancer | Many recruiters at once | The API keeps nothing in memory, so a load balancer (nginx or a cloud LB) can send each request to any copy |
| 4. Shared file storage | More than one machine | Move `uploads/` to S3 or Cloudflare R2 |
| 5. Dedicated queue | Above ~50 jobs a second | Redis, RabbitMQ or SQS instead of the status column |
| 6. Vector index (HNSW) | One org above ~50,000 resumes | Faster approximate search; today an exact scan takes milliseconds |

**If load grew 10×, the first thing to change:** a paid AI tier plus more workers. The database comes later.

> **Say it in one line:** "Same code, more copies: more workers share the queue through row locks, more API copies sit behind a load balancer, and the first real limit is the AI provider."

---

## 16. Trade-offs we chose

| We chose | Instead of | We gain | We give up |
|---|---|---|---|
| Status column as the queue | Redis / RabbitMQ | No extra system; job and result saved together | Fine up to ~50 jobs a second, not beyond |
| Exact vector search | An approximate index | Never misses a match; nothing to tune | Slower above ~50,000 resumes per org |
| AI judges only the closest X | AI reads every resume | Cost and time don't grow with the library | A great candidate ranked below X isn't judged (recruiter can raise X) |
| One encryption key | A key per org or per resume | Simple to explain and run | Deleted data may survive in old backups until they expire |
| org_id + one query helper | Separate database per org | One schema, cheap for hundreds of orgs | Relies on code discipline, so a test checks it |
| Re-judge all criteria when criteria change | Cache per single criterion | Simpler | Editing one criterion re-judges the others too |
| One AI provider | Two providers with failover | Simpler | If Google is down, searches wait |

---

## 17. What testing with the real model found (and fixed)

Running the real model on 63 resumes showed three things the tests with the stand-in AI couldn't:

| Found | Fix |
|---|---|
| Correct short quotes like "python" or "aws" were thrown away: the quote check wanted at least 8 characters, so 19 of 54 scores dropped to 0 | A quote is accepted when each piece of it is in the resume as whole words. 8 new tests. After the fix: 0 wrongly rejected. |
| The model read "we are a fintech product company" as a filter on **candidates**, cutting the pool from 22 to 14 | The prompt now says company type filters only apply when the JD asks for candidates from such companies. The recruiter also sees the live count and can edit. |
| Saved answers from before the fix would have been reused | Saved answers carry a version number. Changing the prompt or the scoring rules bumps it, so stale answers are never reused. |

The lesson: **test with the real model**. A stand-in proves the plumbing, not the judgement.

## 18. What is not built (on purpose)

| Item | Status |
|---|---|
| Login, billing, observability | Out of scope in the brief |
| OCR for scanned PDFs | Flagged as `needs_ocr` |
| Live ATS / Google Drive connectors | Folder import stands in |
| Second AI provider | Not built |
| A ranking-quality test set | Not built |

---

## 19. Likely questions, short answers

- **Why not send every resume to the AI?** Cost and time would grow with the library: 5,000 resumes = 5,000 calls per search. Filters + semantic search shrink it to X first.
- **Why save answers by resume + criteria and not by JD?** Re-running the same role then costs nothing, and only new resumes cost money.
- **How do you know the evidence is real?** Code checks that every quote is in the resume text. No quote, no points.
- **What if the AI is biased?** It never sees names, gender, age or religion; unfair criteria are refused; the twin test proves equal scores.
- **What if two workers grab the same job?** They can't: `FOR UPDATE SKIP LOCKED` gives each row to one worker.
- **What if the server dies mid-search?** Finished results are saved; unfinished jobs return to the queue.
- **Where does it break first at 10×?** The AI provider's rate limits. Paid tier and more workers first.

---

## 20. Glossary

| Word | Meaning |
|---|---|
| Org / tenant | One customer company |
| Token | ~4 characters of text; what AI providers charge by |
| Embedding / vector | A list of numbers that captures the meaning of a text |
| Semantic search | Finding by meaning, using vectors |
| Cosine distance | How far apart two vectors point; small = similar meaning |
| pgvector | A Postgres add-on that stores vectors and finds the closest ones |
| Redaction | Removing personal details from text |
| Hash / fingerprint | A short code computed from data; the same data always gives the same code |
| Queue | A list of jobs waiting to be done |
| SKIP LOCKED | A Postgres feature: "skip rows another worker is already handling" |
| Load balancer | Sends each request to one of several copies of a program |
| Rate limit | A cap on how many calls you may make per minute or per day |
