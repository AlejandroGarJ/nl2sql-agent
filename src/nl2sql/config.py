"""Settings loaded from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Connection string for the *read-only* role, never the admin user.
    database_url: str = "postgresql://nl2sql_reader:nl2sql_reader@localhost:5433/pagila"
    # Owner connection string, used only by `nl2sql setup-db`, never by the app.
    # `neon env pull -e DATABASE_URL_UNPOOLED` writes Neon's direct owner URL.
    admin_database_url: str = Field(
        default="", validation_alias=AliasChoices("ADMIN_DATABASE_URL", "DATABASE_URL_UNPOOLED")
    )

    # Model used to answer questions. Unless LLM_PROVIDER says otherwise,
    # "claude-*" uses the Anthropic API, any other name uses an
    # OpenAI-compatible API if OPENAI_BASE_URL is set, and Ollama if not.
    llm_model: str = "claude-sonnet-5-5"
    llm_provider: str = "auto"  # auto | anthropic | ollama | openai
    # Claude reasoning depth. "low" keeps latency and cost down.
    anthropic_effort: str = "low"
    # Local models through Ollama (free).
    ollama_url: str = "http://localhost:11434"
    ollama_think: bool = False
    # Hosted OpenAI-compatible APIs, e.g. Groq's free tier.
    openai_base_url: str = ""
    openai_api_key: str = ""

    # Public deployments: max questions per client IP per hour (0 = no limit).
    rate_limit_per_hour: int = 0

    # Agent loop limits.
    max_agent_steps: int = 6  # model turns before giving up
    max_result_rows: int = 200  # LIMIT enforced on every query
    rows_shown_to_model: int = 50  # rows sent back to the LLM per query
    statement_timeout_ms: int = 5000


@lru_cache
def get_settings() -> Settings:
    return Settings()
