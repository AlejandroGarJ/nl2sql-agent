"""Settings loaded from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Connection string for the *read-only* role, never the admin user.
    database_url: str = "postgresql://nl2sql_reader:nl2sql_reader@localhost:5433/pagila"

    # Model used to answer questions. Names starting with "claude-" use the
    # Anthropic API; anything else (e.g. "qwen3:8b") is served by Ollama.
    llm_model: str = "claude-sonnet-5-5"
    # Claude reasoning depth. "low" keeps latency and cost down.
    anthropic_effort: str = "low"
    # Local models through Ollama (free).
    ollama_url: str = "http://localhost:11434"
    ollama_think: bool = False

    # Agent loop limits.
    max_agent_steps: int = 6  # model turns before giving up
    max_result_rows: int = 200  # LIMIT enforced on every query
    rows_shown_to_model: int = 50  # rows sent back to the LLM per query
    statement_timeout_ms: int = 5000


@lru_cache
def get_settings() -> Settings:
    return Settings()
