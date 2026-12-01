"""Search: filter, semantic search for the closest X, reuse saved answers, queue the rest for the AI judge."""
from psycopg.types.json import Jsonb

from backend import ai, criteria, db, scoring
from backend.security import decrypt, decrypt_json


def _filters(c: dict, batch: str | None) -> tuple[str, dict]:
    where = ["r.org_id = %(org)s", "r.status = 'ready'"]
    p = {}
    if c.get("location"):
        where.append("(r.location = ANY(%(loc)s) OR r.location IS NULL)")
        p["loc"] = c["location"]
    if c.get("min_years") is not None:
        where.append("r.total_years >= %(min_y)s")
        p["min_y"] = c["min_years"]
    if c.get("max_years") is not None:
        where.append("r.total_years <= %(max_y)s")
        p["max_y"] = c["max_years"]
    if c.get("company_types"):
        where.append("r.company_types && %(ct)s")
        p["ct"] = c["company_types"]
    if batch:
        where.append("r.batch = %(batch)s")
        p["batch"] = batch
    return " AND ".join(where), p


def count_in_scope(conn, org_id, c: dict, batch: str | None = None) -> int:
    where, p = _filters(c, batch)
    return db.q(conn, org_id, f"SELECT count(*) AS n FROM resumes r WHERE {where}", p).fetchone()["n"]


def closest(conn, org_id, c: dict, qvec, top_x: int, batch: str | None = None) -> list[dict]:
    """Semantic search: the X resumes whose vectors are closest to the job's vector (cosine distance)."""
    where, p = _filters(c, batch)
    return db.q(conn, org_id, f"SELECT r.id, 1 - (r.embedding <=> %(q)s::vector) AS similarity FROM resumes r "
                              f"WHERE {where} ORDER BY r.embedding <=> %(q)s::vector LIMIT %(x)s",
                {**p, "q": qvec, "x": top_x}).fetchall()


def start_run(conn, org_id, role: dict, top_x: int, top_y: int, batch: str | None, actor: str) -> str:
    c = role["criteria"]
    if not criteria.items(c):
        raise ValueError("add at least one must-have or nice-to-have before searching")
    vectors, etok = ai.with_retry(ai.client().embed, [criteria.query_text(c)], "query")
    ai.record_usage(conn, org_id, 1, etok, 0)
    chash = criteria.criteria_hash(c)
    cands = closest(conn, org_id, c, vectors[0], top_x, batch)
    prev = db.q(conn, org_id, "SELECT id FROM runs WHERE org_id = %(org)s AND role_id = %(role)s "
                              "ORDER BY created_at DESC LIMIT 1", {"role": role["id"]}).fetchone()
    seen = set()
    if prev:
        seen = {r["resume_id"] for r in db.q(conn, org_id, "SELECT resume_id FROM results WHERE org_id = %(org)s "
                                                           "AND run_id = %(run)s", {"run": prev["id"]}).fetchall()}
    run = db.q(conn, org_id, "INSERT INTO runs (org_id, role_id, criteria, criteria_hash, top_x, top_y, batch, in_scope, "
                             "embed_tokens) VALUES (%(org)s, %(role)s, %(c)s, %(h)s, %(x)s, %(y)s, %(batch)s, %(n)s, "
                             "%(et)s) RETURNING id",
               {"role": role["id"], "c": Jsonb(c), "h": chash, "x": top_x, "y": top_y, "batch": batch,
                "n": count_in_scope(conn, org_id, c, batch), "et": etok}).fetchone()
    queued = 0
    for seq, cand in enumerate(cands, 1):
        is_new = bool(prev) and cand["id"] not in seen
        saved = db.q(conn, org_id, "SELECT evidence, score FROM results WHERE org_id = %(org)s AND resume_id = %(r)s "
                                   "AND criteria_hash = %(h)s AND status = 'done' ORDER BY updated_at DESC LIMIT 1",
                     {"r": cand["id"], "h": chash}).fetchone()
        if saved:      # same resume, same criteria: reuse the answer, no AI call
            db.q(conn, org_id, "INSERT INTO results (org_id, run_id, resume_id, criteria_hash, similarity, is_new, status, "
                               "evidence, score, from_cache) VALUES (%(org)s, %(run)s, %(r)s, %(h)s, %(sim)s, %(new)s, "
                               "'done', %(ev)s, %(score)s, true)",
                 {"run": run["id"], "r": cand["id"], "h": chash, "sim": cand["similarity"], "new": is_new,
                  "ev": Jsonb(saved["evidence"]), "score": saved["score"]})
        else:
            queued += 1
            db.q(conn, org_id, "INSERT INTO results (org_id, run_id, resume_id, criteria_hash, similarity, is_new, seq) "
                               "VALUES (%(org)s, %(run)s, %(r)s, %(h)s, %(sim)s, %(new)s, %(seq)s)",
                 {"run": run["id"], "r": cand["id"], "h": chash, "sim": cand["similarity"], "new": is_new, "seq": seq})
    if not queued:
        db.q(conn, org_id, "UPDATE runs SET status = 'done', finished_at = clock_timestamp() WHERE org_id = %(org)s AND id = %(run)s",
             {"run": run["id"]})
    db.audit(conn, org_id, actor, "run.started", run["id"], {"role": str(role["id"]), "candidates": len(cands),
                                                             "to_judge": queued, "reused": len(cands) - queued})
    return str(run["id"])


