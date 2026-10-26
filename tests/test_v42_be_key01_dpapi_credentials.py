from __future__ import annotations

from pathlib import Path
import sqlite3
import sys

import pytest

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.database_service import DatabaseService


def settings_for(tmp_path: Path, *, app_env: str = "test", backend: str = "auto") -> Settings:
    return Settings(
        app_env=app_env,
        data_dir=tmp_path,
        debug=False,
        credential_store_backend=backend,
    )


def upgrade(tmp_path: Path, *, app_env: str = "test", backend: str = "auto") -> Settings:
    settings = settings_for(tmp_path, app_env=app_env, backend=backend)
    DatabaseService(settings).upgrade()
    return settings


def all_database_and_log_text(settings: Settings) -> str:
    connection = connect_sqlite(settings.database_path)
    try:
        pieces: list[str] = []
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in tables:
            if table.startswith("sqlite_"):
                continue
            try:
                rows = connection.execute(f'SELECT * FROM "{table}"').fetchall()
            except sqlite3.DatabaseError:
                continue
            pieces.extend(str(tuple(row)) for row in rows)
        return "\n".join(pieces)
    finally:
        close_quietly(connection)


def test_key01_test_backend_is_explicit_memory_only_and_never_persists_plaintext(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    secret = "".join(["sk-key01-", "memory-only-sentinel-123456789"])
    service = ApiKeyService(settings)

    created = service.create_api_key_ref(
        provider_name="openrouter",
        key_alias="main",
        secret_value=secret,
        metadata={"secret_note": secret, "safe_label": "primary"},
    )
    record, resolved = service.resolve_secret(created["id"])

    assert resolved == secret
    assert record["storage_ref"] == "[redacted-storage-ref]"
    assert record["storage_backend"] == "secure_credential_store"
    assert record["metadata"]["credential_protection"] == "test_process_memory"
    assert not settings.credential_store_path.exists()
    assert secret not in all_database_and_log_text(settings)


def test_key01_storage_reference_path_traversal_is_rejected(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ApiKeyService(settings)
    with pytest.raises(AppError) as exc_info:
        service._safe_legacy_path("../outside.key")
    assert exc_info.value.code == "PTA-KEY-PATH-0400"

    with pytest.raises(AppError) as exc_info:
        service._read_test_secret("test-memory:../../outside")
    assert exc_info.value.code == "PTA-KEY-PATH-0400"


def test_key01_non_windows_production_auto_backend_fails_closed(tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("Non-Windows fail-closed contract is tested only outside Windows.")
    settings = upgrade(tmp_path, app_env="production", backend="auto")
    with pytest.raises(AppError) as exc_info:
        ApiKeyService(settings).create_api_key_ref(
            provider_name="openrouter",
            key_alias="prod",
            secret_value="sk-key01-production-secret-123456",
        )
    assert exc_info.value.code == "PTA-KEY-SECURE-0501"


def test_key01_test_backend_cannot_be_enabled_in_production(tmp_path: Path) -> None:
    settings = upgrade(tmp_path, app_env="production", backend="test_memory")
    with pytest.raises(AppError) as exc_info:
        ApiKeyService(settings).create_api_key_ref(
            provider_name="openrouter",
            key_alias="invalid-test-store",
            secret_value="sk-key01-production-test-backend-123456",
        )
    assert exc_info.value.code == "PTA-KEY-SECURE-0503"


def test_key01_legacy_plaintext_reference_is_lazily_migrated_and_deleted(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    secret = "".join(["sk-key01-", "legacy-plaintext-sentinel-123456"])
    legacy_dir = settings.data_dir / "legacy_credentials"
    legacy_dir.mkdir(parents=True)
    legacy_file = legacy_dir / "legacy.key"
    legacy_file.write_text(secret, encoding="utf-8")

    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.api_key_refs is not None
        key_ref_id = uow.api_key_refs.create(
            provider_name="openrouter",
            key_alias="legacy",
            storage_ref="legacy_credentials/legacy.key",
            storage_backend="local_file",
            metadata={"legacy": True},
        )
        uow.commit()

    record, resolved = ApiKeyService(settings).resolve_secret(key_ref_id)
    assert resolved == secret
    assert not legacy_file.exists()
    assert record["metadata"]["legacy_plaintext_migrated"] is True

    connection = connect_sqlite(settings.database_path)
    try:
        row = connection.execute(
            "SELECT storage_ref, metadata_json FROM api_key_refs WHERE id = ?",
            (key_ref_id,),
        ).fetchone()
    finally:
        close_quietly(connection)
    assert str(row["storage_ref"]).startswith("test-memory:")
    assert secret not in str(tuple(row))


def test_key01_secret_metadata_fields_are_dropped(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    secret = "".join(["sk-key01-", "metadata-sentinel-123456"])
    created = ApiKeyService(settings).create_api_key_ref(
        provider_name="openrouter",
        key_alias="metadata",
        secret_value=secret,
        metadata={
            "api_key_copy": secret,
            "password": secret,
            "normal_label": "kept",
        },
    )
    assert created["metadata"]["normal_label"] == "kept"
    assert "api_key_copy" not in created["metadata"]
    assert "password" not in created["metadata"]
    assert secret not in all_database_and_log_text(settings)


@pytest.mark.skipif(sys.platform != "win32", reason="Real CurrentUser DPAPI is available only on Windows.")
def test_key01_real_windows_dpapi_round_trip_contains_no_plaintext(tmp_path: Path) -> None:
    settings = upgrade(tmp_path, app_env="production", backend="windows_dpapi")
    service = ApiKeyService(settings)
    probe = service.dpapi_probe()
    assert probe["ok"] is True
    assert probe["backend"] == "windows_dpapi_current_user"
    assert probe["plaintext_present"] is False

    secret = "".join(["sk-key01-", "real-dpapi-sentinel-123456789"])
    created = service.create_api_key_ref(
        provider_name="openrouter",
        key_alias="windows-probe",
        secret_value=secret,
    )
    encrypted_files = list(settings.credential_store_path.glob("*.dpapi"))
    assert len(encrypted_files) == 1
    assert secret.encode("utf-8") not in encrypted_files[0].read_bytes()
    _, resolved = service.resolve_secret(created["id"])
    assert resolved == secret


def test_key01_malformed_secure_reference_is_rejected_before_file_access(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.api_key_refs is not None
        key_ref_id = uow.api_key_refs.create(
            provider_name="openrouter",
            key_alias="malformed",
            storage_ref="test-memory:../../escape",
            storage_backend="local_file",
            metadata={},
        )
        uow.commit()
    with pytest.raises(AppError) as exc_info:
        ApiKeyService(settings).resolve_secret(key_ref_id)
    assert exc_info.value.code == "PTA-KEY-PATH-0400"
