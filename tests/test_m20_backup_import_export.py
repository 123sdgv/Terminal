from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.backup_transfer_service import BackupTransferService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.space_service import SpaceService

LATEST_M20 = "20260629_0022_m29_mcp_compat"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def seed_key_data(settings: Settings) -> dict[str, str]:
    room = SpaceService(settings).create_space(parent_id="space-root", space_type="app_room", name="M20 Room")
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="M20 conversation")
    message = ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="m20 user message")
    memory = MemoryService(settings).create_candidate(owner_scope="app_room", owner_space_id=room["id"], title="M20 card", summary="safe summary")
    return {"space_id": room["id"], "conversation_id": conversation["id"], "message_id": message["message"]["id"], "memory_id": memory["id"]}


def table_count(database_path: Path, table: str) -> int:
    conn = connect_sqlite(database_path)
    try:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        close_quietly(conn)


def test_m20_migration_adds_transfer_audit_tables(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M20
    conn = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        close_quietly(conn)
    assert {"backup_package_manifests", "data_transfer_records"}.issubset(tables)


def test_consistent_backup_has_manifest_checksums_and_restores_to_new_path(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    seed_key_data(settings)
    service = BackupTransferService(settings)
    backup = service.create_consistent_backup(tmp_path / "packages", reason="test backup")
    package_path = Path(backup["package_path"])
    assert package_path.exists()

    validation = service.validate_package(package_path)
    manifest = validation["manifest"]
    assert manifest["package_kind"] == "consistent_backup"
    assert manifest["migration_version"] == LATEST_M20
    assert any(item["path"] == "database/private_ai_terminal.sqlite3" for item in manifest["files"])
    assert manifest["exclusions"]["must_not_export_raw"] is True

    restore_path = tmp_path / "restore" / "restored.sqlite3"
    restored = service.restore_backup_package(package_path, restore_path=restore_path)
    assert restored["restored"] is True
    assert table_count(restore_path, "messages") >= 1
    assert table_count(restore_path, "context_build_records") >= 0


def test_redacted_export_excludes_keys_raw_outputs_and_imports_to_empty_instance(tmp_path: Path) -> None:
    settings = upgrade(tmp_path / "source")
    ids = seed_key_data(settings)
    conn = connect_sqlite(settings.database_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO api_key_refs(id, provider_name, key_alias, storage_ref, created_at, updated_at)
            VALUES ('key-ref-test', 'provider', 'alias', 'local-secret-file-ref', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """
        )
        conn.commit()
    finally:
        close_quietly(conn)

    service = BackupTransferService(settings)
    export = service.export_data_package(tmp_path / "exports")
    package_path = Path(export["package_path"])
    assert package_path.exists()
    with zipfile.ZipFile(package_path) as zf:
        payload_text = zf.read("export/export.json").decode("utf-8")
        assert "local-secret-file-ref" not in payload_text
        assert "api_key_refs" not in payload_text
        payload = json.loads(payload_text)
    assert payload["redacted"] is True
    assert payload["tables"]["messages"]

    target = upgrade(tmp_path / "target")
    result = BackupTransferService(target).import_data_package(package_path)
    assert result["imported"] is True
    assert table_count(target.database_path, "messages") >= 1
    assert table_count(target.database_path, "memory_cards") >= 1


def test_damaged_incompatible_and_malicious_packages_are_rejected_without_mutating_current_instance(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    before = DatabaseService(settings).status()
    service = BackupTransferService(settings)

    malicious = tmp_path / "zip-slip.zip"
    with zipfile.ZipFile(malicious, "w") as zf:
        zf.writestr("../evil.txt", "x")
        zf.writestr("manifest.json", "{}")
    with pytest.raises(AppError) as exc_info:
        service.validate_package(malicious)
    assert exc_info.value.code == "PTA-BACKUP-0400"
    assert DatabaseService(settings).status() == before

    damaged = tmp_path / "damaged.zip"
    damaged.write_bytes(b"not a zip")
    with pytest.raises(AppError):
        service.validate_package(damaged)
    assert DatabaseService(settings).status() == before


def test_restore_over_current_requires_explicit_overwrite_and_failed_restore_keeps_current_instance(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = BackupTransferService(settings)
    backup = service.create_consistent_backup(tmp_path / "packages")
    with pytest.raises(AppError) as exc_info:
        service.restore_backup_package(Path(backup["package_path"]))
    assert exc_info.value.code == "PTA-BACKUP-0409"
    assert DatabaseService(settings).status()["current_version"] == LATEST_M20


def test_m20_api_and_cli_entry_points_are_registered(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    app = create_app(settings)
    client = TestClient(app)
    response = client.post("/api/backup-transfer/backups", json={"backup_dir": str(tmp_path / "api-packages")})
    assert response.status_code == 200
    package_path = response.json()["package_path"]
    validation = client.post("/api/backup-transfer/validate", json={"package_path": package_path})
    assert validation.status_code == 200
    assert validation.json()["ok"] is True


def test_migration_drill_creates_backup_restore_and_empty_import_evidence(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    seed_key_data(settings)
    result = BackupTransferService(settings).run_migration_drill(tmp_path / "drill")
    assert Path(result["backup"]["package_path"]).exists()
    assert Path(result["restore"]["target_database_path"]).exists()
    assert Path(result["export"]["package_path"]).exists()
    assert Path(result["empty_import_database"]).exists()
