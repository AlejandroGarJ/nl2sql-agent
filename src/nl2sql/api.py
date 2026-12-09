"""HTTP API used by the web interface.

uvicorn nl2sql.api:app --reload
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .agent import SQLAgent
from .config import get_settings
from .db import Database
from .guard import DEFAULT_ALLOWED_TABLES

app = FastAPI(title="NL-to-SQL agent", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],  # Angular dev server
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@lru_cache
def get_agent() -> SQLAgent:
    from .factory import build_agent

    return build_agent()


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class AttemptOut(BaseModel):
    sql: str
    status: str
    error: str | None = None


class AskResponse(BaseModel):
    question: str
    status: str
    answer: str
    sql: str | None
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    attempts: list[AttemptOut]
    model: str
    latency_s: float


@app.get("/api/health")
def health() -> dict[str, str]:
    s = get_settings()
    try:
        Database(s.database_url).fetch("SELECT 1")
    except Exception as e:
        raise HTTPException(503, f"database unavailable: {type(e).__name__}") from e
    return {"status": "ok", "model": s.llm_model}


@lru_cache
def _schema() -> list[dict[str, Any]]:
    from .schema import load_schema

    db = Database(get_settings().database_url)
    return [asdict(t) for t in load_schema(db, DEFAULT_ALLOWED_TABLES)]


@app.get("/api/schema")
def schema() -> list[dict[str, Any]]:
    """Tables the agent can query, with descriptions, columns and relationships."""
    return _schema()


class RateLimiter:
    """In-memory sliding window per client IP. Protects a public demo's free LLM quota."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: float = 3600) -> float | None:
        """Record a hit; return seconds to wait if the limit is exceeded, else None."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window_s:
                hits.popleft()
            if len(hits) >= limit:
                return window_s - (now - hits[0])
            hits.append(now)
            return None


rate_limiter = RateLimiter()


def _client_ip(request: Request) -> str:
    # Behind Render's proxy the real client is the first X-Forwarded-For entry.
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.post("/api/ask", response_model=AskResponse)
def ask(body: AskRequest, request: Request) -> AskResponse:
    limit = get_settings().rate_limit_per_hour
    if limit > 0:
        wait = rate_limiter.check(_client_ip(request), limit)
        if wait is not None:
            minutes = max(1, round(wait / 60))
            raise HTTPException(
                429, f"This demo allows {limit} questions per hour. Try again in about {minutes} min."
            )
    result = get_agent().ask(body.question)
    return AskResponse(
        question=result.question,
        status=result.status,
        answer=result.answer,
        sql=result.sql,
        columns=result.result.columns if result.result else [],
        rows=result.result.rows if result.result else [],
        row_count=result.result.row_count if result.result else 0,
        attempts=[AttemptOut(sql=a.sql, status=a.status, error=a.error) for a in result.attempts],
        model=result.model,
        latency_s=result.latency_s,
    )


# In the Docker image the Angular build is copied to ./static and served from
# the same origin as the API. Mounted last so /api routes take precedence.
_static = Path(os.environ.get("STATIC_DIR", "static"))
if _static.is_dir():
    app.mount("/", StaticFiles(directory=_static, html=True), name="web")
