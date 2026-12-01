"""Shortlist, share with a hiring manager, and the audit log."""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend import db, search
from backend.auth import Caller, caller
from backend.security import sha256

router = APIRouter(prefix="/api")


@router.post("/roles/{role_id}/shortlist/{resume_id}")
def add(role_id: str, resume_id: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        db.q(conn, c.org_id, "INSERT INTO shortlist (org_id, role_id, resume_id) SELECT %(org)s, ro.id, re.id "
                             "FROM roles ro, resumes re WHERE ro.org_id = %(org)s AND re.org_id = %(org)s "
                             "AND ro.id = %(role)s::uuid AND re.id = %(r)s::uuid ON CONFLICT DO NOTHING",
             {"role": role_id, "r": resume_id})
        db.audit(conn, c.org_id, c.actor, "shortlist.added", resume_id, {"role": role_id})
    return {"ok": True}


@router.delete("/roles/{role_id}/shortlist/{resume_id}")
def remove(role_id: str, resume_id: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        db.q(conn, c.org_id, "DELETE FROM shortlist WHERE org_id = %(org)s AND role_id = %(role)s::uuid "
                             "AND resume_id = %(r)s::uuid", {"role": role_id, "r": resume_id})
    return {"ok": True}


class ShareIn(BaseModel):
    days: int = Field(7, ge=1, le=30)


@router.post("/runs/{run_id}/share")
def share(run_id: str, body: ShareIn, c: Caller = Depends(caller)):
    """A random link for the hiring manager. Only its fingerprint is stored; it expires."""
    token = secrets.token_urlsafe(24)
    with db.connect() as conn:
        run = db.q(conn, c.org_id, "SELECT role_id FROM runs WHERE org_id = %(org)s AND id = %(id)s::uuid",
                   {"id": run_id}).fetchone()
        if not run:
            raise HTTPException(404, "search not found")
        link = db.q(conn, c.org_id, "INSERT INTO share_links (org_id, role_id, run_id, token_hash, expires_at) VALUES "
                                    "(%(org)s, %(role)s, %(run)s, %(h)s, %(exp)s) RETURNING id, expires_at",
                    {"role": run["role_id"], "run": run_id, "h": sha256(token),
                     "exp": datetime.now(timezone.utc) + timedelta(days=body.days)}).fetchone()
        db.audit(conn, c.org_id, c.actor, "share.created", link["id"], {"run": run_id, "days": body.days})
    return {"id": str(link["id"]), "token": token, "url": f"/shared/{token}", "expires_at": link["expires_at"].isoformat()}


@router.delete("/share/{link_id}")
def revoke(link_id: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        db.q(conn, c.org_id, "UPDATE share_links SET revoked = true WHERE org_id = %(org)s AND id = %(id)s::uuid",
             {"id": link_id})
        db.audit(conn, c.org_id, c.actor, "share.revoked", link_id)
    return {"ok": True}


@router.get("/shared/{token}")
def shared_view(token: str):
    """What the hiring manager sees: the shortlisted candidates, scores and evidence. No email, phone or links."""
    with db.connect() as conn:
        link = conn.execute("SELECT * FROM share_links WHERE token_hash = %s AND NOT revoked AND expires_at > now()",
                            (sha256(token),)).fetchone()
        if not link:
            raise HTTPException(404, "this link is invalid or has expired")
        view = search.run_view(conn, link["org_id"], link["run_id"], shared=True)
        short = {str(r["resume_id"]) for r in db.q(conn, link["org_id"], "SELECT resume_id FROM shortlist "
                                                                        "WHERE org_id = %(org)s AND role_id = %(role)s",
                                                   {"role": link["role_id"]}).fetchall()}
        db.audit(conn, link["org_id"], "hiring-manager", "share.viewed", link["id"])
    cands = [x for x in view["candidates"] if x["resume_id"] in short]
    return {"title": view["run"]["title"], "criteria": view["run"]["criteria"], "candidates": cands,
            "expires_at": link["expires_at"].isoformat()}


@router.get("/audit")
def audit_log(c: Caller = Depends(caller)):
    with db.connect() as conn:
        rows = db.q(conn, c.org_id, "SELECT actor, action, target, details, at FROM audit_log WHERE org_id = %(org)s "
                                    "ORDER BY at DESC LIMIT 200").fetchall()
    return [{**r, "at": r["at"].isoformat()} for r in rows]
