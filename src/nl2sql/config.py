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
    # gpt-oss reasoning depth (low | medium | high). Low saves free-tier tokens.
    openai_reasoning_effort: str = "low"
    # Model used when the main one's daily quota runs out (Groq: separate quota).
    llm_fallback_model: str = ""

    # Public deployments: max questions per client IP per hour (0 = no limit).
    rate_limit_per_hour: int = 0
    # Repeated questions (e.g. the example chips) are answered from memory,
    # without calling the LLM. Entries kept, and for how long (0 = no cache).
    answer_cache_size: int = 256
    answer_cache_hours: float = 24

    # Agent loop limits.
    max_agent_steps: int = 6  # model turns before giving up
    max_result_rows: int = 200  # LIMIT enforced on every query
    # Rows sent back to the LLM per query. The app shows the full table; the
    # model only needs enough to write a short answer, and every row is input
    # tokens on each following step.
    rows_shown_to_model: int = 25
    statement_timeout_ms: int = 5000


@lru_cache
def get_settings() -> Settings:
    return Settings()
