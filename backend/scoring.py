"""Turn the AI's 0/1/2 judgements into a checked, explainable score out of 100."""
import re

POINTS_MAX = 2


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).lower()).strip()


def quote_found(quote: str, text: str) -> bool:
    """Every piece of the quote (split on commas or '...') must appear in the resume as whole words."""
    body = _norm(text)
    pieces = [p.strip(" .\"'-:;") for p in re.split(r"\.\.\.|…|,", _norm(quote))]
    pieces = [p for p in pieces if p]
    return bool(pieces) and all(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", body) for p in pieces)


def apply_evidence(items: list[dict], raw: list[dict], text: str) -> list[dict]:
    """Join the AI's answers to the criteria and check every quote. No proof in the resume means no points."""
    by_id = {str(r.get("id")): r for r in raw or [] if isinstance(r, dict)}
    out = []
    for it in items:
        r = by_id.get(it["id"], {})
        try:
            score = max(0, min(POINTS_MAX, int(r.get("score", 0))))
        except (TypeError, ValueError):
            score = 0
        quote = str(r.get("quote") or "").strip()
        reason = str(r.get("reason") or "").strip()[:300]
        verified = bool(quote) and quote_found(quote, text)
        if score > 0 and not verified:
            score, reason = 0, "Evidence not found in the resume (the AI's quote could not be matched)."
        out.append({"id": it["id"], "text": it["text"], "must": it["must"], "score": score,
                    "quote": quote if verified else "", "reason": reason or "No evidence found.", "verified": verified})
    return out


def total_score(evidence: list[dict], overrides: dict | None = None) -> tuple[int, list[str]]:
    """Must-haves count double. Score = points earned / points possible x 100. Gaps = must-haves scoring 0."""
    overrides = overrides or {}
    got = possible = 0
    gaps = []
    for e in evidence:
        s = overrides.get(e["text"], e["score"])
        w = 2 if e["must"] else 1
        got += s * w
        possible += POINTS_MAX * w
        if e["must"] and s == 0:
            gaps.append(e["text"])
    return (round(got / possible * 100) if possible else 0), gaps
