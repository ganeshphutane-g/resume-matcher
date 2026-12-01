"""Original files on disk, encrypted, one folder per org: uploads/<org_id>/<resume_id>."""
import os

from backend.config import settings
from backend.security import decrypt, encrypt


def _path(org_id, resume_id) -> str:
    return os.path.join(settings().upload_dir, str(org_id), str(resume_id))


def save(org_id, resume_id, data: bytes) -> None:
    os.makedirs(os.path.dirname(_path(org_id, resume_id)), exist_ok=True)
    with open(_path(org_id, resume_id), "wb") as f:
        f.write(encrypt(data))


def load(org_id, resume_id) -> bytes:
    with open(_path(org_id, resume_id), "rb") as f:
        return decrypt(f.read())


def delete(org_id, resume_id) -> None:
    try:
        os.remove(_path(org_id, resume_id))
    except FileNotFoundError:
        pass
