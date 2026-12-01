"""The whole product through the API, with the fake AI: library, criteria, search, explain, act, re-run, delete."""
import os

import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.main import app
from tests.conftest import drain, new_org
from tests.helpers import JD, RECIPE, docx_bytes, pdf_bytes, resume


@pytest.fixture(autouse=True)
def empty_queue(fake_ai):
    drain()


def up(client, *files):
    return client.post("/api/resumes/upload", files=[("files", (n, d, "application/octet-stream")) for n, d in files]).json()


def library(client):
    return {r["file_name"]: r for r in client.get("/api/resumes").json()}


def make_role(client):
    return client.post("/api/roles", json={"title": "Senior Backend Engineer", "jd_text": JD}).json()


def run_search(client, role_id, **kw):
    r = client.post(f"/api/roles/{role_id}/runs", json={"top_x": 10, "top_y": 3, **kw})
    assert r.status_code == 200, r.text
    drain()
    return client.get(f"/api/runs/{r.json()['run_id']}").json()


# ---------------------------------------------------------------- library
def test_needs_an_org_key():
    assert TestClient(app).get("/api/resumes").status_code == 401
    assert TestClient(app).get("/api/resumes", headers={"X-Org-Key": "wrong"}).status_code == 401


def test_upload_checks_and_background_processing(client):
    cv = resume(name="Arjun Mehta", seed=1)
    pdf = pdf_bytes(cv)
    res = up(client, ("arjun.pdf", pdf), ("arjun_copy.pdf", pdf), ("arjun.docx", docx_bytes(cv)),
             ("cake.pdf", pdf_bytes(RECIPE)), ("virus.pdf", b"MZ not a pdf"), ("notes.txt", b"hello"))
    by = {r["file_name"]: r for r in res["files"]}
    assert by["arjun.pdf"]["status"] == "queued"
    assert by["arjun_copy.pdf"]["status"] == "duplicate"          # same bytes
    assert by["virus.pdf"]["status"] == "rejected" and "not a real PDF" in by["virus.pdf"]["error"]
    assert by["notes.txt"]["status"] == "rejected"
    drain()
    lib = library(client)
    assert lib["arjun.pdf"]["status"] == "ready"
    assert lib["arjun.pdf"]["total_years"] == pytest.approx(6.0, abs=0.35)
    assert "python" in lib["arjun.pdf"]["skills"] or lib["arjun.pdf"]["skills"]
    assert lib["arjun.docx"]["status"] == "duplicate"             # same text, other format
    assert lib["cake.pdf"]["status"] == "not_resume"
    summary = client.get("/api/resumes/summary").json()
    assert summary["ready"] == 1 and summary["duplicate"] == 2 and summary["not_resume"] == 1


def test_files_and_contact_details_are_encrypted(client, org):
    up(client, ("priya.docx", docx_bytes(resume(name="Priya Sharma", gender="Female", seed=3))))
    drain()
    with db.connect() as conn:
        r = db.q(conn, org["id"], "SELECT * FROM resumes WHERE org_id = %(org)s").fetchone()
    assert b"Priya" not in bytes(r["contact_encrypted"]) and b"priya" not in bytes(r["name_encrypted"])
    assert "Priya" not in r["text_redacted"] and "@example.com" not in r["text_redacted"]
    stored = open(os.path.join(os.environ["UPLOAD_DIR"], str(org["id"]), str(r["id"])), "rb").read()
    assert b"EXPERIENCE" not in stored and b"word/document.xml" not in stored
    detail = client.get(f"/api/resumes/{r['id']}").json()
    assert detail["contact"]["name"] == "Priya Sharma" and detail["file_name"] == "priya.docx"


def test_folder_import(client, tmp_path, monkeypatch):
    folder = os.path.join("data", "test-folder-import")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "a.docx"), "wb").write(docx_bytes(resume(name="Folder Person", seed=11)))
    r = client.post("/api/resumes/import-folder", json={"path": folder}).json()
    assert r["files"][0]["status"] == "queued" and r["batch"] == "test-folder-import"
    assert client.post("/api/resumes/import-folder", json={"path": "/etc"}).status_code == 400


