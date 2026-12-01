"""Build the library: upload, import a folder, list, view, retry, delete."""
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from backend import db, files
from backend.auth import Caller, caller
from backend.ingest import accept, default_batch
from backend.security import decrypt, decrypt_json, email_hash

router = APIRouter(prefix="/api")
ROOT = Path(__file__).resolve().parents[2]       # the project folder


@router.post("/resumes/upload")
def upload(files_: list[UploadFile] = File(..., alias="files"), batch: str = Form(""), c: Caller = Depends(caller)):
    batch = batch.strip() or default_batch()
    with db.connect() as conn:
        out = [accept(conn, c.org_id, f.filename or "file", f.file.read(), batch, c.actor) for f in files_]
    return {"batch": batch, "files": out}


class FolderIn(BaseModel):
    path: str


@router.post("/resumes/import-folder")
def import_folder(body: FolderIn, c: Caller = Depends(caller)):
    """Stands in for a shared drive or an unzipped ATS export. Only folders inside the project are allowed."""
    folder = (ROOT / body.path).resolve()
    if ROOT not in folder.parents or not folder.is_dir():
        raise HTTPException(400, "the folder must exist inside the project folder")
    with db.connect() as conn:
        out = [accept(conn, c.org_id, p.name, p.read_bytes(), folder.name, c.actor)
               for p in sorted(folder.iterdir()) if p.is_file() and not p.name.startswith(".")]
    return {"batch": folder.name, "files": out}


def _row(r) -> dict:
    p = r["profile"] or {}
    return {"id": str(r["id"]), "file_name": decrypt(r["name_encrypted"]).decode(), "status": r["status"],
            "error": r["error"], "batch": r["batch"], "headline": p.get("headline"), "total_years": r["total_years"],
            "location": r["location"], "skills": (p.get("skills") or [])[:10], "created_at": r["created_at"].isoformat()}


@router.get("/resumes")
def list_resumes(c: Caller = Depends(caller)):
    with db.connect() as conn:
        rows = db.q(conn, c.org_id, "SELECT * FROM resumes WHERE org_id = %(org)s ORDER BY created_at DESC "
                                    "LIMIT 2000").fetchall()
    return [_row(r) for r in rows]


@router.get("/resumes/summary")
def summary(c: Caller = Depends(caller)):
    with db.connect() as conn:
        rows = db.q(conn, c.org_id, "SELECT status, count(*) AS n FROM resumes WHERE org_id = %(org)s "
                                    "GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


@router.get("/batches")
def batches(c: Caller = Depends(caller)):
    with db.connect() as conn:
        rows = db.q(conn, c.org_id, "SELECT batch, count(*) AS n FROM resumes WHERE org_id = %(org)s AND "
                                    "status = 'ready' GROUP BY batch ORDER BY max(created_at) DESC").fetchall()
    return [{"batch": r["batch"], "resumes": r["n"]} for r in rows]


def _get(conn, c: Caller, rid: str):
    try:
        r = db.q(conn, c.org_id, "SELECT * FROM resumes WHERE org_id = %(org)s AND id = %(id)s::uuid",
                 {"id": rid}).fetchone()
    except Exception:
        r = None
    if not r:
        raise HTTPException(404, "resume not found")
    return r


@router.get("/resumes/{rid}")
def get_resume(rid: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        r = _get(conn, c, rid)
        db.audit(conn, c.org_id, c.actor, "resume.viewed", rid)   # viewing contact details is logged
    out = _row(r)
    out["profile"] = r["profile"]
    out["text_redacted"] = r["text_redacted"]
    out["contact"] = decrypt_json(r["contact_encrypted"]) if r["contact_encrypted"] else None
    return out


@router.post("/resumes/{rid}/retry")
def retry(rid: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        _get(conn, c, rid)
        db.q(conn, c.org_id, "UPDATE resumes SET status = 'queued', attempts = 0, error = NULL, next_try_at = now() "
                             "WHERE org_id = %(org)s AND id = %(id)s AND status = 'failed'", {"id": rid})
    return {"ok": True}


def _erase(conn, c: Caller, r) -> None:
    files.delete(c.org_id, r["id"])
    if r["email_hash"]:
        db.q(conn, c.org_id, "INSERT INTO erased (org_id, email_hash) VALUES (%(org)s, %(h)s) ON CONFLICT DO NOTHING",
             {"h": r["email_hash"]})
    db.q(conn, c.org_id, "DELETE FROM resumes WHERE org_id = %(org)s AND id = %(id)s", {"id": r["id"]})  # cascades
    db.audit(conn, c.org_id, c.actor, "resume.erased", r["id"])


@router.delete("/resumes/{rid}")
def delete_resume(rid: str, c: Caller = Depends(caller)):
    with db.connect() as conn:
        _erase(conn, c, _get(conn, c, rid))
    return {"deleted": 1}


class EraseIn(BaseModel):
    email: str


@router.post("/privacy/erase")
def erase_by_email(body: EraseIn, c: Caller = Depends(caller)):
    """A candidate asks to be forgotten (GDPR / DPDP): delete everything about them, and block re-imports."""
    h = email_hash(body.email)
    with db.connect() as conn:
        rows = db.q(conn, c.org_id, "SELECT * FROM resumes WHERE org_id = %(org)s AND email_hash = %(h)s",
                    {"h": h}).fetchall()
        for r in rows:
            _erase(conn, c, r)
        db.q(conn, c.org_id, "INSERT INTO erased (org_id, email_hash) VALUES (%(org)s, %(h)s) ON CONFLICT DO NOTHING",
             {"h": h})
    return {"deleted": len(rows)}
