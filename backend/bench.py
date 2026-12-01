"""Load test for the brief's numbers, run against a separate database (matcher_bench) and the stand-in AI
made slow and flaky like a real provider. It never touches the real Gemini quota or the demo data.

    uv run python -m backend.bench           # seed (first time ~2 min), then retrieval, burst, crash, re-run

Results are printed and saved to data/bench/simple-results.json.
"""
import os

BENCH_DB = "postgresql://postgres:postgres@localhost:5433/matcher_bench"
os.environ.update({"DATABASE_URL": BENCH_DB, "AI_PROVIDER": "fake", "RUN_WORKER": "false",
                   "UPLOAD_DIR": "data/bench/uploads", "AI_RETRY_WAIT_S": "0.5",
                   "DAILY_AI_CALLS": "1000000"})   # the daily cap is tested in tests/; here it would stop the load test

import json  # noqa: E402
import random  # noqa: E402
import signal  # noqa: E402
import statistics  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402

import httpx  # noqa: E402
import psycopg  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

from backend import criteria, db, facts, search  # noqa: E402
from backend.fake_ai import FakeAI  # noqa: E402
from backend.ingest import summary_text  # noqa: E402
from backend.make_samples import ARCHETYPES, CITIES, FEMALE, MALE, make_resume  # noqa: E402
from backend.redact import redact  # noqa: E402
from backend.security import encrypt, encrypt_json, sha256  # noqa: E402

ORGS = {"large": ("Bench Large", "bench-large-key", 5000), "small": ("Bench Small", "bench-small-key", 300)}
PORT = 8010
API = f"http://127.0.0.1:{PORT}/api"
SLOW = {"FAKE_AI_LATENCY": "0.8,2.0", "FAKE_AI_BUSY_RATE": "0.05", "WORKER_THREADS": "8", "STALE_SECONDS": "15"}
SKILLS = sorted({s for a in ARCHETYPES.values() for s in a["skills"]})
OUT = {}


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))], 1) if xs else None


def summary(xs):
    return {"n": len(xs), "p50": pct(xs, 50), "p95": pct(xs, 95), "max": round(max(xs), 1) if xs else None}


