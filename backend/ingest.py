"""Building the library: accept an upload, then (in the background) turn the file into a searchable profile."""
import uuid
from datetime import datetime

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from backend import ai, db, facts, files
from backend.redact import redact
from backend.security import email_hash, encrypt, encrypt_json, sha256
from backend.validate import BadFile, check_file, extract_text, file_type, looks_like_resume, normalize


def default_batch() -> str:
    return "Upload " + datetime.now().strftime("%d %b %H:%M")


def accept(conn, org_id, filename: str, data: bytes, batch: str, actor: str) -> dict:
    """Checks 2-4, then save the encrypted file with status = queued. Fast: no AI here."""
    problem = check_file(filename, data)
    if problem:
        return {"file_name": filename, "status": "rejected", "error": problem}
    fhash = sha256(data)
    common = {"batch": batch, "name": encrypt(filename.encode()), "type": file_type(filename), "size": len(data),
              "hash": fhash}
    if db.q(conn, org_id, "SELECT 1 FROM resumes WHERE org_id = %(org)s AND file_hash = %(hash)s",
            {"hash": fhash}).fetchone():
        db.q(conn, org_id, "INSERT INTO resumes (org_id, batch, name_encrypted, file_type, file_size, file_hash, status, "
                           "error) VALUES (%(org)s, %(batch)s, %(name)s, %(type)s, %(size)s, %(hash)s, 'duplicate', "
                           "'exact copy of a file already uploaded')", common)
        return {"file_name": filename, "status": "duplicate", "error": "exact copy of a file already uploaded"}
    rid = uuid.uuid4()
    files.save(org_id, rid, data)
    db.q(conn, org_id, "INSERT INTO resumes (id, org_id, batch, name_encrypted, file_type, file_size, file_hash) "
                       "VALUES (%(id)s, %(org)s, %(batch)s, %(name)s, %(type)s, %(size)s, %(hash)s)", {"id": rid, **common})
    db.audit(conn, org_id, actor, "resume.uploaded", rid, {"batch": batch})
    return {"file_name": filename, "status": "queued", "id": str(rid)}


def _finish(org_id, rid, status: str, error: str | None = None, **cols) -> None:
    sets = ", ".join(f"{k} = %({k})s" for k in cols)
    with db.connect() as conn:
        db.q(conn, org_id, f"UPDATE resumes SET status = %(status)s, error = %(error)s, locked_at = NULL, "
                           f"processed_at = now(){', ' + sets if sets else ''} WHERE org_id = %(org)s AND id = %(id)s",
             {"status": status, "error": error, "id": rid, **cols})


def summary_text(p: dict) -> str:
    """What the resume's vector is made from: who they are and what they did."""
    roles = "; ".join(f'{r.get("title", "")} at {r.get("employer", "")}' for r in p.get("roles", [])[:5])
    return f'{p.get("headline", "")}. Skills: {", ".join(p.get("skills", [])[:30])}. Roles: {roles}. ' \
           f'{p.get("total_years", 0)} years.'


def process(row: dict) -> None:
    """The worker's job for one queued resume (checks 5-7, then profile and vector)."""
    org_id, rid = row["org_id"], row["id"]
    try:
        text = extract_text(row["file_type"], files.load(org_id, rid))
    except BadFile as e:
        return _finish(org_id, rid, "failed", str(e))
    if len(text) < 200:
        return _finish(org_id, rid, "needs_ocr", "almost no text: probably a scanned image (OCR is not supported)")
    ok, reason = looks_like_resume(text)
    if not ok:
        return _finish(org_id, rid, "not_resume", reason)
    thash = sha256(normalize(text))
    with db.connect() as conn:
        same = db.q(conn, org_id, "SELECT id FROM resumes WHERE org_id = %(org)s AND text_hash = %(h)s AND id <> %(id)s "
                                  "AND status IN ('ready', 'processing')", {"h": thash, "id": rid}).fetchone()
    if same:
        return _finish(org_id, rid, "duplicate", "same resume as another file (different format)", text_hash=thash)

    clean, contact = redact(text)
    ehash = email_hash(contact["email"]) if contact["email"] else None
    if ehash:
        with db.connect() as conn:
            if db.q(conn, org_id, "SELECT 1 FROM erased WHERE org_id = %(org)s AND email_hash = %(h)s",
                    {"h": ehash}).fetchone():
                files.delete(org_id, rid)
                return _finish(org_id, rid, "blocked", "this person asked for their data to be deleted; not imported")

    with db.connect() as conn:
        if ai.limit_reached(conn, org_id):
            raise ai.AIBusy("daily AI limit reached for this organisation; it will continue tomorrow")
    profile, tin, tout = ai.with_retry(ai.client().profile, clean)
    profile = profile if isinstance(profile, dict) else {}
    profile["skills"] = sorted({facts.skill(s) for s in profile.get("skills") or [] if str(s).strip()})[:60]
    profile["roles"] = [r for r in profile.get("roles") or [] if isinstance(r, dict)][:15]
    profile["total_years"] = facts.total_years(profile["roles"])         # counted in code, not by the AI
    profile["location"] = facts.city(profile.get("location"))
    profile["company_types"] = [t for t in profile.get("company_types") or [] if t in facts.COMPANY_TYPES]
    vectors, etok = ai.with_retry(ai.client().embed, [summary_text(profile)], "document")
    with db.connect() as conn:
        ai.record_usage(conn, org_id, 2, tin + etok, tout)
    try:
        _finish(org_id, rid, "ready", None, text_hash=thash, contact_encrypted=encrypt_json(contact),
                email_hash=ehash, text_redacted=clean, profile=Jsonb(profile), embedding=vectors[0],
                total_years=profile["total_years"], location=profile["location"],
                company_types=profile["company_types"], tokens_in=tin + etok, tokens_out=tout)
    except UniqueViolation:   # another worker finished the same CV (other format) a moment earlier
        _finish(org_id, rid, "duplicate", "same resume as another file (different format)")
