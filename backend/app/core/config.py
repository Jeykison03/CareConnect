"""Application settings. Everything comes from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_env: Literal["development", "test", "staging", "production"] = "development"
    secret_key: str
    database_url: str
    public_url: str = "http://localhost:8080"
    app_timezone: str = "Europe/Dublin"
    emergency_number: str = "112"

    access_token_minutes: int = 15
    refresh_token_days: int = 7
    invitation_hours: int = 72
    email_code_minutes: int = 15
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = False
    mail_from: str = "CareConnect AI <no-reply@careconnect.test>"

    ai_provider: Literal["demo", "anthropic", "openai"] = "demo"
    ai_api_key: str = ""
    ai_model: str = ""
    ai_base_url: str = ""
    ai_send_free_text: bool = False

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @model_validator(mode="after")
    def check_safe(self):
        if len(self.secret_key) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        if self.is_deployed and not self.public_url.startswith("https://"):
            raise ValueError("PUBLIC_URL must use https outside development")
        if self.ai_provider != "demo" and not self.ai_api_key:
            raise ValueError("AI_API_KEY is required unless AI_PROVIDER=demo")
        if self.ai_provider == "openai" and not self.ai_model:
            raise ValueError("AI_MODEL is required when AI_PROVIDER=openai")
        return self

    @property
    def is_deployed(self) -> bool:
        return self.app_env in ("staging", "production")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
