"""Understand the job, run searches, see results, change scores."""
from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from backend import ai, criteria, db, search
from backend.auth import Caller, caller
from backend.config import settings

router = APIRouter(prefix="/api")


def _role(conn, c: Caller, role_id: str):
    try:
        r = db.q(conn, c.org_id, "SELECT * FROM roles WHERE org_id = %(org)s AND id = %(id)s::uuid",
                 {"id": role_id}).fetchone()
    except Exception:
        r = None
    if not r:
        raise HTTPException(404, "role not found")
    return r


def _out(r) -> dict:
    return {"id": str(r["id"]), "title": r["title"], "jd_text": r["jd_text"], "criteria": r["criteria"],
            "criteria_version": r["criteria_version"], "created_at": r["created_at"].isoformat()}


class RoleIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    jd_text: str = Field(min_length=20, max_length=20000)


@router.post("/roles")
def create_role(body: RoleIn, c: Caller = Depends(caller)):
    """One AI call drafts the criteria; the recruiter edits them afterwards."""
    try:
        raw, tin, tout = ai.with_retry(ai.client().criteria, body.jd_text)
    except ai.AIBusy as e:
        raise HTTPException(503, f"The AI is busy, please try again in a minute ({e})")
    notes = []
    try:
        crit = criteria.clean(raw if isinstance(raw, dict) else {})
    except criteria.UnfairCriteria as e:      # drop unfair lines the AI copied from the JD, and say so
        notes.append(str(e))
        raw = {k: ([t for t in v if not criteria.UNFAIR.search(str(t))] if isinstance(v, list) else v)
               for k, v in raw.items()}
        crit = criteria.clean(raw)
    crit["title"] = crit["title"] or body.title
    with db.connect() as conn:
        ai.record_usage(conn, c.org_id, 1, tin, tout)
        r = db.q(conn, c.org_id, "INSERT INTO roles (org_id, title, jd_text, criteria) VALUES (%(org)s, %(t)s, %(jd)s, "
                                 "%(c)s) RETURNING *", {"t": body.title, "jd": body.jd_text, "c": Jsonb(crit)}).fetchone()
        db.audit(conn, c.org_id, c.actor, "role.created", r["id"])
    return {**_out(r), "notes": notes}


@router.get("/roles")
def list_roles(c: Caller = Depends(caller)):
    with db.connect() as conn:
        rows = db.q(conn, c.org_id, "SELECT * FROM roles WHERE org_id = %(org)s ORDER BY created_at DESC").fetchall()
    return [_out(r) for r in rows]