def ensure_db():
    with psycopg.connect(BENCH_DB.rsplit("/", 1)[0] + "/postgres", autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = 'matcher_bench'").fetchone():
            c.execute("CREATE DATABASE matcher_bench")
    db.pool()
    with db.connect() as conn:          # each bench run starts with no searches and no usage (bench database only)
        conn.execute("DELETE FROM runs; DELETE FROM roles; DELETE FROM usage;")
    return {k: db.create_org(name, key) for k, (name, key, _) in ORGS.items()}


def seed(orgs):
    """Fill the bench orgs with synthetic resumes. The profile and vector are made by the stand-in AI, directly
    (no files, no queue): this measures search at size, not import speed."""
    fake = FakeAI()
    names = FEMALE + MALE
    report = {}
    for key, (_, _, target) in ORGS.items():
        org = orgs[key]
        with db.connect() as conn:
            have = db.q(conn, org, "SELECT count(*) AS n FROM resumes WHERE org_id = %(org)s").fetchone()["n"]
        t0, rng = time.time(), random.Random(key + str(have))
        while have < target:
            rows = []
            for _ in range(min(250, target - have)):
                have += 1
                name = rng.choice(names).split()[0] + " " + rng.choice(names).split()[-1]
                text = make_resume(rng, name, "Female", rng.choice(list(ARCHETYPES)), round(rng.uniform(0.5, 15), 1),
                                   rng.choice(CITIES), rng.random() < 0.3).replace("@example.com", f"{have}@example.com")
                clean, contact = redact(text)
                p, _, _ = fake.profile(clean)
                p["skills"] = sorted({facts.skill(s) for s in p["skills"]})
                p["total_years"] = facts.total_years(p["roles"])
                p["location"] = facts.city(p["location"])
                vec = fake.embed([summary_text(p)], "document")[0][0]
                rows.append({"id": uuid.uuid4(), "org": org, "name": encrypt(f"{name}.pdf".encode()),
                             "fh": sha256(text + "f"), "th": sha256(text), "c": encrypt_json(contact), "t": clean,
                             "p": Jsonb(p), "e": vec, "y": p["total_years"], "l": p["location"],
                             "ct": p["company_types"]})
            with db.connect() as conn:
                conn.cursor().executemany(
                    "INSERT INTO resumes (id, org_id, batch, name_encrypted, file_type, file_size, file_hash, text_hash, "
                    "status, contact_encrypted, text_redacted, profile, embedding, total_years, location, company_types, "
                    "processed_at) VALUES (%(id)s, %(org)s, 'bench', %(name)s, 'pdf', 1000, %(fh)s, %(th)s, 'ready', "
                    "%(c)s, %(t)s, %(p)s, %(e)s, %(y)s, %(l)s, %(ct)s, now())", rows)
            print(f"  seeded {key}: {have}/{target}", flush=True)
        report[key] = {"resumes": have, "seconds": round(time.time() - t0, 1)}
    OUT["seed"] = report


def random_criteria(rng, tag):
    s = rng.sample(SKILLS, 7)
    return criteria.clean({"title": f"Engineer {tag}", "must_have": s[:4], "nice_to_have": s[4:]})


def bench_retrieval(orgs):
    fake, rng, out = FakeAI(), random.Random(7), {}
    for label, filt in (("no filters", {}), ("location + min 4 years", {"location": ["bengaluru"], "min_years": 4})):
        ms, scope = [], 0
        for k in range(40):
            c = {**random_criteria(rng, k), **filt}
            qvec = fake.embed([criteria.query_text(c)], "query")[0][0]
            t = time.perf_counter()
            with db.connect() as conn:
                scope = search.count_in_scope(conn, orgs["large"], c)
                got = search.closest(conn, orgs["large"], c, qvec, 50)
            ms.append((time.perf_counter() - t) * 1000)
            assert len(got) == min(50, scope)
        out[label] = {"resumes_in_org": ORGS["large"][2], "in_scope": scope, "filter_and_search_ms": summary(ms)}
    OUT["retrieval"] = out


class Stack:
    """The API (with its built-in worker) plus one extra worker process, both using the slow, flaky stand-in."""

    def __enter__(self):
        env = {**os.environ, **SLOW}
        os.makedirs("data/bench", exist_ok=True)
        self.api = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(PORT),
                                     "--log-level", "warning"], env={**env, "RUN_WORKER": "true"},
                                    stdout=open("data/bench/api.log", "w"), stderr=subprocess.STDOUT)
        self.worker = subprocess.Popen([sys.executable, "-m", "backend.worker"], env=env,
                                       stdout=open("data/bench/worker.log", "w"), stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                if httpx.get(f"{API}/health").status_code == 200:
                    return self
            except httpx.HTTPError:
                time.sleep(0.5)
        raise RuntimeError("bench API did not start; see data/bench/api.log")

    def __exit__(self, *exc):
        for p in (self.api, self.worker):
            if p.poll() is None:
                p.send_signal(signal.SIGTERM)
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()


def make_roles(org, n, tag):
    rng, ids = random.Random(tag), []
    with db.connect() as conn:
        for i in range(n):
            c = random_criteria(rng, f"{tag}-{i}")
            r = db.q(conn, org, "INSERT INTO roles (org_id, title, jd_text, criteria) VALUES (%(org)s, %(t)s, 'bench', "
                                "%(c)s) RETURNING id", {"t": c["title"], "c": Jsonb(c)}).fetchone()
            ids.append(str(r["id"]))
    return ids


def start(key, role, top_x=20):
    t = time.perf_counter()
    r = httpx.post(f"{API}/roles/{role}/runs", headers={"X-Org-Key": key}, json={"top_x": top_x, "top_y": 5}, timeout=60)
    r.raise_for_status()
    return r.json()["run_id"], (time.perf_counter() - t) * 1000


def wait(runs, timeout=900):
    t0 = time.time()
    while time.time() - t0 < timeout:
        with db.connect() as conn:
            left = conn.execute("SELECT count(*) AS n FROM runs WHERE id = ANY(%s::uuid[]) AND status = 'running'",
                                (runs,)).fetchone()["n"]
        if not left:
            return
        time.sleep(1)
    raise TimeoutError(f"{left} searches still running")


def collect(runs):
    with db.connect() as conn:
        r = conn.execute(
            "SELECT extract(epoch FROM u.finished_at - u.created_at) AS total, "
            "(SELECT extract(epoch FROM min(x.updated_at) - u.created_at) FROM results x WHERE x.run_id = u.id "
            " AND x.status = 'done' AND NOT x.from_cache) AS first FROM runs u WHERE u.id = ANY(%s::uuid[])",
            (runs,)).fetchall()
        x = conn.execute(
            "SELECT count(*) AS candidates, count(*) FILTER (WHERE status = 'done') AS done, "
            "count(*) FILTER (WHERE status = 'failed') AS failed, count(*) FILTER (WHERE status IN ('queued', "
            "'processing')) AS waiting, count(*) FILTER (WHERE from_cache) AS reused, "
            "count(*) FILTER (WHERE attempts > 1) AS retried, sum(tokens_in + tokens_out) AS tokens "
            "FROM results WHERE run_id = ANY(%s::uuid[])", (runs,)).fetchone()
    return {"searches": len(runs), **{k: int(v or 0) for k, v in x.items()},
            "seconds_to_first_result": summary([float(a["first"]) for a in r if a["first"] is not None]),
            "seconds_to_finish": summary([float(a["total"]) for a in r if a["total"] is not None])}


def bench_burst(orgs):
    big = make_roles(orgs["large"], 30, f"burst{time.time_ns()}")
    small = make_roles(orgs["small"], 5, f"burstS{time.time_ns()}")
    kb, ks = ORGS["large"][1], ORGS["small"][1]
    with Stack():
        t0 = time.time()
        with ThreadPoolExecutor(30) as pool:
            big_runs = list(pool.map(lambda r: start(kb, r), big))
        time.sleep(3)                                    # the small org arrives while the big one is mid-burst
        small_runs = [start(ks, r) for r in small]
        wait([r for r, _ in big_runs + small_runs])
        OUT["burst"] = {"setup": "30 searches (X=20) at once from Bench Large, then 5 from Bench Small 3 s later; "
                                 "API + 1 extra worker process, 8 threads each; stand-in AI 0.8-2.0 s per call, "
                                 "5% 'busy' answers",
                        "wall_seconds": round(time.time() - t0, 1),
                        "start_search_ms": summary([ms for _, ms in big_runs + small_runs]),
                        "large_org": collect([r for r, _ in big_runs]), "small_org": collect([r for r, _ in small_runs])}
        t0 = time.time()
        with ThreadPoolExecutor(30) as pool:
            again = list(pool.map(lambda r: start(kb, r), big))
        wait([r for r, _ in again])
        OUT["warm_rerun"] = {"wall_seconds": round(time.time() - t0, 1), **collect([r for r, _ in again])}


def bench_crash(orgs):
    roles = make_roles(orgs["large"], 10, f"crash{time.time_ns()}")
    with Stack() as stack:
        t0 = time.time()
        runs = [start(ORGS["large"][1], r)[0] for r in roles]
        time.sleep(5)
        with db.connect() as conn:
            before = conn.execute("SELECT count(*) AS n FROM results WHERE run_id = ANY(%s::uuid[]) AND status = 'done'",
                                  (runs,)).fetchone()["n"]
        stack.worker.send_signal(signal.SIGKILL)        # no clean-up, no goodbye
        wait(runs)
        res = collect(runs)
        OUT["crash"] = {"what": "10 searches (200 candidates); after 5 s the extra worker process is killed with "
                                "kill -9; stuck jobs go back to the queue after 15 s (300 s in production)",
                        "finished_before_kill": before, "wall_seconds": round(time.time() - t0, 1), **res,
                        "lost": res["failed"] + res["waiting"]}


if __name__ == "__main__":
    orgs = ensure_db()
    seed(orgs)
    bench_retrieval(orgs)
    print(json.dumps(OUT["retrieval"], indent=1), flush=True)
    os.makedirs("data/bench", exist_ok=True)
    for phase in (bench_burst, bench_crash):
        phase(orgs)
        json.dump(OUT, open("data/bench/simple-results.json", "w"), indent=2)   # saved after each phase
    print(json.dumps(OUT, indent=2))