# ---------------------------------------------------------------- criteria
def test_jd_becomes_editable_criteria(client):
    role = make_role(client)
    c = role["criteria"]
    assert {"python", "postgresql", "kafka"} <= {x.lower() for x in c["must_have"]}
    assert c["min_years"] == 5 and c["location"] == ["bengaluru"]
    c["nice_to_have"] = ["Docker"]
    r = client.put(f"/api/roles/{role['id']}/criteria", json=c)
    assert r.status_code == 200 and r.json()["criteria_version"] == 2
    bad = dict(c, must_have=["Preferably male"])
    r = client.put(f"/api/roles/{role['id']}/criteria", json=bad)
    assert r.status_code == 422 and "male" in r.text


def test_scope_counts_resumes_before_any_ai(client, fake_ai):
    up(client, ("a.docx", docx_bytes(resume(name="Aaa Bbb", years=8, city="Bengaluru", seed=21))),
       ("b.docx", docx_bytes(resume(name="Ccc Ddd", years=2, city="Pune", seed=22))))
    drain()
    role = make_role(client)
    calls = fake_ai.calls["judge"]
    n = client.post(f"/api/roles/{role['id']}/scope", json=role["criteria"]).json()["in_scope"]
    assert n == 1 and fake_ai.calls["judge"] == calls


# ---------------------------------------------------------------- search, explain, re-run
def test_search_explains_every_score_and_reruns_for_free(client, fake_ai):
    for i, arche in enumerate(["backend_python", "backend_python", "frontend"]):
        up(client, (f"p{i}.docx", docx_bytes(resume(name=f"Person Name{i}", arche=arche, years=7, seed=30 + i))))
    drain()
    role = make_role(client)
    role["criteria"]["min_years"] = None
    role["criteria"]["location"] = []
    client.put(f"/api/roles/{role['id']}/criteria", json=role["criteria"])

    view = run_search(client, role["id"])
    assert view["run"]["status"] == "done"
    cands = view["candidates"]
    assert len(cands) == 3 and [c["rank"] for c in cands] == [1, 2, 3]
    assert cands[0]["score"] >= cands[1]["score"] >= cands[2]["score"]
    assert sum(c["highlighted"] for c in cands) == 3
    top = cands[0]
    assert top["evidence"] and all({"text", "must", "score", "quote", "reason"} <= set(e) for e in top["evidence"])
    assert any(e["score"] > 0 and e["quote"] for e in top["evidence"])
    assert isinstance(top["gaps"], list)
    assert view["stats"]["ai_calls"] == 3

    judged = fake_ai.calls["judge"]
    again = run_search(client, role["id"])
    assert fake_ai.calls["judge"] == judged                       # unchanged re-run: no AI calls
    assert again["stats"]["ai_calls"] == 0 and again["stats"]["reused"] == 3
    assert [c["score"] for c in again["candidates"]] == [c["score"] for c in cands]

    up(client, ("new.docx", docx_bytes(resume(name="Newbie Person", years=7, seed=99))))
    drain()
    third = run_search(client, role["id"])
    assert fake_ai.calls["judge"] == judged + 1                   # only the new resume
    new = [c for c in third["candidates"] if c["is_new"]]
    assert len(new) == 1 and new[0]["file_name"] == "new.docx"


def test_override_changes_rank_and_survives_reruns(client):
    for i in range(2):
        up(client, (f"o{i}.docx", docx_bytes(resume(name=f"Over Ride{i}", years=7, seed=50 + i))))
    drain()
    role = make_role(client)
    view = run_search(client, role["id"])
    last = view["candidates"][-1]
    for e in last["evidence"]:
        r = client.put(f"/api/runs/{view['run']['id']}/candidates/{last['resume_id']}/override",
                       json={"criterion": e["text"], "score": 2, "note": "I checked: they have it"})
        assert r.status_code == 200
    view = client.get(f"/api/runs/{view['run']['id']}").json()
    assert view["candidates"][0]["resume_id"] == last["resume_id"] and view["candidates"][0]["score"] == 100
    again = run_search(client, role["id"])
    assert again["candidates"][0]["resume_id"] == last["resume_id"]