@router.get("/roles/{role_id}")
def get_role(role_id: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        r = _role(conn, c, role_id)
        runs = db.q(conn, c.org_id, "SELECT id, status, top_x, top_y, created_at FROM runs WHERE org_id = %(org)s "
                                    "AND role_id = %(id)s ORDER BY created_at DESC LIMIT 20", {"id": r["id"]}).fetchall()
    return {**_out(r), "runs": [{**x, "id": str(x["id"]), "created_at": x["created_at"].isoformat()} for x in runs]}


def _clean_or_422(body: dict) -> dict:
    try:
        return criteria.clean(body)
    except criteria.UnfairCriteria as e:
        raise HTTPException(422, str(e))


@router.put("/roles/{role_id}/criteria")
def update_criteria(role_id: str, body: dict, c: Caller = Depends(caller)):
    crit = _clean_or_422(body)
    with db.connect() as conn:
        _role(conn, c, role_id)
        r = db.q(conn, c.org_id, "UPDATE roles SET criteria = %(c)s, criteria_version = criteria_version + 1, "
                                 "updated_at = now() WHERE org_id = %(org)s AND id = %(id)s RETURNING *",
                 {"c": Jsonb(crit), "id": role_id}).fetchone()
        db.audit(conn, c.org_id, c.actor, "criteria.updated", role_id, {"version": r["criteria_version"]})
    return _out(r)


class ScopeIn(BaseModel):
    criteria: dict | None = None
    batch: str | None = None


@router.post("/roles/{role_id}/scope")
def scope(role_id: str, body: dict, c: Caller = Depends(caller)):
    """How many resumes pass the filters: plain SQL, no AI."""
    batch = body.pop("batch", None)
    crit = _clean_or_422(body)
    with db.connect() as conn:
        _role(conn, c, role_id)
        return {"in_scope": search.count_in_scope(conn, c.org_id, crit, batch)}


class RunIn(BaseModel):
    top_x: int = Field(20, ge=1)
    top_y: int = Field(5, ge=1)
    batch: str | None = None


@router.post("/roles/{role_id}/runs")
def start_run(role_id: str, body: RunIn, c: Caller = Depends(caller)):
    top_x = min(body.top_x, settings().max_top_x)          # cost cap
    with db.connect() as conn:
        role = _role(conn, c, role_id)
        try:
            run_id = search.start_run(conn, c.org_id, role, top_x, min(body.top_y, top_x), body.batch or None, c.actor)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except ai.AIBusy as e:
            raise HTTPException(503, f"The AI is busy, please try again in a minute ({e})")
    return {"run_id": run_id}


@router.get("/runs/{run_id}")
def get_run(run_id: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        try:
            view = search.run_view(conn, c.org_id, run_id)
        except Exception:
            view = None
    if not view:
        raise HTTPException(404, "search not found")
    return view


class OverrideIn(BaseModel):
    criterion: str
    score: int = Field(ge=0, le=2)
    note: str = Field("", max_length=300)


@router.put("/runs/{run_id}/candidates/{resume_id}/override")
def override(run_id: str, resume_id: str, body: OverrideIn, c: Caller = Depends(caller)):
    """The recruiter disagrees with a score. Kept for later runs of the same role, and logged."""
    with db.connect() as conn:
        run = db.q(conn, c.org_id, "SELECT role_id FROM runs WHERE org_id = %(org)s AND id = %(id)s::uuid",
                   {"id": run_id}).fetchone()
        if not run:
            raise HTTPException(404, "search not found")
        db.q(conn, c.org_id, "INSERT INTO overrides (org_id, role_id, resume_id, criterion, score, note, actor) "
                             "VALUES (%(org)s, %(role)s, %(r)s, %(cr)s, %(s)s, %(n)s, %(a)s) "
                             "ON CONFLICT (role_id, resume_id, criterion) DO UPDATE SET score = EXCLUDED.score, "
                             "note = EXCLUDED.note, actor = EXCLUDED.actor, created_at = now()",
             {"role": run["role_id"], "r": resume_id, "cr": body.criterion, "s": body.score, "n": body.note,
              "a": c.actor})
        db.audit(conn, c.org_id, c.actor, "score.changed", resume_id, {"criterion": body.criterion,
                                                                       "score": body.score})
    return {"ok": True}


@router.delete("/runs/{run_id}/candidates/{resume_id}/override")
def clear_override(run_id: str, resume_id: str, criterion: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        db.q(conn, c.org_id, "DELETE FROM overrides WHERE org_id = %(org)s AND resume_id = %(r)s AND criterion = %(cr)s "
                             "AND role_id = (SELECT role_id FROM runs WHERE org_id = %(org)s AND id = %(run)s::uuid)",
             {"r": resume_id, "cr": criterion, "run": run_id})
    return {"ok": True}


@router.get("/usage")
def usage(c: Caller = Depends(caller)):
    with db.connect() as conn:
        r = db.q(conn, c.org_id, "SELECT calls, tokens_in, tokens_out FROM usage WHERE org_id = %(org)s "
                                 "AND day = current_date").fetchone() or {"calls": 0, "tokens_in": 0, "tokens_out": 0}
    return {**r, "daily_limit": settings().daily_ai_calls, "cost_usd": ai.cost_usd(r["tokens_in"], r["tokens_out"])}
