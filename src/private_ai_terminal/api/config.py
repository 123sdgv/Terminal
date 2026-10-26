"""Configuration loading for local, test, and production environments."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from private_ai_terminal import __version__

from pydantic import Field, computed_field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EnvironmentName = Literal["development", "test", "production"]
CliRuntimeName = Literal["fake", "acp_sidecar"]
CredentialStoreBackend = Literal["auto", "windows_dpapi", "test_memory"]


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
    local_session_cookie_name: str = "pta_local_session"
    local_session_secret: str | None = Field(default=None, repr=False)
    local_session_ttl_seconds: int = Field(default=43_200, ge=300, le=604_800)
    notebook_access_secret: str | None = Field(default=None, repr=False)
    notebook_access_secret_version: str = "v1"
    notebook_access_policy_version: str = "nb01-v1"
    notebook_access_request_ttl_seconds: int = Field(default=3_600, ge=300, le=86_400)
    notebook_access_code_ttl_seconds: int = Field(default=600, ge=30, le=86_400)
    notebook_access_max_attempts: int = Field(default=5, ge=1, le=20)
    notebook_read_session_ttl_seconds: int = Field(default=900, ge=60, le=86_400)
    credential_store_backend: CredentialStoreBackend = "auto"
    credential_store_dirname: str = "credentials"
    openrouter_api_key: str | None = Field(default=None, repr=False)
    openai_compatible_api_key: str | None = Field(default=None, repr=False)
    local_ollama_base_url: str = "http://127.0.0.1:11434"
    cli_runtime_kind: CliRuntimeName = "fake"
    cli_allow_real_sidecar: bool = False
    cli_sidecar_production_enabled: bool = False
    cli_allow_explicit_sidecar_in_production: bool = False
    cli_readiness_ttl_seconds: int = Field(default=900, ge=60, le=86_400)
    cli_readiness_probe_timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)
    cli_sidecar_command: str = ""
    cli_sidecar_auth_method: str | None = None
    cli_sidecar_timeout_seconds: float = Field(default=60.0, gt=0.0, le=900.0)
    cli_wsl_distribution: str = "Ubuntu-E"
    cli_wsl_user: str = "administrator"
    cli_wsl_engine_path: str = "/home/administrator/projects/terminal_cli_engine/target/debug/terminal-cli-engine-stdio"
    cli_wsl_path: str = "/home/administrator/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    cli_grok_expected_source_rev: str = "c5c4ce03436b4bb2cec43d3feaa27dee0109bf37"
    cli_grok_expected_binary_sha256: str = "b641bf6397db1a89064b1e4814a17134f874e9b4598f431ef288a2b5b8e3841c"
    cli_grok_attestation_timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)
    cli_reflection_preflight_enabled: bool = True
    cli_reflection_device_id: str = ""
    cli_reflection_os_family: str = ""
    cli_reflection_shell_family: str = ""
    mcp_protocol_version: str = "2025-11-25"
    mcp_max_response_bytes: int = Field(default=2_000_000, ge=1_024, le=20_000_000)
    mcp_allow_insecure_remote_http: bool = False
    media_storage_dirname: str = "media"
    media_max_input_bytes: int = Field(default=10_000_000, ge=1_024, le=100_000_000)
    media_max_output_bytes: int = Field(default=10_000_000, ge=1_024, le=100_000_000)
    media_provider_timeout_seconds: float = Field(default=60.0, gt=0.0, le=900.0)
    media_allow_insecure_local_http: bool = False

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


    @field_validator("credential_store_backend")
    @classmethod
    def normalize_credential_store_backend(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"auto", "windows_dpapi", "test_memory"}:
            raise ValueError("PTA_CREDENTIAL_STORE_BACKEND must be auto, windows_dpapi, or test_memory")
        return normalized

    @field_validator("credential_store_dirname")
    @classmethod
    def validate_credential_store_dirname(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or normalized in {".", ".."} or "/" in normalized or "\\" in normalized:
            raise ValueError("PTA_CREDENTIAL_STORE_DIRNAME must be one safe directory name")
        return normalized

    @field_validator("cli_runtime_kind")
    @classmethod
    def normalize_cli_runtime_kind(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"fake", "acp_sidecar"}:
            raise ValueError("PTA_CLI_RUNTIME_KIND must be fake or acp_sidecar")
        return normalized

    @field_validator("cli_grok_expected_source_rev")
    @classmethod
    def validate_cli_grok_expected_source_rev(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized and (len(normalized) != 40 or any(ch not in "0123456789abcdef" for ch in normalized)):
            raise ValueError("PTA_CLI_GROK_EXPECTED_SOURCE_REV must be empty or a lowercase 40-character Git revision")
        return normalized

    @field_validator("cli_grok_expected_binary_sha256")
    @classmethod
    def validate_cli_grok_expected_binary_sha256(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized and (len(normalized) != 64 or any(ch not in "0123456789abcdef" for ch in normalized)):
            raise ValueError("PTA_CLI_GROK_EXPECTED_BINARY_SHA256 must be empty or a lowercase SHA256 value")
        return normalized

    @computed_field
    @property
    def optional_ai_keys_configured(self) -> bool:
        return bool(self.openrouter_api_key or self.openai_compatible_api_key)

    @computed_field
    @property
    def database_path(self) -> Path:
        return self.data_dir / self.database_filename

    @field_validator("media_storage_dirname")
    @classmethod
    def validate_media_storage_dirname(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or normalized in {".", ".."} or "/" in normalized or "\\" in normalized:
            raise ValueError("PTA_MEDIA_STORAGE_DIRNAME must be one safe directory name")
        return normalized

    @computed_field
    @property
    def media_storage_path(self) -> Path:
        return self.data_dir / self.media_storage_dirname

    @computed_field
    @property
    def credential_store_path(self) -> Path:
        return self.data_dir / self.credential_store_dirname

    @computed_field
    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache(maxsize=1)
def load_settings() -> Settings:
    return Settings()
