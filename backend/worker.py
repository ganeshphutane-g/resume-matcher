"""The background worker. The status column is the queue:

    queued  = not processed yet      processing = a worker has it      done / ready / ... = processed

Each worker repeats: take the oldest queued row (locking it so no other worker takes it), do the job, save
the result, take the next one. Search jobs go before import jobs, because a recruiter is waiting on screen.
"""
import logging
import threading
import time

from backend import ai, db, ingest, search
from backend.config import settings
from backend.validate import BadFile

log = logging.getLogger("worker")
MAX_ATTEMPTS = 3
STALE_MINUTES = 5


def claim(conn, table: str) -> dict | None:
    """Take the next job: the oldest queued row nobody else has locked (FOR UPDATE SKIP LOCKED)."""
    order = "created_at" if table == "resumes" else "updated_at"
    return conn.execute(
        f"UPDATE {table} SET status = 'processing', locked_at = now(), attempts = attempts + 1 "
        f"WHERE id = (SELECT id FROM {table} WHERE status = 'queued' AND next_try_at <= now() "
        f"ORDER BY {order} LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *").fetchone()


def _requeue(table: str, row: dict, error: str, delay_s: int, count_attempt: bool) -> None:
    """Put a job back in the queue for later, or mark it failed after 3 real failures."""
    attempts = row["attempts"] if count_attempt else row["attempts"] - 1
    status = "failed" if count_attempt and attempts >= MAX_ATTEMPTS else "queued"
    with db.connect() as conn:
        conn.execute(f"UPDATE {table} SET status = %s, error = %s, attempts = %s, locked_at = NULL, "
                     f"next_try_at = now() + make_interval(secs => %s) WHERE id = %s",
                     (status, error[:300], attempts, delay_s, row["id"]))
        if table == "results" and status == "failed":
            search.finish_run_if_done(conn, row["org_id"], row["run_id"])


def run_once() -> bool:
    """Do one job if there is one. Returns False when the queue is empty."""
    for table, handler in (("results", search.judge), ("resumes", ingest.process)):   # searches first
        with db.connect() as conn:
            row = claim(conn, table)
        if not row:
            continue
        try:
            handler(row)
        except ai.AIBusy as e:                      # not the job's fault: wait and retry, no attempt used up
            _requeue(table, row, str(e), 30, count_attempt=False)
        except BadFile as e:
            _requeue(table, row, str(e), 0, count_attempt=True)
        except Exception as e:                      # bad AI answer or a bug: up to 3 tries, then failed
            log.exception("job failed")
            _requeue(table, row, f"{type(e).__name__}: {e}", 10, count_attempt=True)
        return True
    return False


def reset_stale() -> int:
    """A job stuck in 'processing' for 5 minutes means its worker died: put it back in the queue."""
    n = 0
    with db.connect() as conn:
        for table in ("results", "resumes"):
            n += conn.execute(f"UPDATE {table} SET status = 'queued', locked_at = NULL WHERE status = 'processing' "
                              f"AND locked_at < now() - make_interval(mins => %s)", (STALE_MINUTES,)).rowcount
    return n


def _loop(stop: threading.Event) -> None:
    last_sweep = 0.0
    while not stop.is_set():
        try:
            if time.time() - last_sweep > 60:
                reset_stale()
                last_sweep = time.time()
            if not run_once():
                stop.wait(1.0)                      # nothing to do: check again in a second
        except Exception:
            log.exception("worker loop error")
            stop.wait(2.0)


def start(threads: int | None = None) -> threading.Event:
    stop = threading.Event()
    for i in range(threads or settings().worker_threads):
        threading.Thread(target=_loop, args=(stop,), name=f"worker-{i}", daemon=True).start()
    log.info("background worker started with %s threads", threads or settings().worker_threads)
    return stop


if __name__ == "__main__":       # run extra workers as separate processes:  python -m backend.worker
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(threadName)s %(message)s")
    db.pool()
    start().wait()
