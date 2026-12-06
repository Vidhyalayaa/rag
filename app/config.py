from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "PalmMind AI Backend"
    palmmind_api_key: SecretStr | None = None
    environment: Literal["development", "test", "production"] = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/palmmind"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "documents"
    redis_url: str = "redis://localhost:6379/0"
    subq_api_key: SecretStr | None = None
    subq_base_url: str = "https://api.subq.ai/v1"
    subq_chat_model: str = "subq-savant-1.4"
    google_api_key: SecretStr | None = None
    google_embedding_model: str | None = None
    google_embedding_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    google_embedding_dimensions: int = Field(default=768, gt=0)
    google_embedding_fallback_models: str = ""
    upload_max_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    retrieval_default_limit: int = Field(default=5, gt=0)
    retrieval_max_limit: int = Field(default=20, gt=0)
    context_max_chars: int = Field(default=6000, gt=0)
    document_tools_max_chars: int = Field(default=24_000, gt=0)
    redis_ttl_seconds: int = Field(default=86_400, gt=0)
    redis_max_messages: int = Field(default=20, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
