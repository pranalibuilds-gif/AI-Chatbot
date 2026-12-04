from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Chatbot API"
    environment: str = "development"
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_jwt_audience: str = "authenticated"
    supabase_jwt_secret: str | None = None
    database_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    max_context_tokens: int = Field(default=4000, ge=1)
    recent_messages_to_keep: int = Field(default=6, ge=1)
    allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    chat_rate_limit: str = "20/minute"
    max_request_body_bytes: int = Field(default=65_536, ge=1)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
