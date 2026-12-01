"""The status column is the queue: claiming, priority, retries and crash recovery."""
from backend import ai, db, worker
from tests.conftest import drain
import pytest

from tests.helpers import docx_bytes, resume


@pytest.fixture(autouse=True)
def empty_queue(fake_ai):
    drain()   # other tests may have left work behind; start each test with an empty queue


def upload(client, n=2):
    files = [("files", (f"cv{i}.docx", docx_bytes(resume(name=f"Person Number{i}", seed=i)),
                        "application/octet-stream")) for i in range(n)]
    return client.post("/api/resumes/upload", files=files).json()


def statuses(org_id):
    with db.connect() as conn:
        rows = db.q(conn, org_id, "SELECT status FROM resumes WHERE org_id = %(org)s").fetchall()
    return sorted(r["status"] for r in rows)


def test_two_workers_never_take_the_same_row(client, org):
    upload(client, 2)
    with db.connect() as a, db.connect() as b:
        first = worker.claim(a, "resumes")
        second = worker.claim(b, "resumes")
        assert first and second and first["id"] != second["id"]
        assert worker.claim(b, "resumes") is None      # both rows are taken


def test_crashed_job_goes_back_to_the_queue(client, org):
    upload(client, 1)
    with db.connect() as conn:
        conn.execute("UPDATE resumes SET status='processing', locked_at = now() - interval '10 minutes' "
                     "WHERE org_id = %s", (org["id"],))
    worker.reset_stale()
    assert statuses(org["id"]) == ["queued"]


def test_busy_ai_puts_the_job_back_without_failing_it(client, org, fake_ai):
    upload(client, 1)
    fake_ai.busy = True
    worker.run_once()
    with db.connect() as conn:
        r = db.q(conn, org["id"], "SELECT status, error, next_try_at > now() AS later FROM resumes "
                                  "WHERE org_id = %(org)s").fetchone()
    assert r["status"] == "queued" and r["later"] and "busy" in r["error"]
    fake_ai.busy = False
    with db.connect() as conn:
        conn.execute("UPDATE resumes SET next_try_at = now() WHERE org_id = %s", (org["id"],))
    drain()
    assert statuses(org["id"]) == ["ready"]


def test_broken_ai_answers_fail_after_three_tries(client, org, fake_ai):
    upload(client, 1)
    fake_ai.broken = True
    for _ in range(3):
        with db.connect() as conn:
            conn.execute("UPDATE resumes SET next_try_at = now() WHERE org_id = %s", (org["id"],))
        worker.run_once()
    assert statuses(org["id"]) == ["failed"]
    fake_ai.broken = False


def test_search_jobs_go_before_import_jobs(client, org, fake_ai):
    upload(client, 1)
    drain()
    role = client.post("/api/roles", json={"title": "Backend", "jd_text": "Must have Python and PostgreSQL. "
                                                                          "Backend engineer role."}).json()
    upload_more = [("files", ("late.docx", docx_bytes(resume(name="Late Person", seed=42)), "x"))]
    client.post("/api/resumes/upload", files=upload_more)
    client.post(f"/api/roles/{role['id']}/runs", json={"top_x": 10, "top_y": 3})
    worker.run_once()
    with db.connect() as conn:
        done = db.q(conn, org["id"], "SELECT count(*) AS n FROM results WHERE org_id = %(org)s AND status='done'").fetchone()
        queued = db.q(conn, org["id"], "SELECT count(*) AS n FROM resumes WHERE org_id = %(org)s "
                                       "AND status='queued'").fetchone()
    assert done["n"] == 1 and queued["n"] == 1


def test_daily_limit_makes_jobs_wait(client, org, fake_ai, monkeypatch):
    upload(client, 1)
    monkeypatch.setattr(ai, "limit_reached", lambda conn, org_id: True)
    worker.run_once()
    with db.connect() as conn:
        r = db.q(conn, org["id"], "SELECT status, error FROM resumes WHERE org_id = %(org)s").fetchone()
    assert r["status"] == "queued" and "daily AI limit" in r["error"]
