"""Application settings.

All configuration is environment driven. Defaults match the local development
profile in `.env.example`; production deployments must override credentials and
secrets. Secrets use ``SecretStr`` so they never appear in repr/log output.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://tally_app:dev_app_password@127.0.0.1:5432/tally"
)
DEFAULT_READER_DATABASE_URL = (
    "postgresql+psycopg://tally_reader:dev_reader_password@127.0.0.1:5432/tally"
)
DEFAULT_ADMIN_DATABASE_URL = (
    "postgresql+psycopg://tally_admin:dev_admin_password@127.0.0.1:5432/tally"
)
DEFAULT_WORKER_DATABASE_URL = (
    "postgresql+psycopg://tally_worker:dev_worker_password@127.0.0.1:5432/tally"
)
DEFAULT_DEV_JWT_SECRET = "dev-only-jwt-secret-change-me-0123456789"
LOCAL_APP_ENVS = frozenset({"development", "local", "test"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    log_level: str = "INFO"

    database_url: str = DEFAULT_DATABASE_URL
    reader_database_url: str = DEFAULT_READER_DATABASE_URL
    admin_database_url: str = DEFAULT_ADMIN_DATABASE_URL
    worker_database_url: str = DEFAULT_WORKER_DATABASE_URL

    jwt_secret: SecretStr = SecretStr(DEFAULT_DEV_JWT_SECRET)
    jwt_ttl_minutes: int = Field(default=30, ge=1, le=1440)

    deepseek_api_key: SecretStr = SecretStr("")
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    deepseek_max_tokens: int = Field(default=1024, ge=64, le=8192)
    # PlanSpec emits a plan plus several QuerySpec objects; 1024 was truncating
    # some responses, so it gets its own (larger) budget.
    deepseek_plan_max_tokens: int = Field(default=2048, ge=64, le=8192)
    # 单价用于评测成本回填；保持 0 表示未配置，评测报告不会编造金额。
    deepseek_price_input_per_m_cny: float = Field(default=0.0, ge=0)
    deepseek_price_output_per_m_cny: float = Field(default=0.0, ge=0)
    llm_provider: str = "mock"
    llm_timeout_seconds: int = Field(default=30, ge=1, le=120)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_transport_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_backoff_seconds: float = Field(default=1.0, gt=0, le=30)

    query_timeout_ms: int = Field(default=5000, ge=100, le=60000)
    max_queries_per_run: int = Field(default=10, ge=1, le=100)
    max_cost_units: float = Field(default=100.0, gt=0)
    max_rows: int = Field(default=1000, ge=1, le=10000)
    max_attempts: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: float = Field(default=5.0, gt=0, le=600)
    retry_backoff_max_seconds: int = Field(default=120, ge=1, le=3600)
    worker_poll_seconds: float = Field(default=1.0, gt=0, le=30)
    heartbeat_interval_seconds: float = Field(default=15.0, gt=0, le=3600)
    stale_heartbeat_seconds: int = Field(default=60, ge=5, le=3600)

    @field_validator("reader_database_url")
    @classmethod
    def _reader_must_not_use_admin_role(cls, value: str) -> str:
        if "tally_admin" in value:
            raise ValueError("READER_DATABASE_URL must not use the tally_admin role")
        return value

    @model_validator(mode="after")
    def _jwt_secret_is_safe_outside_local(self) -> Settings:
        secret = self.jwt_secret.get_secret_value()
        if not secret.strip():
            raise ValueError("JWT_SECRET must not be empty")
        if self.app_env.strip().lower() in LOCAL_APP_ENVS:
            return self
        if secret == DEFAULT_DEV_JWT_SECRET:
            raise ValueError(
                "JWT_SECRET must be changed when APP_ENV is not development/local/test"
            )
        if len(secret) < 32:
            raise ValueError(
                "JWT_SECRET must be at least 32 characters when APP_ENV is not"
                " development/local/test"
            )
        return self

    @model_validator(mode="after")
    def _heartbeat_must_beat_before_the_reaper(self) -> Settings:
        if self.heartbeat_interval_seconds >= self.stale_heartbeat_seconds:
            raise ValueError(
                "heartbeat_interval_seconds must be smaller than stale_heartbeat_seconds"
                f" ({self.heartbeat_interval_seconds} >= {self.stale_heartbeat_seconds})"
            )
        if self.retry_backoff_max_seconds < self.retry_backoff_seconds:
            raise ValueError(
                "retry_backoff_max_seconds must not be smaller than retry_backoff_seconds"
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
