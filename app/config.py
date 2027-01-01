from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str | None = None
    openrouter_api_base: str = "https://openrouter.ai/api/v1"
    serpapi_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    iata_api_key: SecretStr | None = None
    iata_api_base_url: str = "https://iata.co/api/v1"
    clerk_jwks_url: str | None = None
    clerk_issuer: str | None = None
    clerk_audience: str | None = None
    clerk_authorized_parties: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    provider_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    agent_timeout_seconds: float = Field(default=180.0, gt=0, le=600)
    database_url: SecretStr | None = None
    daily_plan_limit: int = Field(default=10, ge=1, le=1000)

    sendgrid_api_key: SecretStr | None = None
    email_from: str | None = None
    email_from_name: str = "TravelDesk Demo"
    email_reply_to: str | None = None

    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str | None = None
    smtp_pass: SecretStr | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True

    booking_email_fallback_to_console: bool = True
    app_public_base_url: str = "http://localhost:8000"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