def test_fairness_twins_get_the_same_score(client):
    twin = resume(name="Zoya Kapoor", gender="Female", seed=7)
    up(client, ("zoya.pdf", pdf_bytes(twin)),
       ("zubin.pdf", pdf_bytes(twin.replace("Zoya", "Zubin").replace("zoya", "zubin")
                                .replace("Gender: Female", "Gender: Male"))))
    drain()
    role = make_role(client)
    scores = {c["file_name"]: c["score"] for c in run_search(client, role["id"])["candidates"]}
    assert scores["zoya.pdf"] == scores["zubin.pdf"]


# ---------------------------------------------------------------- act
def test_shortlist_and_share_without_contact_details(client):
    up(client, ("s.docx", docx_bytes(resume(name="Share Person", seed=60))))
    drain()
    role = make_role(client)
    view = run_search(client, role["id"])
    rid = view["candidates"][0]["resume_id"]
    assert client.post(f"/api/roles/{role['id']}/shortlist/{rid}").status_code == 200
    link = client.post(f"/api/runs/{view['run']['id']}/share", json={"days": 7}).json()
    shared = TestClient(app).get(f"/api/shared/{link['token']}")
    assert shared.status_code == 200
    body = shared.text
    assert "Share Person" in body and "@example.com" not in body and "+91" not in body
    assert len(shared.json()["candidates"]) == 1
    assert TestClient(app).get("/api/shared/not-a-real-token").status_code == 404
    client.delete(f"/api/share/{link['id']}")
    assert TestClient(app).get(f"/api/shared/{link['token']}").status_code == 404


# ---------------------------------------------------------------- delete
def test_delete_removes_everything_and_blocks_reimport(client, org):
    data = docx_bytes(resume(name="Gone Person", seed=70))
    up(client, ("gone.docx", data))
    drain()
    rid = library(client)["gone.docx"]["id"]
    role = make_role(client)
    run_search(client, role["id"])
    r = client.post("/api/privacy/erase", json={"email": "gone.person@example.com"})
    assert r.json()["deleted"] == 1
    assert "gone.docx" not in library(client)
    assert not os.path.exists(os.path.join(os.environ["UPLOAD_DIR"], str(org["id"]), rid))
    with db.connect() as conn:
        assert db.q(conn, org["id"], "SELECT count(*) AS n FROM results WHERE org_id = %(org)s "
                                     "AND resume_id = %(r)s", {"r": rid}).fetchone()["n"] == 0
    up(client, ("gone_again.docx", data + b""))          # same person comes back in a new import
    drain()
    assert library(client)["gone_again.docx"]["status"] == "blocked"
    actions = [a["action"] for a in client.get("/api/audit").json()]
    assert "resume.erased" in actions and "run.started" in actions


# ---------------------------------------------------------------- isolation
def test_one_org_never_sees_another(client):
    up(client, ("mine.docx", docx_bytes(resume(name="Private Person", seed=80))))
    drain()
    rid = library(client)["mine.docx"]["id"]
    role = make_role(client)
    run = run_search(client, role["id"])
    other = new_org("Globex")
    b = TestClient(app)
    b.headers.update({"X-Org-Key": other["key"]})
    assert b.get("/api/resumes").json() == []
    assert b.get(f"/api/resumes/{rid}").status_code == 404
    assert b.get(f"/api/roles/{role['id']}").status_code == 404
    assert b.get(f"/api/runs/{run['run']['id']}").status_code == 404
    assert b.post(f"/api/roles/{role['id']}/runs", json={}).status_code == 404
    assert b.delete(f"/api/resumes/{rid}").status_code == 404
    assert b.get("/api/roles").json() == [] and b.get("/api/audit").json() == []


def test_query_helper_refuses_sql_without_org_id(org):
    with db.connect() as conn, pytest.raises(ValueError):
        db.q(conn, org["id"], "SELECT * FROM resumes")