def judge(row: dict) -> None:
    """The worker's job for one queued candidate: one AI call, then quotes checked and the score added up in code."""
    org_id = row["org_id"]
    with db.connect() as conn:
        if ai.limit_reached(conn, org_id):
            raise ai.AIBusy("daily AI limit reached for this organisation; it will continue tomorrow")
        run = db.q(conn, org_id, "SELECT criteria FROM runs WHERE org_id = %(org)s AND id = %(run)s",
                   {"run": row["run_id"]}).fetchone()
        res = db.q(conn, org_id, "SELECT text_redacted FROM resumes WHERE org_id = %(org)s AND id = %(r)s",
                   {"r": row["resume_id"]}).fetchone()
    if not run or not res:
        return
    its = criteria.items(run["criteria"])
    answer, tin, tout = ai.with_retry(ai.client().judge, its, res["text_redacted"])
    raw = answer.get("scores") if isinstance(answer, dict) else None
    if not isinstance(raw, list):
        raise ai.AIFailed("the AI answer had no 'scores' list")
    evidence = scoring.apply_evidence(its, raw, res["text_redacted"])
    score, _ = scoring.total_score(evidence)
    with db.connect() as conn:
        db.q(conn, org_id, "UPDATE results SET status = 'done', error = NULL, locked_at = NULL, evidence = %(ev)s, "
                           "score = %(s)s, tokens_in = %(ti)s, tokens_out = %(to)s, updated_at = clock_timestamp() "
                           "WHERE org_id = %(org)s AND id = %(id)s",
             {"ev": Jsonb(evidence), "s": score, "ti": tin, "to": tout, "id": row["id"]})
        ai.record_usage(conn, org_id, 1, tin, tout)
        finish_run_if_done(conn, org_id, row["run_id"])


def finish_run_if_done(conn, org_id, run_id) -> None:
    db.q(conn, org_id, "UPDATE runs SET status = 'done', finished_at = clock_timestamp() WHERE org_id = %(org)s AND id = %(run)s "
                       "AND status = 'running' AND NOT EXISTS (SELECT 1 FROM results WHERE org_id = %(org)s "
                       "AND run_id = %(run)s AND status IN ('queued', 'processing'))", {"run": run_id})


