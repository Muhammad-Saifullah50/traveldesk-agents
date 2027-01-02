from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_version: str = "0.1.0"
    log_level: str = "INFO"

    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str | None = None
    openrouter_api_base: str = "https://openrouter.ai/api/v1"
    openrouter_model_allowlist: list[str] = Field(default_factory=list)
    prompt_version: str = "2026-05-13"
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

    # AIOps / runtime hardening
    max_query_chars: int = Field(default=5_000, ge=100, le=20_000)
    max_request_body_bytes: int = Field(default=32_768, ge=1_024, le=262_144)
    rate_limit_requests_per_minute: int = Field(default=60, ge=1, le=10_000)
    enable_metrics: bool = True
    enable_tracing: bool = False
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "traveldesk-api"
    expose_error_details: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        normalized = value.upper().strip()
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if normalized not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return normalized

    def model_is_allowed(self, model: str | None) -> bool:
        if not model:
            return False
        if not self.openrouter_model_allowlist:
            return True
        return model in self.openrouter_model_allowlist

    def production_warnings(self) -> list[str]:
        warnings: list[str] = []
        if self.app_env != "production":
            return warnings
        if not self.clerk_jwks_url or not self.clerk_issuer:
            warnings.append("Clerk auth is not fully configured.")
        if not self.database_url:
            warnings.append("DATABASE_URL is not configured.")
        if "http://localhost:3000" in self.allowed_origins:
            warnings.append("ALLOWED_ORIGINS still contains localhost.")
        if "http://localhost:3000" in self.clerk_authorized_parties:
            warnings.append("CLERK_AUTHORIZED_PARTIES still contains localhost.")
        if self.expose_error_details:
            warnings.append("EXPOSE_ERROR_DETAILS is enabled in production.")
        if not self.openrouter_model:
            warnings.append("OPENROUTER_MODEL is not configured.")
        return warnings


@lru_cache
def get_settings() -> Settings:
    return Settings()
