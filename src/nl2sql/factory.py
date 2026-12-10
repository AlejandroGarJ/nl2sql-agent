"""Wires settings, database, schema and LLM into a ready-to-use agent."""

from __future__ import annotations

from .agent import SQLAgent
from .config import Settings, get_settings
from .db import Database
from .guard import DEFAULT_ALLOWED_TABLES
from .llm import AnthropicClient, LLMClient, OllamaClient, OpenAICompatibleClient
from .schema import describe_schema


def make_llm(settings: Settings, model: str | None = None) -> LLMClient:
    """Pick the LLM backend from LLM_PROVIDER, or from the model name when "auto"."""
    name = model or settings.llm_model
    provider = settings.llm_provider
    if provider == "auto":
        if name.startswith("claude-"):
            provider = "anthropic"
        elif settings.openai_base_url:
            provider = "openai"
        else:
            provider = "ollama"

    if provider == "anthropic":
        return AnthropicClient(model=name, effort=settings.anthropic_effort)
    if provider == "openai":
        return OpenAICompatibleClient(
            model=name,
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
            reasoning_effort=settings.openai_reasoning_effort,
            fallback_model=settings.llm_fallback_model,
        )
    if provider == "ollama":
        return OllamaClient(model=name, base_url=settings.ollama_url, think=settings.ollama_think)
    raise ValueError(f"Unknown LLM_PROVIDER: {provider!r}")


def build_agent(
    settings: Settings | None = None,
    *,
    llm: LLMClient | None = None,
    model: str | None = None,
) -> SQLAgent:
    settings = settings or get_settings()
    db = Database(settings.database_url, statement_timeout_ms=settings.statement_timeout_ms)
    llm = llm or make_llm(settings, model)
    return SQLAgent(
        llm,
        db,
        schema=describe_schema(db, DEFAULT_ALLOWED_TABLES),
        allowed_tables=DEFAULT_ALLOWED_TABLES,
        max_steps=settings.max_agent_steps,
        max_rows=settings.max_result_rows,
        rows_shown_to_model=settings.rows_shown_to_model,
    )
