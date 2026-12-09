"""Settings loaded from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Connection string for the *read-only* role, never the admin user.
    database_url: str = "postgresql://nl2sql_reader:nl2sql_reader@localhost:5432/pagila"

    # Model used to answer questions. Evaluation can override it per run.
    anthropic_model: str = "claude-sonnet-5-5"
    # Reasoning depth. "low" keeps latency and cost down for interactive use.
    anthropic_effort: str = "low"

    # Agent loop limits.
    max_agent_steps: int = 6  # model turns before giving up
    max_result_rows: int = 200  # LIMIT enforced on every query
    rows_shown_to_model: int = 50  # rows sent back to the LLM per query
    statement_timeout_ms: int = 5000


@lru_cache
def get_settings() -> Settings:
    return Settings()
