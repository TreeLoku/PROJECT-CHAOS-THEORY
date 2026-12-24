"""Environment-based configuration. Every setting is read from CHAOS_* variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CHAOS_", env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://chaos:chaos@localhost:5432/chaos"
    log_level: str = "INFO"

    # World defaults, used when a new world is created.
    world_seed: int = 20260101
    population: int = Field(default=600, ge=60, le=20000)
    speed: float = Field(default=1.0, gt=0, le=6000, description="Virtual hours per real minute")
    autostart: bool = False

    # Dashboard administration. Control endpoints are refused while this is unset.
    admin_token: SecretStr | None = None
    allowed_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]
    rate_limit_per_minute: int = 600
    admin_rate_limit_per_minute: int = 60
    trust_proxy_headers: bool = False

    # AI providers. "mock" is a deterministic, offline strategist.
    ai_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: SecretStr | None = None
    # Set here and not taken from ANTHROPIC_BASE_URL, because the key goes wherever this points.
    anthropic_base_url: str = "https://api.anthropic.com"
    ceo_model: str = "claude-opus-5-6"
    news_model: str = "claude-haiku-5-5"
    ceo_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    news_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    ai_news: bool = False
    # 1 asks a real model every virtual day. Higher values cost less: in between, a CEO keeps to its last decision
    # unless something urgent happens.
    ceo_think_every_days: int = Field(default=1, ge=1, le=14)
    # Who decides when a real model fails or its budget is spent: the offline strategist, or nobody (the company holds course).
    ai_fallback: Literal["mock", "hold"] = "mock"
    ai_max_output_tokens: int = Field(default=16000, ge=1024, le=20000)
    ai_timeout_seconds: float = 400  # the first request with a new answer schema can spend up to 180 s compiling it
    ai_retry_seconds: float = Field(default=180, ge=0, le=900, description="How long to keep trying while the API is busy")
    ai_max_attempts: int = Field(default=2, ge=1, le=5)
    ai_concurrency: int = Field(default=6, ge=1, le=24)
    # Budgets are per virtual day and per world lifetime. Reaching one hands the decisions to `ai_fallback`.
    ai_daily_token_budget: int = 400_000
    ai_total_cost_budget_usd: float = 25.0

    # Worker
    worker_poll_seconds: float = 0.5
    tick_max_attempts: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
