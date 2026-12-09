"""Application configuration via pydantic-settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_prefix="SIGNALDESK_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"
    app_name: str = "SignalDesk AI"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./signaldesk_dev.db"
    backup_dir: str = "./backups"

    secret_key: str = Field(
        default="dev-only-insecure-key-replace-in-production-32bytes",
        min_length=16,
    )
    access_token_expire_minutes: int = 60

    market_data_mode: Literal["auto", "live", "snapshot_only"] = "auto"
    provider_timeout_seconds: float = 8.0
    provider_max_retries: int = 2
    upstox_access_token: str = ""

    llm_provider: Literal["deterministic", "gemini", "openai_compatible"] = "deterministic"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_timeout_seconds: float = 15.0

    allowed_source_domains: str = (
        "nseindia.com,bseindia.com,sebi.gov.in,rbi.org.in,reuters.com,"
        "economictimes.indiatimes.com,livemint.com,moneycontrol.com,"
        "business-standard.com,thehindubusinessline.com,financialexpress.com"
    )
    cors_origins: str = "http://localhost:3000,http://localhost:5173"
    max_request_bytes: int = 1_048_576
    rate_limit_per_minute: int = 60
    max_concurrent_jobs: int = 4

    model_version: str = "signaldesk-model-v1.0.0"
    formula_version: str = "deterministic-formula-v1.0.0"

    @field_validator("secret_key")
    @classmethod
    def validate_production_secret(cls, value: str, info) -> str:
        env = info.data.get("env", "development")
        if env == "production" and "dev-only" in value:
            raise ValueError("Production requires a non-default SIGNALDESK_SECRET_KEY")
        return value

    @property
    def allowed_domain_list(self) -> list[str]:
        return [d.strip().lower() for d in self.allowed_source_domains.split(",") if d.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