def _ranked(conn, org_id, run: dict) -> list[dict]:
    """Candidates of one run with the recruiter's overrides applied, best first."""
    rows = db.q(conn, org_id, "SELECT x.*, r.name_encrypted, r.profile, r.total_years, r.location, r.contact_encrypted "
                              "FROM results x JOIN resumes r ON r.id = x.resume_id "
                              "WHERE x.org_id = %(org)s AND x.run_id = %(run)s", {"run": run["id"]}).fetchall()
    ov = {}
    for o in db.q(conn, org_id, "SELECT * FROM overrides WHERE org_id = %(org)s AND role_id = %(role)s",
                  {"role": run["role_id"]}).fetchall():
        ov.setdefault(o["resume_id"], {})[o["criterion"]] = o
    for r in rows:
        mine = ov.get(r["resume_id"], {})
        if r["status"] == "done":
            r["final"], r["gaps"] = scoring.total_score(r["evidence"], {k: v["score"] for k, v in mine.items()})
        else:
            r["final"], r["gaps"] = None, []
        r["overrides"] = mine
    rows.sort(key=lambda r: (r["final"] is None, -(r["final"] or 0), -r["similarity"]))
    for i, r in enumerate(rows):
        r["rank"] = i + 1 if r["final"] is not None else None
    return rows


def run_view(conn, org_id, run_id, shared: bool = False) -> dict | None:
    run = db.q(conn, org_id, "SELECT r.*, ro.title FROM runs r JOIN roles ro ON ro.id = r.role_id "
                             "WHERE r.org_id = %(org)s AND r.id = %(run)s", {"run": run_id}).fetchone()
    if not run:
        return None
    rows = _ranked(conn, org_id, run)
    prev = db.q(conn, org_id, "SELECT * FROM runs WHERE org_id = %(org)s AND role_id = %(role)s AND created_at < %(t)s "
                              "ORDER BY created_at DESC LIMIT 1", {"role": run["role_id"], "t": run["created_at"]}).fetchone()
    prev_rank = {r["resume_id"]: r["rank"] for r in _ranked(conn, org_id, prev)} if prev else {}
    short = {r["resume_id"] for r in db.q(conn, org_id, "SELECT resume_id FROM shortlist WHERE org_id = %(org)s "
                                                       "AND role_id = %(role)s", {"role": run["role_id"]}).fetchall()}
    cands = []
    for r in rows:
        p = r["profile"] or {}
        c = {"resume_id": str(r["resume_id"]), "rank": r["rank"], "status": r["status"], "error": r["error"],
             "score": r["final"], "ai_score": r["score"], "gaps": r["gaps"], "similarity": round(r["similarity"], 3),
             "highlighted": r["rank"] is not None and r["rank"] <= run["top_y"], "is_new": r["is_new"],
             "prev_rank": prev_rank.get(r["resume_id"]), "from_cache": r["from_cache"],
             "shortlisted": r["resume_id"] in short, "headline": p.get("headline"), "total_years": r["total_years"],
             "location": r["location"], "skills": (p.get("skills") or [])[:12],
             "evidence": r["evidence"] or [],
             "overrides": {k: {"score": v["score"], "note": v["note"], "by": v["actor"]} for k, v in r["overrides"].items()}}
        # The name is shown; email, phone and links never leave this function.
        c["name"] = decrypt_json(r["contact_encrypted"]).get("name") if r["contact_encrypted"] else None
        if not shared:
            c["file_name"] = decrypt(r["name_encrypted"]).decode()
        cands.append(c)
    done = [r for r in rows if r["status"] == "done"]
    tin = sum(r["tokens_in"] for r in rows)
    tout = sum(r["tokens_out"] for r in rows)
    stats = {"candidates": len(rows), "done": len(done), "waiting": sum(r["status"] in ("queued", "processing") for r in rows),
             "failed": sum(r["status"] == "failed" for r in rows), "reused": sum(r["from_cache"] for r in rows),
             "ai_calls": sum(1 for r in done if not r["from_cache"]), "tokens_in": tin + run["embed_tokens"],
             "tokens_out": tout, "cost_usd": ai.cost_usd(tin, tout, run["embed_tokens"]), "in_scope": run["in_scope"]}
    return {"run": {"id": str(run["id"]), "role_id": str(run["role_id"]), "title": run["title"], "status": run["status"],
                    "top_x": run["top_x"], "top_y": run["top_y"], "batch": run["batch"], "criteria": run["criteria"],
                    "created_at": run["created_at"].isoformat(),
                    "finished_at": run["finished_at"].isoformat() if run["finished_at"] else None},
            "stats": stats, "candidates": cands}
