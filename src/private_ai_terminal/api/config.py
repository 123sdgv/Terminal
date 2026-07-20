"""Configuration loading for local, test, and production environments."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from private_ai_terminal import __version__

from pydantic import Field, computed_field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EnvironmentName = Literal["development", "test", "production"]


class Settings(BaseSettings):
    """Safe default runtime settings.

    API keys are optional in M01 and are never returned by health endpoints or errors.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="PTA_",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "私人 AI 终端"
    app_version: str = __version__
    app_env: EnvironmentName = "development"
    debug: bool = False
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    data_dir: Path = Path("data")
    database_filename: str = "private_ai_terminal.sqlite3"
    log_level: str = "INFO"
    openrouter_api_key: str | None = Field(default=None, repr=False)
    openai_compatible_api_key: str | None = Field(default=None, repr=False)
    local_ollama_base_url: str = "http://127.0.0.1:11434"

    @field_validator("app_env")
    @classmethod
    def normalize_environment(cls, value: str) -> str:
        normalized = value.strip().lower()
        allowed = {"development", "test", "production"}
        if normalized not in allowed:
            raise ValueError("PTA_APP_ENV must be development, test, or production")
        return normalized

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in allowed:
            raise ValueError("PTA_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return normalized

    @computed_field
    @property
    def optional_ai_keys_configured(self) -> bool:
        return bool(self.openrouter_api_key or self.openai_compatible_api_key)

    @computed_field
    @property
    def database_path(self) -> Path:
        return self.data_dir / self.database_filename

    @computed_field
    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    return Settings()
