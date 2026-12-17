from typing import Literal

from pydantic import Field, PositiveInt, PostgresDsn, TypeAdapter, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", hide_input_in_errors=True)

    env: Literal["development", "production", "test", "staging"] = "development"
    cors_origins: str = "http://localhost:5173"
    database_url: str = Field(repr=False)
    max_upload_size_mb: PositiveInt = 10
    auth_attempts_per_minute: PositiveInt = 15
    requests_per_minute: PositiveInt = 180
    uploads_per_hour: PositiveInt = 10
    questions_per_minute: PositiveInt = 10
    questions_per_day: PositiveInt = 100
    max_chunks_per_document: PositiveInt = 100
    openai_api_key: str = Field(repr=False)
    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = Field(default="gemini-3.5-flash-lite", min_length=1)
    jwt_secret: str = Field(repr=False)
    jwt_expire_minutes: PositiveInt = 60

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.startswith(("postgres://", "postgresql://")) or "<" in value:
            raise ValueError("Provide a PostgreSQL connection URL")
        TypeAdapter(PostgresDsn).validate_python(value)
        return value

    @field_validator("openai_api_key")
    @classmethod
    def validate_openai_key(cls, value: str) -> str:
        key = value.strip()
        if not key or key == "sk-..." or any(c.isspace() for c in key):
            raise ValueError("Provide an OpenAI API key")
        return key

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        if (
            value != value.strip()
            or len(value.encode("utf-8")) < 32
            or len(set(value)) == 1
            or value == "replace-with-a-long-random-string"
        ):
            raise ValueError("Use a random HS256 signing secret of at least 32 bytes")
        return value


settings = Settings()
