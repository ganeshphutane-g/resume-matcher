"""Talking to the AI (Gemini). Two models through one API key:
  * Gemini 3.1 Flash-Lite (an LLM): reads text, answers in JSON
  * gemini-embedding-001: turns text into 768 numbers for semantic search
"""
import json
import math
import time

import httpx

from backend import prompts
from backend.config import settings

BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class AIBusy(Exception):
    """Try again later: rate limited, overloaded, or the daily limit is reached."""


class AIFailed(Exception):
    """The AI answered, but not with usable JSON (or the request was rejected)."""


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)          # about 4 characters per token


def normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class GeminiClient:
    def __init__(self):
        s = settings()
        if not s.gemini_api_key:
            raise AIFailed("GEMINI_API_KEY is not set in .env")
        self.s = s
        self.http = httpx.Client(timeout=60, headers={"x-goog-api-key": s.gemini_api_key})

    def _post(self, url: str, body: dict) -> dict:
        try:
            r = self.http.post(url, json=body)
        except httpx.HTTPError as e:
            raise AIBusy(f"AI not reachable ({type(e).__name__})") from e
        if r.status_code in (429, 500, 502, 503, 504):
            raise AIBusy(f"AI busy (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise AIFailed(f"AI rejected the request (HTTP {r.status_code}): {r.text[:200]}")
        return r.json()

    def _json(self, system: str, user: str) -> tuple[dict, int, int]:
        """Ask for JSON. If the answer is not valid JSON, ask once more, then give up."""
        tin = tout = 0
        for attempt in range(2):
            body = {"systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                                         "maxOutputTokens": 2048}}
            data = self._post(f"{BASE}/{self.s.llm_model}:generateContent", body)
            usage = data.get("usageMetadata", {})
            tin += usage.get("promptTokenCount", 0)
            tout += usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)   # thinking is billed too
            try:
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text), tin, tout
            except (KeyError, IndexError, json.JSONDecodeError):
                user += "\n\nYour last answer was not valid JSON. Return ONLY the JSON object."
        raise AIFailed("the AI did not return valid JSON")

    def profile(self, resume_text: str):
        return self._json(prompts.PROFILE, "RESUME:\n<<<\n" + resume_text[:12000] + "\n>>>")

    def criteria(self, jd: str):
        return self._json(prompts.CRITERIA, jd[:12000])

    def judge(self, items: list[dict], resume_text: str):
        return self._json(prompts.JUDGE, prompts.judge_input(items, resume_text))

    def embed(self, texts: list[str], kind: str) -> tuple[list[list[float]], int]:
        """kind: 'document' for resumes, 'query' for a search."""
        task = "RETRIEVAL_DOCUMENT" if kind == "document" else "RETRIEVAL_QUERY"
        vectors = []
        for t in texts:
            body = {"content": {"parts": [{"text": t[:8000]}]}, "taskType": task,
                    "outputDimensionality": self.s.embed_dims}
            data = self._post(f"{BASE}/{self.s.embed_model}:embedContent", body)
            vectors.append(normalise(data["embedding"]["values"]))   # smaller vectors must be normalised
        return vectors, sum(_estimate_tokens(t) for t in texts)


_client = None


def client():
    global _client
    if _client is None:
        if settings().ai_provider == "fake":
            from backend.fake_ai import FakeAI
            _client = FakeAI()
        else:
            _client = GeminiClient()
    return _client


def set_client(c) -> None:
    global _client
    _client = c


def with_retry(fn, *args, tries: int = 3):
    """Short waits for a busy AI inside one job (2 s, 5 s). After that the job goes back to the queue."""
    w = settings().ai_retry_wait_s
    for i, wait in enumerate([w, w * 2.5, None][:tries]):
        try:
            return fn(*args)
        except AIBusy:
            if wait is None or i == tries - 1:
                raise
            time.sleep(wait)


# ---------------------------------------------------------------- usage and the daily limit
def record_usage(conn, org_id, calls: int, tokens_in: int, tokens_out: int) -> None:
    conn.execute("INSERT INTO usage (org_id, day, calls, tokens_in, tokens_out) VALUES (%s, current_date, %s, %s, %s) "
                 "ON CONFLICT (org_id, day) DO UPDATE SET calls = usage.calls + EXCLUDED.calls, "
                 "tokens_in = usage.tokens_in + EXCLUDED.tokens_in, tokens_out = usage.tokens_out + EXCLUDED.tokens_out",
                 (org_id, calls, tokens_in, tokens_out))


def limit_reached(conn, org_id) -> bool:
    row = conn.execute("SELECT calls FROM usage WHERE org_id = %s AND day = current_date", (org_id,)).fetchone()
    return bool(row) and row["calls"] >= settings().daily_ai_calls


def cost_usd(tokens_in: int, tokens_out: int, embed_tokens: int = 0) -> float:
    s = settings()
    return round((tokens_in * s.price_in + tokens_out * s.price_out + embed_tokens * s.price_embed) / 1_000_000, 6)
