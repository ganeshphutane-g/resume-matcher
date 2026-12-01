"""Database access. Every query about a company's data goes through q(), which insists on org_id."""
from contextlib import contextmanager
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from backend.config import settings
from backend.security import sha256

_pool: ConnectionPool | None = None


def init_db() -> None:
    """Create the tables if they are missing. An advisory lock makes several processes starting at once take turns."""
    with psycopg.connect(settings().database_url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(4242)")
        try:
            conn.execute((Path(__file__).parent / "schema.sql").read_text())
        finally:
            conn.execute("SELECT pg_advisory_unlock(4242)")


def _configure(conn) -> None:
    conn.autocommit = True
    register_vector(conn)
    conn.autocommit = False


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        init_db()
        _pool = ConnectionPool(settings().database_url, min_size=2, max_size=20, configure=_configure,
                               kwargs={"row_factory": dict_row}, open=True)
    return _pool


@contextmanager
def connect():
    """One transaction: committed at the end, rolled back on any error."""
    with pool().connection() as conn:
        yield conn


def q(conn, org_id, sql: str, params: dict | None = None):
    """Run a query for one org. Refuses SQL that does not filter by org_id."""
    if "org_id" not in sql:
        raise ValueError("every query on company data must filter by org_id")
    return conn.execute(sql, {"org": org_id, **(params or {})})


def create_org(name: str, api_key: str) -> str:
    with connect() as conn:
        row = conn.execute("INSERT INTO orgs (name, api_key_hash) VALUES (%s, %s) "
                           "ON CONFLICT (api_key_hash) DO UPDATE SET name = EXCLUDED.name RETURNING id",
                           (name, sha256(api_key))).fetchone()
    return str(row["id"])


def org_for_key(api_key: str) -> dict | None:
    with connect() as conn:
        return conn.execute("SELECT id, name FROM orgs WHERE api_key_hash = %s", (sha256(api_key),)).fetchone()


def audit(conn, org_id, actor: str, action: str, target=None, details: dict | None = None) -> None:
    from psycopg.types.json import Jsonb
    q(conn, org_id, "INSERT INTO audit_log (org_id, actor, action, target, details) "
                    "VALUES (%(org)s, %(actor)s, %(action)s, %(target)s, %(details)s)",
      {"actor": actor, "action": action, "target": str(target) if target else None, "details": Jsonb(details or {})})


def reset_test_database() -> None:
    """Tests only: start from an empty database."""
    global _pool
    if not settings().database_url.rsplit("/", 1)[-1].endswith("_test"):
        raise RuntimeError("refusing to wipe a database whose name does not end in _test")
    with psycopg.connect(settings().database_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    if _pool:
        _pool.close()
        _pool = None
    pool()
