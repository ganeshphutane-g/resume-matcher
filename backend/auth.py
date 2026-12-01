"""Which org is calling? Real login is out of scope, so each org has an API key, sent as X-Org-Key.
The org always comes from the key, never from anything the browser chooses."""
from dataclasses import dataclass

from fastapi import Header, HTTPException

from backend import db


@dataclass
class Caller:
    org_id: str
    org_name: str
    actor: str


def caller(x_org_key: str | None = Header(None), x_user: str = Header("recruiter")) -> Caller:
    org = db.org_for_key(x_org_key) if x_org_key else None
    if not org:
        raise HTTPException(401, "missing or wrong organisation key (X-Org-Key)")
    return Caller(str(org["id"]), org["name"], x_user[:60])