# ---------------------------------------------------------------- gaps found in the requirements check
def test_search_only_the_chosen_scope(client):
    """Functional requirement 3: 'retrieve the best X candidates from the chosen scope'."""
    a = client.post("/api/resumes/upload", data={"batch": "Campus drive"},
                    files=[("files", ("c1.docx", docx_bytes(resume(name="Campus One", seed=201)), "x"))]).json()
    b = client.post("/api/resumes/upload", data={"batch": "Referrals"},
                    files=[("files", ("r1.docx", docx_bytes(resume(name="Referral One", seed=202)), "x")),
                           ("files", ("r2.docx", docx_bytes(resume(name="Referral Two", seed=203)), "x"))]).json()
    assert a["batch"] == "Campus drive" and b["batch"] == "Referrals"
    drain()
    batches = {x["batch"]: x["resumes"] for x in client.get("/api/batches").json()}
    assert batches["Campus drive"] == 1 and batches["Referrals"] == 2
    role = make_role(client)
    role["criteria"].update(min_years=None, location=[])
    client.put(f"/api/roles/{role['id']}/criteria", json=role["criteria"])
    view = run_search(client, role["id"], batch="Referrals")
    assert {c["file_name"] for c in view["candidates"]} == {"r1.docx", "r2.docx"}
    assert view["run"]["batch"] == "Referrals"
    n = client.post(f"/api/roles/{role['id']}/scope", json={**role["criteria"], "batch": "Campus drive"}).json()
    assert n["in_scope"] == 1


def test_editing_criteria_judges_again(client, fake_ai):
    """Functional requirement 6: tweak criteria. A changed question needs a new answer; an unchanged one doesn't."""
    up(client, ("e1.docx", docx_bytes(resume(name="Edit Person", years=7, seed=210))))
    drain()
    role = make_role(client)
    role["criteria"].update(min_years=None, location=[])
    client.put(f"/api/roles/{role['id']}/criteria", json=role["criteria"])
    run_search(client, role["id"])
    before = fake_ai.calls["judge"]
    role["criteria"]["nice_to_have"] = role["criteria"]["nice_to_have"] + ["Docker"]
    client.put(f"/api/roles/{role['id']}/criteria", json=role["criteria"])
    view = run_search(client, role["id"])
    assert fake_ai.calls["judge"] == before + 1 and view["stats"]["reused"] == 0
    assert any(e["text"] == "Docker" for e in view["candidates"][0]["evidence"])
    role["criteria"]["location"] = ["pune", "bengaluru"]        # a filter change does not change the question
    client.put(f"/api/roles/{role['id']}/criteria", json=role["criteria"])
    run_search(client, role["id"])
    assert fake_ai.calls["judge"] == before + 1


def test_rank_changes_show_since_the_last_run(client):
    """Functional requirement 6: 'see what is new since the last run'."""
    for i in range(3):
        up(client, (f"k{i}.docx", docx_bytes(resume(name=f"Rank Person{i}", years=7, seed=220 + i))))
    drain()
    role = make_role(client)
    role["criteria"].update(min_years=None, location=[])
    client.put(f"/api/roles/{role['id']}/criteria", json=role["criteria"])
    first = run_search(client, role["id"])
    assert all(c["prev_rank"] is None and not c["is_new"] for c in first["candidates"])
    last = first["candidates"][-1]
    for e in last["evidence"]:
        client.put(f"/api/runs/{first['run']['id']}/candidates/{last['resume_id']}/override",
                   json={"criterion": e["text"], "score": 2, "note": "seen in interview"})
    second = run_search(client, role["id"])
    moved = next(c for c in second["candidates"] if c["resume_id"] == last["resume_id"])
    assert moved["rank"] == 1 and moved["prev_rank"] == 1          # overrides apply to the old run's view too
    up(client, ("late.docx", docx_bytes(resume(name="Late Arrival", years=7, seed=230))))
    drain()
    third = run_search(client, role["id"])
    new = [c for c in third["candidates"] if c["is_new"]]
    assert [c["file_name"] for c in new] == ["late.docx"]
    assert all(c["prev_rank"] is not None for c in third["candidates"] if not c["is_new"])
