"""Wires settings, database, schema and LLM into a ready-to-use agent."""

from __future__ import annotations

from .agent import SQLAgent
from .config import Settings, get_settings
from .db import Database
from .guard import DEFAULT_ALLOWED_TABLES
from .llm import AnthropicClient, LLMClient
from .schema import describe_schema


def build_agent(
    settings: Settings | None = None,
    *,
    llm: LLMClient | None = None,
    model: str | None = None,
) -> SQLAgent:
    settings = settings or get_settings()
    db = Database(settings.database_url, statement_timeout_ms=settings.statement_timeout_ms)
    llm = llm or AnthropicClient(model=model or settings.anthropic_model, effort=settings.anthropic_effort)
    return SQLAgent(
        llm,
        db,
        schema=describe_schema(db, DEFAULT_ALLOWED_TABLES),
        allowed_tables=DEFAULT_ALLOWED_TABLES,
        max_steps=settings.max_agent_steps,
        max_rows=settings.max_result_rows,
        rows_shown_to_model=settings.rows_shown_to_model,
    )
