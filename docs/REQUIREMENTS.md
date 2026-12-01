# Requirements checklist

Every line of the brief, where it's built, and what proves it.

- **Test** = an automated test in `tests/` (run `uv run pytest -q`; 58 tests).
- **Real** = measured with real Gemini on 1 Dec 2026.
- **Bench** = measured by `uv run python -m backend.bench` (section 4 below).

## 1. Business requirements

| Requirement (brief) | How it's met | Where | Proof |
|---|---|---|---|
| **Save recruiter time:** hours of reading → minutes | Resumes are read once at import. A search filters, finds the closest X by meaning, and the AI scores only those, in the background, with results appearing as they finish | `search.py`, `worker.py` | **Real:** search of 20 finished in 52 s on the free tier. **Bench:** 35 searches at once, see section 4 |
| **Earn trust:** every ranking explainable; recruiter sees evidence and can disagree | Each criterion: score 0/1/2, a quote from the resume that code checks, and a reason. Score = simple visible arithmetic. Any score can be changed with a note | `scoring.py`, `routes/roles.py` (override) | **Test:** `test_search_explains_every_score…`, `test_override_changes_rank…`, `test_quotes_must_really_be_in_the_resume`, `test_quote_pieces_must_each_be_in_the_resume` |
| **Support repeat use:** re-run as resumes arrive; unchanged work not paid twice | Answers saved per resume + criteria fingerprint. A re-run reuses them; only new resumes or changed criteria cost calls | `search.start_run`, `criteria.criteria_hash` | **Test:** `test_search_explains_every_score_and_reruns_for_free`, `test_editing_criteria_judges_again`. **Real:** re-run = 0 calls, 0.6 s |
| **Protect customer data:** orgs never see each other; deletion honoured (GDPR/DPDP) | org_id on every row; org comes from the key; every query goes through `db.q()`, which refuses SQL without org_id. Delete removes rows, results, files; an email fingerprint blocks re-import | `db.py`, `auth.py`, `routes/library.py` | **Test:** `test_one_org_never_sees_another`, `test_query_helper_refuses_sql_without_org_id`, `test_delete_removes_everything_and_blocks_reimport` |
| **Fair by design:** no dependence on gender, age, religion | Personal details removed before any AI call; criteria with protected words refused | `redact.py`, `criteria.py` | **Test:** `test_redaction_removes_personal_details`, `test_twins_redact_to_the_same_text`, `test_fairness_twins_get_the_same_score`, `test_unfair_criteria_are_refused`. **Real:** twins scored 53 and 53 |
| **Predictable unit economics:** AI cost per search well under seat revenue | Cheap model, 1 call per candidate, X capped at 50, answers reused, daily AI limit per org, real cost shown per search | `config.py`, `ai.py` | **Real:** $0.0153 per new search of 20. **Test:** `test_daily_limit_makes_jobs_wait` |

## 2. Functional requirements

| # | Requirement (brief) | How it's met | Where | Proof |
|---|---|---|---|---|
| 1 | Register folders or upload PDF/DOCX | Upload page + "Import a folder" (stands in for a shared drive or unzipped ATS export) | `routes/library.py`, `Library.jsx` | **Test:** `test_upload_checks…`, `test_folder_import`. **Real:** 68-file folder |
| 1 | Detect duplicates **by content** | Exact copy: fingerprint of the bytes. Same CV in another format: fingerprint of the text. The database also refuses two ready copies | `ingest.py`, `schema.sql` | **Test:** `test_upload_checks_and_background_processing`. **Real:** 2 of 2 caught |
| 1 | Extract text, build a structured profile (skills, roles, employers, location, experience) | pypdf / python-docx, then 1 AI call for JSON; years counted in code from the role dates | `validate.py`, `ingest.py`, `facts.py` | **Test:** `test_extracts_text…`, `test_total_years…`. **Real:** 63 profiles |
| 2 | From a pasted JD derive must-have, nice-to-have and filters (location, experience, company type) | 1 AI call into a fixed JSON shape, tidied in code | `routes/roles.py`, `criteria.py`, `prompts.py` | **Test:** `test_jd_becomes_editable_criteria`. **Real:** see DESIGN §17 |
| 2 | Recruiter can edit them before searching | Criteria editor with a live "N resumes pass these filters" count (no AI) | `Roles.jsx`, `/scope` | **Test:** `test_jd_becomes_editable_criteria`, `test_scope_counts_resumes_before_any_ai` |
| 3 | Retrieve the best X **from the chosen scope** | Scope = whole library or one upload batch; SQL filters, then semantic search for the closest X | `search.py` | **Test:** `test_search_only_the_chosen_scope` |
| 3 | Assess each against the criteria, return them ordered, top Y highlighted | 1 AI call per candidate; sorted by score; top Y marked | `search.judge`, `run_view` | **Test:** `test_search_explains_every_score…` |
| 4 | Per criterion: a score, quoted evidence, gaps against must-haves | 0/1/2 + verified quote + reason; gaps = must-haves at 0 | `scoring.py`, `Results.jsx` | **Test:** `test_score_example_from_the_design_doc`, `test_search_explains_every_score…` |
| 5 | Shortlist candidates, share a view with a hiring manager | Star → shortlist; share link (random, expires, revocable, only its fingerprint stored); read-only page without contact details | `routes/share.py`, `Shared.jsx` | **Test:** `test_shortlist_and_share_without_contact_details` |
| 6 | Run the same role again | "Run again" button; saved answers reused | `search.start_run` | **Test:** `test_search_explains_every_score_and_reruns_for_free` |
| 6 | Tweak criteria | Edit + save; a changed question is judged again, a changed filter isn't | `criteria_hash` | **Test:** `test_editing_criteria_judges_again` |
| 6 | See what is new since the last run | "New" badge for candidates not in the last run; ▲/▼ rank change | `run_view` | **Test:** `test_rank_changes_show_since_the_last_run` |

