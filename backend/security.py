"""Encryption and fingerprints."""
import hashlib
import hmac
import json

from cryptography.fernet import Fernet

from backend.config import settings


def _fernet() -> Fernet:
    key = settings().encryption_key
    if not key:
        raise RuntimeError("ENCRYPTION_KEY is not set in .env")
    return Fernet(key.encode())


def encrypt(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt(data: bytes) -> bytes:
    return _fernet().decrypt(bytes(data))


def encrypt_json(obj) -> bytes:
    return encrypt(json.dumps(obj).encode())


def decrypt_json(data: bytes):
    return json.loads(decrypt(data))


def sha256(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def email_hash(email: str) -> str:
    """Keyed fingerprint of an email: finds a person for deletion without storing the email in plain text."""
    return hmac.new(settings().hash_secret.encode(), email.strip().lower().encode(), hashlib.sha256).hexdigest()
