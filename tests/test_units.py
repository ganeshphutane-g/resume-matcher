"""Small pure functions: file checks, redaction, years, criteria, scoring."""
import pytest

from backend import criteria as crit
from backend import scoring, validate
from backend.facts import total_years
from backend.redact import redact
from tests.helpers import RECIPE, docx_bytes, pdf_bytes, resume


# ---------- file checks (checks 2 and 3) ----------
def test_accepts_real_pdf_and_docx():
    assert validate.check_file("cv.pdf", pdf_bytes(resume())) is None
    assert validate.check_file("cv.docx", docx_bytes(resume())) is None


@pytest.mark.parametrize("name,data,reason", [
    ("cv.txt", b"hello", "only PDF or DOCX"),
    ("cv.exe", b"MZ\x90\x00", "only PDF or DOCX"),
    ("cv.pdf", b"MZ\x90\x00 renamed program", "not a real PDF"),
    ("cv.docx", b"%PDF-1.4 a pdf renamed", "not a real DOCX"),
    ("cv.pdf", b"", "empty"),
    ("cv.pdf", b"%PDF-" + b"x" * (6 * 1024 * 1024), "larger than 5 MB"),
])
def test_rejects_bad_files(name, data, reason):
    assert reason in validate.check_file(name, data)


# ---------- text and resume check (checks 5 and 6) ----------
def test_extracts_text_from_docx_and_pdf():
    assert "EXPERIENCE" in validate.extract_text("docx", docx_bytes(resume()))
    assert "EXPERIENCE" in validate.extract_text("pdf", pdf_bytes(resume()))


def test_corrupt_pdf_is_a_bad_file():
    with pytest.raises(validate.BadFile):
        validate.extract_text("pdf", b"%PDF-1.4\n%garbage not really a pdf")


def test_resume_check():
    ok, _ = validate.looks_like_resume(resume())
    assert ok
    ok, reason = validate.looks_like_resume(RECIPE)
    assert not ok and "resume" in reason


# ---------- redaction ----------
def test_redaction_removes_personal_details():
    text = resume(name="Priya Sharma", gender="Female")
    clean, contact = redact(text)
    assert contact["name"] == "Priya Sharma"
    assert contact["email"] == "priya.sharma@example.com"
    assert contact["phone"].startswith("+91")
    for gone in ("Priya", "Sharma", "@example.com", "+91", "linkedin.com", "Gender", "Female", "Date of Birth",
                 "Religion", "Marital"):
        assert gone not in clean, gone
    assert "EXPERIENCE" in clean


def test_twins_redact_to_the_same_text():
    a = resume(name="Zoya Kapoor", gender="Female", seed=7)
    b = a.replace("Zoya", "Zubin").replace("zoya", "zubin").replace("Gender: Female", "Gender: Male")
    assert redact(a)[0] == redact(b)[0]


# ---------- years counted in code ----------
def test_total_years_merges_overlapping_roles():
    roles = [{"start": "2018-01", "end": "2020-12"}, {"start": "2020-06", "end": "2022-12"},
             {"start": "2023-01", "end": "2023-12"}]
    assert total_years(roles) == 6.0


def test_total_years_handles_present_and_bad_dates():
    assert total_years([{"start": "2026-06", "end": "present"}]) > 0
    assert total_years([{"start": "someday", "end": "never"}]) == 0


# ---------- criteria ----------
def test_criteria_are_cleaned_and_capped():
    c = crit.clean({"title": "Backend", "must_have": [f"skill {i}" for i in range(12)] + ["Postgres"],
                    "nice_to_have": [f"nice {i}" for i in range(9)], "location": ["Bangalore"],
                    "min_years": "5", "max_years": None, "company_types": ["Product", "aliens"]})
    assert len(c["must_have"]) == 8 and len(c["nice_to_have"]) == 6
    assert c["location"] == ["bengaluru"] and c["min_years"] == 5 and c["company_types"] == ["product"]


@pytest.mark.parametrize("bad", ["Young candidates only", "Preferably male", "Hindu", "Unmarried", "Age below 30"])
def test_unfair_criteria_are_refused(bad):
    with pytest.raises(crit.UnfairCriteria):
        crit.clean({"title": "x", "must_have": [bad], "nice_to_have": []})


def test_criteria_hash_ignores_filters_but_not_requirements():
    a = crit.clean({"title": "x", "must_have": ["Python"], "nice_to_have": ["AWS"], "location": ["pune"]})
    b = dict(a, location=["mumbai"], min_years=3)
    c = dict(a, must_have=["Python", "Kafka"])
    assert crit.criteria_hash(a) == crit.criteria_hash(b) != crit.criteria_hash(c)


def test_changing_the_answer_version_invalidates_saved_answers(monkeypatch):
    a = crit.clean({"title": "x", "must_have": ["Python"], "nice_to_have": []})
    before = crit.criteria_hash(a)
    monkeypatch.setattr(crit, "ANSWER_VERSION", crit.ANSWER_VERSION + 1)
    assert crit.criteria_hash(a) != before


# ---------- scoring ----------
ITEMS = [{"id": "c1", "text": "Python", "must": True}, {"id": "c2", "text": "PostgreSQL", "must": True},
         {"id": "c3", "text": "Kafka", "must": True}, {"id": "c4", "text": "Kubernetes", "must": False},
         {"id": "c5", "text": "AWS", "must": False}]


def ev(scores):
    return [dict(it, score=s, quote="q", reason="r", verified=True) for it, s in zip(ITEMS, scores)]


def test_score_example_from_the_design_doc():
    score, gaps = scoring.total_score(ev([2, 2, 0, 1, 2]))
    assert score == 69 and gaps == ["Kafka"]


def test_override_changes_the_score():
    score, gaps = scoring.total_score(ev([2, 2, 0, 1, 2]), overrides={"Kafka": 2})
    assert score == 94 and gaps == []


def test_quotes_must_really_be_in_the_resume():
    text = "Built Python services.\nRan PostgreSQL in production."
    raw = [{"id": "c1", "score": 2, "quote": "Built  python services", "reason": "ok"},
           {"id": "c2", "score": 2, "quote": "Invented PostgreSQL", "reason": "made up"},
           {"id": "c3", "score": 0, "quote": "", "reason": "none"}]
    out = {e["id"]: e for e in scoring.apply_evidence(ITEMS[:3], raw, text)}
    assert out["c1"]["score"] == 2 and out["c1"]["verified"]
    assert out["c2"]["score"] == 0 and not out["c2"]["verified"] and "not found" in out["c2"]["reason"]
    assert out["c3"]["score"] == 0


# Found with the real model: short skill quotes were wrongly rejected.
@pytest.mark.parametrize("quote,ok", [
    ("python", True),                       # short, but really in the resume
    ("aws", True),
    ("fastapi, django", True),              # two pieces, each in the resume
    ("Built Python services", True),
    ("java", False),                        # not in the resume
    ("py", False),                          # only part of a word
    ("python, golang", False),              # one piece missing
    ("Invented PostgreSQL", False),
])
def test_quote_pieces_must_each_be_in_the_resume(quote, ok):
    text = "SKILLS\nfastapi, docker, python, django, aws\nEXPERIENCE\n- Built Python services on PostgreSQL"
    assert scoring.quote_found(quote, text) is ok
