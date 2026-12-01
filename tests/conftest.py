"""Test setup: a separate database, the fake AI, and the worker run by hand (not in threads)."""
import os
import secrets
import tempfile

from cryptography.fernet import Fernet

os.environ["DATABASE_URL"] = "postgresql://postgres:postgres@localhost:5433/matcher_test"
os.environ["RUN_WORKER"] = "false"
os.environ["AI_PROVIDER"] = "fake"
os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["HASH_SECRET"] = "test-secret"
os.environ["AI_RETRY_WAIT_S"] = "0"
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="matcher-test-")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import ai, db, worker  # noqa: E402
from backend.fake_ai import FakeAI  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def fresh_database():
    db.reset_test_database()
    yield


@pytest.fixture
def fake_ai():
    fake = FakeAI()
    ai.set_client(fake)
    yield fake
    ai.set_client(None)


def new_org(name="Org"):
    key = "key-" + secrets.token_hex(8)
    org_id = db.create_org(f"{name} {secrets.token_hex(3)}", key)
    return {"id": org_id, "key": key}


@pytest.fixture
def org():
    return new_org("Acme")


@pytest.fixture
def client(org, fake_ai):
    c = TestClient(app)
    c.headers.update({"X-Org-Key": org["key"], "X-User": "tester"})
    return c


def drain(limit=500):
    """Run the background worker by hand until nothing is left to do."""
    n = 0
    while worker.run_once() and n < limit:
        n += 1
    return n
