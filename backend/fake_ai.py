"""A stand-in for Gemini, used by the tests and for running the app without an API key (AI_PROVIDER=fake).
It reads the text with simple rules, so it is predictable. It is not a real AI: never use it for real ranking."""
import hashlib
import os
import random
import re
import time

from backend import facts
from backend.ai import AIBusy, AIFailed, normalise
from backend.config import settings
from backend.make_samples import ARCHETYPES, CITIES, PRODUCT, SERVICES

KNOWN_SKILLS = sorted({s for a in ARCHETYPES.values() for s in a["skills"]}, key=len, reverse=True)
STOP = {"and", "the", "with", "for", "in", "of", "a", "an", "to", "or", "experience", "years", "strong", "skills",
        "knowledge", "good", "using", "hands", "on", "must", "have", "nice"}


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


class FakeAI:
    def __init__(self):
        self.calls = {"profile": 0, "criteria": 0, "judge": 0, "embed": 0}
        self.busy = False
        self.broken = False
        # For load tests: behave like a real provider, slow and sometimes busy.
        lat = os.environ.get("FAKE_AI_LATENCY", "")
        self.latency = tuple(float(x) for x in lat.split(",")) if lat else None
        self.busy_rate = float(os.environ.get("FAKE_AI_BUSY_RATE", "0"))

    def _check(self, kind):
        if self.latency and kind != "embed":
            time.sleep(random.uniform(*self.latency))
        if self.busy or (self.busy_rate and kind != "embed" and random.random() < self.busy_rate):
            raise AIBusy("AI busy (fake)")
        if self.broken:
            raise AIFailed("the AI did not return valid JSON (fake)")
        self.calls[kind] += 1

    def profile(self, text: str):
        self._check("profile")
        lines = [l.strip() for l in text.splitlines()]
        skills, roles, location, education, headline = [], [], None, [], ""
        for i, line in enumerate(lines):
            if " | " in line and not headline:
                headline = line.split(" | ")[0].strip()
            if line.upper() == "SKILLS" and i + 1 < len(lines):
                skills = [s.strip().lower() for s in lines[i + 1].split(",") if s.strip()]
            if line.upper() == "EDUCATION" and i + 1 < len(lines):
                education = [lines[i + 1]]
            if line.lower().startswith("location:"):
                location = line.split(":", 1)[1].strip()
            m = re.match(r"^(.+?) at (.+?) \((\w{3} \d{4}) - (Present|\w{3} \d{4})\)$", line)
            if m:
                roles.append({"title": m.group(1), "employer": m.group(2), "start": m.group(3), "end": m.group(4)})
        types = set()
        for r in roles:
            e = r["employer"]
            types.add("product" if e in PRODUCT else "it services" if e in SERVICES else "startup" if "startup" in e else "")
        out = {"headline": headline or (roles[0]["title"] if roles else ""), "skills": skills, "roles": roles,
               "location": location, "company_types": sorted(t for t in types if t), "education": education}
        return out, _tokens(text) + 300, 250

    def criteria(self, jd: str):
        self._check("criteria")
        low = jd.lower()

        def skills_in(s):
            found = []
            for k in KNOWN_SKILLS:
                if re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", s) and not any(k in f for f in found):
                    found.append(k)
            return found
        must_part = low.split("must have:")[1].split("nice to have")[0] if "must have:" in low else low
        nice_part = low.split("nice to have:")[1] if "nice to have:" in low else ""
        must = [m.title() if len(m) > 4 else m.upper() if len(m) <= 3 else m.title() for m in skills_in(must_part)]
        nice = [n.title() for n in skills_in(nice_part) if n not in [m.lower() for m in must]]
        years = re.search(r"(\d+)\+?\s*years", low)
        cities = [c for c in dict.fromkeys(x.lower() for x in CITIES) if c in low]
        title = jd.strip().splitlines()[0].split(",")[0].strip()
        out = {"title": title, "must_have": must, "nice_to_have": nice, "location": cities,
               "min_years": int(years.group(1)) if years else None, "max_years": None, "company_types": []}
        return out, _tokens(jd) + 300, 120

    def judge(self, items: list[dict], text: str):
        self._check("judge")
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        scores = []
        for it in items:
            words = [w for w in re.findall(r"[a-z][a-z+#.]*", facts.skill(it["text"])) if w not in STOP]
            hits = [l for l in lines if words and all(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", l.lower())
                                                      for w in words)]
            work = [l for l in hits if l.startswith("- ")]
            if work:
                scores.append({"id": it["id"], "score": 2, "quote": work[0][2:].strip()[:150],
                               "reason": "Mentioned in a job bullet."})
            elif hits:
                scores.append({"id": it["id"], "score": 1, "quote": hits[0][:150], "reason": "Listed, not shown in work."})
            else:
                scores.append({"id": it["id"], "score": 0, "quote": "", "reason": "Not mentioned."})
        return {"scores": scores}, _tokens(text) + 400, 40 * len(items)

    def embed(self, texts: list[str], kind: str):
        self._check("embed")
        dims = settings().embed_dims
        out = []
        for t in texts:
            v = [0.0] * dims
            for w in re.findall(r"[a-z][a-z+#.]+", t.lower()):
                if w in STOP:
                    continue
                w = facts.skill(w)
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % dims] += 1.0
            out.append(normalise(v) if any(v) else [1.0 / dims ** 0.5] * dims)
        return out, sum(_tokens(t) for t in texts)
