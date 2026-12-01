"""Facts that code works out better than an AI: years of experience, standard skill and city names."""
import re
from datetime import date

ALIASES = {"postgres": "postgresql", "postgres db": "postgresql", "psql": "postgresql", "k8s": "kubernetes",
           "js": "javascript", "ts": "typescript", "reactjs": "react", "react.js": "react", "node": "node.js",
           "nodejs": "node.js", "golang": "go", "amazon web services": "aws", "google cloud": "gcp",
           "rest": "rest api", "rest apis": "rest api", "restful": "rest api", "ml": "machine learning",
           "sklearn": "scikit-learn", "py": "python", "springboot": "spring boot"}
CITIES = {"bangalore": "bengaluru", "bengaluru": "bengaluru", "bombay": "mumbai", "gurgaon": "gurugram",
          "madras": "chennai", "new delhi": "delhi", "trivandrum": "thiruvananthapuram"}
COMPANY_TYPES = ["product", "it services", "startup", "fintech", "consulting", "enterprise", "public sector"]
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"], 1)}


def skill(name: str) -> str:
    s = re.sub(r"\s+", " ", str(name).strip().lower())
    return ALIASES.get(s, s)


def city(name) -> str | None:
    if not name:
        return None
    s = str(name).split(",")[0].strip().lower()
    return CITIES.get(s, s) or None


def _month(value) -> int | None:
    """'2021-03', '2021', 'Mar 2021', 'present' -> months since year 0."""
    s = str(value or "").strip().lower()
    if s in ("present", "current", "now", "till date", "ongoing"):
        t = date.today()
        return t.year * 12 + t.month - 1
    if m := re.fullmatch(r"((?:19|20)\d\d)[-/.](\d{1,2})", s):
        return int(m.group(1)) * 12 + int(m.group(2)) - 1
    if m := re.fullmatch(r"([a-z]{3})[a-z]*\.? ((?:19|20)\d\d)", s):
        return int(m.group(2)) * 12 + MONTHS.get(m.group(1), 1) - 1 if m.group(1) in MONTHS else None
    if m := re.fullmatch(r"((?:19|20)\d\d)", s):
        return int(m.group(1)) * 12
    return None


def total_years(roles: list[dict]) -> float:
    """Add up the role dates, counting overlapping months once."""
    spans = []
    for r in roles or []:
        a, b = _month(r.get("start")), _month(r.get("end"))
        if a is not None and b is not None and b >= a:
            spans.append((a, b + 1))
    spans.sort()
    months, cur = 0, None
    for a, b in spans:
        if cur and a <= cur[1]:
            cur = (cur[0], max(cur[1], b))
        else:
            if cur:
                months += cur[1] - cur[0]
            cur = (a, b)
    if cur:
        months += cur[1] - cur[0]
    return round(months / 12, 1)