## 3. Non-functional requirements

| Area | Requirement (brief) | How it's met | Proof |
|---|---|---|---|
| Scale | Hundreds of orgs; a few hundred to several thousand resumes each; bulk imports overnight | One Postgres, org_id per row; imports run in the background and searches go first | **Bench:** 5,000 resumes in one org (section 4). **Test:** `test_search_jobs_go_before_import_jobs` |
| Load | Hundreds to thousands of searches a day, bursts of many at once | Queue in the database; any number of workers; fair turns between orgs | **Bench:** 35 searches at once. **Test:** `test_two_workers_never_take_the_same_row`, `test_a_small_org_is_not_stuck_behind_a_big_one` |
| Latency | Filtering and retrieval interactive; full search in minutes; results as they arrive | Exact vector search in Postgres; page refreshes every 2 s | **Bench:** filter + search time at 5,000. **Real:** search start 0.5 s, finished 52 s |
| Reliability | Providers rate-limit and fail: degrade gracefully, never lose finished work | 429/503 → wait and retry, job goes back to the queue; each result saved when done; dead worker's jobs re-queued | **Test:** `test_busy_ai_puts_the_job_back…`, `test_crashed_job_goes_back_to_the_queue`. **Real:** 503/429 during import, 0 failed. **Bench:** worker killed mid-search |
| Reliability | One bad file never blocks a batch | Each file has its own status | **Test:** `test_upload_checks…`, `test_corrupt_pdf_is_a_bad_file`. **Real:** corrupt + scanned + recipe flagged, rest imported |
| Reliability | Recover from outages quickly, minimal data loss | All state in Postgres; restart picks up queued jobs. Backups: managed Postgres with point-in-time recovery when deployed (not in the local demo) | **Test:** `test_crashed_job_goes_back_to_the_queue` |
| Cost | Low and predictable per search and per resume; repeat ≈ free | See business requirements | **Real:** $0.0005 per resume, $0.0153 per search of 20, $0 repeat |
| Security | Org isolation | See above | **Test:** isolation tests |
| Security | Encryption at rest | Files and contact details encrypted (Fernet / AES); key in `.env` | **Test:** `test_files_and_contact_details_are_encrypted` |
| Security | Encryption in transit | Gemini calls are HTTPS. The app itself runs on plain HTTP locally; in deployment it sits behind HTTPS (load balancer / reverse proxy). Not set up for the demo | Design only |
| Security | Audit log of access | Upload, resume viewed (contact details), role, criteria change, search, score change, shortlist, share created / viewed / revoked, delete | **Test:** `test_delete_removes_everything…` checks entries; Audit log page |
| Security | Delete a candidate's data on request | See above | **Test:** `test_delete_removes_everything_and_blocks_reimport` |

## 4. Benchmark results

`uv run python -m backend.bench` (own database, stand-in AI at 0.8–2.0 s per call with 5% "busy" answers). Full table in [DESIGN.md](DESIGN.md) §15.

| Brief | Measured |
|---|---|
| Several thousand resumes per org, interactive retrieval | 5,000 resumes: 24 ms median filter + search (14 ms with filters) |
| Bursts of many searches at once | 30 searches at once: 600/600 scored, 0 failed, first result 1.9 s, all done in 50 s |
| Hundreds of orgs; no org starves another | Small org arriving mid-burst: first result 1.4 s, done in 13 s |
| Never lose finished work | Worker killed with kill -9: 200/200 finished, 0 lost |
| Repeat costs almost nothing | 30 warm re-runs: 0 AI calls, 2.2 s |

## 5. Deliverables

| # | Deliverable (brief) | Where |
|---|---|---|
| 1 | Architecture document, main components and data flow | [DESIGN.md](DESIGN.md) §2, diagrams 1–10 ([DESIGN.html](DESIGN.html) for the rendered version) |
| 2 | Explain and defend the design decisions | [DEFENCE.md](DEFENCE.md) + "say it in one line" in every DESIGN section |
| 3 | Data model, including how tenants are separated | DESIGN §6 |
| 4 | Ingestion and search flows, step by step | DESIGN §7–§12 |
| 5 | Scale, failures and cost | DESIGN §5, §14, §15 |
| 6 | Trade-offs, and what changes first at 10× | DESIGN §15, §16 |
| 7 | Tech stack, with explanations | DESIGN §3, §4 |
| 8 | Implementation + demo | The app (README), [DEMO.md](DEMO.md) runbook |
| — | Out of scope: login, billing, observability | Not built; the org key stands in for login |
