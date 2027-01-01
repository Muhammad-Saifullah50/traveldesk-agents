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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
