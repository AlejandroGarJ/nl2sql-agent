"""HTTP API used by the web interface.

uvicorn nl2sql.api:app --reload
"""

from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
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


@app.post("/api/ask", response_model=AskResponse)
def ask(body: AskRequest) -> AskResponse:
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
