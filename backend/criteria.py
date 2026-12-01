"""Job criteria: tidy what the AI drafted, refuse unfair criteria, and fingerprint the requirements."""
import json
import re

from backend.facts import COMPANY_TYPES, city, skill
from backend.security import sha256

MAX_MUST, MAX_NICE = 8, 6
# Bump when the judge prompt or the scoring rules change, so saved answers are not reused after the change.
ANSWER_VERSION = 2
UNFAIR = re.compile(
    r"\b(male|female|man|woman|men|women|gender|boys?|girls?|young|younger|old|older|age|aged|years old|"
    r"religion|religious|hindu|muslim|christian|sikh|jain|caste|married|unmarried|marital|pregnan\w*|"
    r"nationality|ethnic\w*|disabilit\w*|below \d+|under \d+ years)\b", re.I)


class UnfairCriteria(ValueError):
    pass


def _texts(values, limit) -> list[str]:
    out = []
    for v in values or []:
        t = re.sub(r"\s+", " ", str(v)).strip()
        if t and t.lower() not in [o.lower() for o in out]:
            out.append(t[:80])
    return out[:limit]


def _number(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def clean(raw: dict) -> dict:
    c = {
        "title": str(raw.get("title") or "").strip()[:120],
        "must_have": _texts(raw.get("must_have"), MAX_MUST),
        "nice_to_have": _texts(raw.get("nice_to_have"), MAX_NICE),
        "location": [x for x in (city(v) for v in raw.get("location") or []) if x][:5],
        "min_years": _number(raw.get("min_years")),
        "max_years": _number(raw.get("max_years")),
        "company_types": [t for t in (str(x).strip().lower() for x in raw.get("company_types") or [])
                          if t in COMPANY_TYPES],
    }
    for k in ("min_years", "max_years"):
        if c[k] is not None and c[k] == int(c[k]):
            c[k] = int(c[k])
    bad = [t for t in [c["title"], *c["must_have"], *c["nice_to_have"]] if UNFAIR.search(t)]
    if bad:
        raise UnfairCriteria("These criteria refer to protected attributes (gender, age, religion, marital status, "
                             "nationality...) and cannot be used: " + "; ".join(bad))
    return c


def items(c: dict) -> list[dict]:
    """The list the AI scores: must-haves first, then nice-to-haves, with short ids c1, c2..."""
    out = [{"text": t, "must": True} for t in c["must_have"]] + [{"text": t, "must": False} for t in c["nice_to_have"]]
    return [dict(it, id=f"c{i + 1}") for i, it in enumerate(out)]


def criteria_hash(c: dict) -> str:
    """Fingerprint of what the AI is asked. Filters are not part of it: they change who is searched, not the answer."""
    return sha256(json.dumps({"v": ANSWER_VERSION, "must": [skill(t) for t in c["must_have"]],
                              "nice": [skill(t) for t in c["nice_to_have"]]}, sort_keys=True))


def query_text(c: dict) -> str:
    """The text turned into a vector for semantic search."""
    parts = [c["title"], "Must have: " + ", ".join(c["must_have"])]
    if c["nice_to_have"]:
        parts.append("Nice to have: " + ", ".join(c["nice_to_have"]))
    return ". ".join(p for p in parts if p)
