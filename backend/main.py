"""The backend: the API for the React app, plus the background worker started alongside it.

    uv run uvicorn backend.main:app --port 8000
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import db, worker
from backend.auth import Caller, caller
from backend.config import settings
from backend.routes import library, roles, share

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
FRONTEND = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.pool()
    stop = worker.start() if settings().run_worker else None
    yield
    if stop:
        stop.set()


app = FastAPI(title="Resume Matcher", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])
for r in (library.router, roles.router, share.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"ok": True, "ai": settings().ai_provider}


@app.get("/api/me")
def me(c: Caller = Depends(caller)):
    return {"org_id": c.org_id, "org_name": c.org_name, "ai": settings().ai_provider, "model": settings().llm_model}


if FRONTEND.exists():   # serve the built React app, so one command runs everything
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        return FileResponse(FRONTEND / "index.html")
