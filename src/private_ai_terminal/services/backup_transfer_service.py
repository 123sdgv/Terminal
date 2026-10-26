"""M20 safe local backup, export/import, restore, and migration drill service."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from private_ai_terminal import __version__
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import new_id, to_json_text, utc_now
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

LATEST_EXPORT_SCHEMA = 1
MAX_PACKAGE_BYTES = 1024 * 1024 * 1024
SENSITIVE_NAME_MARKERS = (".env", "secret", "api_key", "apikey", "token", "private_key")
SECRET_VALUE_MARKERS = ("sk-", "bearer ", "-----begin ")

PRIVATE_NOTEBOOK_TABLES = frozenset(
    {
        "private_notebooks",
        "private_notebook_databases",
        "private_notebook_pages",
        "private_notebook_blocks",
        "private_notebook_decorations",
    }
)

# V42-BE-SEC-01: portable/ordinary export never includes private Notebook tables.
# A consistent local database backup remains a separate recovery mechanism.
EXPORT_TABLES = [
    "spaces",
    "model_instances",
    "core_ai_identities",
    "conversations",
    "conversation_branches",
    "messages",
    "message_versions",
    "message_token_stats",
    "memory_cards",
    "memory_links",
    "context_build_records",
    "context_build_record_items",
    "context_source_status_records",
    "logs",
]

IMPORT_TABLES = EXPORT_TABLES

ID_COLUMNS = {
    "spaces": ["id", "parent_id"],
    "model_instances": ["id", "owner_space_id", "owner_object_id"],
    "core_ai_identities": ["id", "mainline_space_id", "private_notebook_space_id", "current_model_instance_id"],
    "conversations": ["id", "space_id", "root_branch_id", "active_branch_id", "context_start_message_id"],
    "conversation_branches": ["id", "conversation_id", "parent_branch_id", "forked_from_message_id", "forked_from_version_id"],
    "messages": ["id", "conversation_id", "branch_id", "parent_message_id", "space_id", "active_version_id"],
    "message_versions": ["id", "message_id"],
    "message_token_stats": ["id", "message_id", "message_version_id"],
    "memory_cards": ["id", "owner_space_id", "owner_object_id", "source_space_id", "source_conversation_id", "source_message_id", "deprecated_by_card_id", "conflict_group_id"],
    "memory_links": ["id", "memory_card_id", "target_id"],
    "private_notebooks": ["id", "core_ai_identity_id", "space_id", "root_page_id"],
    "private_notebook_databases": ["id", "notebook_id"],
    "private_notebook_pages": ["id", "notebook_id", "database_id", "parent_page_id", "created_via_pending_change_id"],
    "private_notebook_blocks": ["id", "notebook_id", "page_id", "parent_block_id"],
    "private_notebook_decorations": ["id", "notebook_id", "page_id", "block_id", "target_id"],
    "context_build_records": ["id", "request_id", "conversation_id", "branch_id", "trigger_message_id", "model_instance_id", "space_id", "object_id"],
    "context_build_record_items": ["id", "context_build_record_id", "source_id", "source_version_id", "author_model_instance_id"],
    "context_source_status_records": ["id", "context_build_record_id"],
    "logs": ["id", "scope_space_id", "related_space_id", "conversation_id", "message_id", "message_version_id", "branch_id", "target_id", "request_id", "object_id"],
}

SENSITIVE_TABLE_FIELDS = {
    "logs": {"before_json", "after_json", "input_json", "output_json", "error_message"},
    "context_build_records": {"snapshot_json", "plan_json", "resolved_context_json"},
    "context_build_record_items": {"content_snapshot"},
}


class BackupTransferService:
    """Creates verifiable packages and restores/imports them with conservative safety gates."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._database_path = settings.database_path
        self._data_dir = settings.data_dir

    def create_consistent_backup(self, backup_dir: Path | None = None, *, reason: str = "manual consistent backup") -> dict[str, Any]:
        self._ensure_upgraded()
        resolved_dir = backup_dir or (self._data_dir / "backups")
        resolved_dir.mkdir(parents=True, exist_ok=True)
        timestamp = self._safe_timestamp()
        package_path = resolved_dir / f"private-ai-terminal-backup-{timestamp}.zip"
        db_temp = resolved_dir / f"private-ai-terminal-backup-{timestamp}.sqlite3"
        source = connect_sqlite(self._database_path)
        target = connect_sqlite(db_temp)
        try:
            source.backup(target)
        finally:
            close_quietly(target)
            close_quietly(source)
        migration_version = MigrationRunner(db_temp).status()["current_version"]
        manifest = self._base_manifest("consistent_backup", migration_version=migration_version)
        entries: list[dict[str, Any]] = []
        with zipfile.ZipFile(package_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            db_arc = "database/private_ai_terminal.sqlite3"
            zf.write(db_temp, db_arc)
            entries.append(self._entry_manifest(db_temp, db_arc))
            for path in self._iter_safe_local_files():
                arc = "files/" + path.relative_to(self._data_dir).as_posix()
                zf.write(path, arc)
                entries.append(self._entry_manifest(path, arc))
            manifest["files"] = entries
            manifest["package_sha256_without_self"] = "computed-by-file-list"
            self._write_json_to_zip(zf, "manifest.json", manifest)
            self._write_text_to_zip(zf, "recovery/README.txt", "Restore with scripts/db_manage.py restore-package --package-path <zip> --restore-path <db>.\n")
        db_temp.unlink(missing_ok=True)
        manifest_hash = self._hash_json(manifest)
        self._record_manifest(package_path=package_path, kind="consistent_backup", manifest=manifest, manifest_hash=manifest_hash, status="created")
        self._log_event("backup_restore_log", "backup.package.create", "backups", risk="green", after={"package_path": str(package_path), "manifest_hash": manifest_hash}, reason=reason)
        return {"package_path": str(package_path), "manifest": manifest, "manifest_hash": manifest_hash, "size_bytes": package_path.stat().st_size}

    def validate_package(self, package_path: Path, *, record: bool = True) -> dict[str, Any]:
        package_path = package_path.resolve()
        if not package_path.exists():
            raise AppError("PTA-BACKUP-0404", "Backup/export package not found.", 404)
        if package_path.stat().st_size > MAX_PACKAGE_BYTES:
            raise AppError("PTA-BACKUP-0413", "Package too large for local restore/import preflight.", 413)
        try:
            with zipfile.ZipFile(package_path, "r") as zf:
                self._validate_zip_paths(zf)
                manifest = self._read_manifest(zf)
                self._validate_manifest_shape(manifest)
                self._validate_checksums(zf, manifest)
                self._scan_for_export_secret_leaks(zf, manifest)
        except AppError:
            raise
        except (zipfile.BadZipFile, OSError, json.JSONDecodeError) as exc:
            raise AppError("PTA-BACKUP-0400", "Invalid backup/export package.", 400, details={"error": str(exc)}) from exc
        manifest_hash = self._hash_json(manifest)
        if record:
            self._record_manifest(package_path=package_path, kind=str(manifest["package_kind"]), manifest=manifest, manifest_hash=manifest_hash, status="verified")
            self._log_event("backup_restore_log", "backup.package.validate", "backup_package_manifests", risk="green", after={"package_path": str(package_path), "manifest_hash": manifest_hash})
        return {"ok": True, "package_path": str(package_path), "manifest": manifest, "manifest_hash": manifest_hash}

    def restore_backup_package(self, package_path: Path, *, restore_path: Path | None = None, allow_overwrite: bool = False) -> dict[str, Any]:
        validation = self.validate_package(package_path)
        manifest = validation["manifest"]
        if manifest["package_kind"] != "consistent_backup":
            raise AppError("PTA-BACKUP-0400", "Only consistent_backup packages can be restored as a database snapshot.", 400)
        target_path = restore_path or self._database_path
        if target_path.resolve() == self._database_path.resolve() and not allow_overwrite:
            raise AppError("PTA-BACKUP-0409", "Overwriting current database requires allow_overwrite=true.", 409)
        record_id = self._record_transfer("restore_preflight", package_path=package_path, target_database_path=target_path, status="success", manifest=manifest, preflight={"compatible": True})
        rollback_path = Path("")
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            if target_path.exists():
                rollback_path = target_path.parent / f"rollback-before-restore-{self._safe_timestamp()}.sqlite3"
                shutil.copy2(target_path, rollback_path)
            with zipfile.ZipFile(package_path, "r") as zf:
                db_member = next((item for item in manifest["files"] if item["path"] == "database/private_ai_terminal.sqlite3"), None)
                if db_member is None:
                    raise AppError("PTA-BACKUP-0400", "Backup manifest has no database entry.", 400)
                with zf.open(db_member["path"], "r") as src, open(target_path, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            self._ensure_database_readable(target_path)
            self._record_transfer("restore_apply", package_path=package_path, target_database_path=target_path, status="success", manifest=manifest, rollback_snapshot_path=rollback_path)
            self._log_event("backup_restore_log", "backup.package.restore", "data_transfer_records", target_id=record_id, risk="yellow", after={"target_database_path": str(target_path), "rollback_snapshot_path": str(rollback_path)})
            return {"restored": True, "target_database_path": str(target_path), "rollback_snapshot_path": str(rollback_path), "manifest": manifest}
        except Exception as exc:
            if rollback_path and rollback_path.exists():
                shutil.copy2(rollback_path, target_path)
                status = "rolled_back"
            else:
                status = "failed"
            self._record_transfer("restore_apply", package_path=package_path, target_database_path=target_path, status=status, manifest=manifest, rollback_snapshot_path=rollback_path, error_message=str(exc))
            if isinstance(exc, AppError):
                raise
            raise AppError("PTA-BACKUP-0500", "Restore failed and rollback policy was applied.", 500, details={"error": str(exc)}) from exc

    def export_data_package(
        self,
        export_dir: Path | None = None,
        *,
        tables: Iterable[str] | None = None,
        redacted: bool = True,
        reason: str = "manual data export",
    ) -> dict[str, Any]:
        self._ensure_upgraded()
        resolved_dir = export_dir or (self._data_dir / "exports")
        resolved_dir.mkdir(parents=True, exist_ok=True)
        timestamp = self._safe_timestamp()
        package_path = resolved_dir / f"private-ai-terminal-export-{timestamp}.zip"
        if not redacted:
            raise AppError(
                "PTA-EXPORT-0403",
                "Portable data export must remain redacted.",
                403,
            )
        requested_tables = list(tables) if tables is not None else list(EXPORT_TABLES)
        forbidden_tables = sorted(set(requested_tables).intersection(PRIVATE_NOTEBOOK_TABLES))
        if forbidden_tables:
            raise AppError(
                "PTA-EXPORT-0403",
                "Private Notebook data is excluded from ordinary export.",
                403,
                details={"forbidden_tables": forbidden_tables},
            )
        table_list = [table for table in requested_tables if table in EXPORT_TABLES]
        payload = {"schema": LATEST_EXPORT_SCHEMA, "redacted": True, "tables": {}}
        connection = connect_sqlite(self._database_path)
        try:
            existing_tables = self._table_names(connection)
            for table in table_list:
                if table not in existing_tables:
                    payload["tables"][table] = []
                    continue
                rows = [dict(row) for row in connection.execute(f"SELECT * FROM {table}").fetchall()]
                rows = self._filter_portable_export_rows(table, rows)
                payload["tables"][table] = [self._redact_export_row(table, row, redacted=redacted) for row in rows]
        finally:
            close_quietly(connection)
        manifest = self._base_manifest("data_export")
        manifest["export_schema"] = LATEST_EXPORT_SCHEMA
        manifest["redacted"] = redacted
        manifest["scope"] = {
            "tables": table_list,
            "excluded": [
                "api_key_refs",
                "provider raw payloads",
                "external_model_outputs.must_not_export_raw",
                "all private Notebook tables and bodies",
            ],
        }
        manifest["files"] = []
        with zipfile.ZipFile(package_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            export_bytes = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
            zf.writestr("export/export.json", export_bytes)
            manifest["files"].append({"path": "export/export.json", "size_bytes": len(export_bytes), "sha256": hashlib.sha256(export_bytes).hexdigest()})
            self._write_json_to_zip(zf, "manifest.json", manifest)
        manifest_hash = self._hash_json(manifest)
        self.validate_package(package_path)
        self._record_transfer("export_create", package_path=package_path, status="success", scope=manifest["scope"], manifest=manifest)
        self._log_event("backup_restore_log", "export.package.create", "data_transfer_records", risk="yellow", after={"package_path": str(package_path), "manifest_hash": manifest_hash}, reason=reason)
        return {"package_path": str(package_path), "manifest": manifest, "manifest_hash": manifest_hash, "row_counts": {table: len(payload["tables"].get(table, [])) for table in table_list}}

    def import_data_package(self, package_path: Path, *, require_empty: bool = False) -> dict[str, Any]:
        validation = self.validate_package(package_path)
        manifest = validation["manifest"]
        if manifest["package_kind"] != "data_export":
            raise AppError("PTA-IMPORT-0400", "Only data_export packages can be imported.", 400)
        with zipfile.ZipFile(package_path, "r") as zf:
            payload = json.loads(zf.read("export/export.json").decode("utf-8"))
        if int(payload.get("schema", 0)) != LATEST_EXPORT_SCHEMA:
            raise AppError("PTA-IMPORT-0409", "Unsupported export schema version.", 409)
        connection = connect_sqlite(self._database_path)
        id_map: dict[str, str] = {}
        inserted = 0
        try:
            connection.execute("BEGIN IMMEDIATE")
            # Imports may contain parent/child rows or version/message cycles. Defer FK
            # checks until all package rows have been inserted and remapped.
            connection.execute("PRAGMA defer_foreign_keys = ON")
            if require_empty:
                existing_user_rows = 0
                for table in IMPORT_TABLES:
                    if table in self._table_names(connection):
                        existing_user_rows += connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                if existing_user_rows:
                    raise AppError("PTA-IMPORT-0409", "Target instance is not empty.", 409)
            for table in IMPORT_TABLES:
                rows = payload.get("tables", {}).get(table, [])
                if not rows or table not in self._table_names(connection):
                    continue
                columns = [row[1] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()]
                for row in rows:
                    remapped = self._remap_import_row(connection, table, row, columns, id_map)
                    col_names = [column for column in columns if column in remapped]
                    placeholders = ",".join("?" for _ in col_names)
                    sql = f"INSERT OR IGNORE INTO {table}({','.join(col_names)}) VALUES ({placeholders})"
                    connection.execute(sql, [remapped[column] for column in col_names])
                    inserted += 1
            self._repair_import_optional_foreign_keys(connection)
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                print("PTA_FK_VIOLATIONS_BEGIN")
                for violation in violations[:200]:
                    print(
                        "PTA_FK_VIOLATION "
                        f"table={violation[0]} "
                        f"rowid={violation[1]} "
                        f"parent={violation[2]} "
                        f"fkid={violation[3]}"
                    )
                print("PTA_FK_VIOLATIONS_END")
                raise AppError(
                    "PTA-BACKUP-0499",
                    "Import foreign key violations before commit.",
                    400,
                    details={
                        "violation_count": len(violations),
                        "first_violations": [
                            {
                                "table": row[0],
                                "rowid": row[1],
                                "parent": row[2],
                                "fkid": row[3],
                            }
                            for row in violations[:20]
                        ],
                    },
                )
            connection.commit()
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            close_quietly(connection)
        self._record_transfer("import_apply", package_path=package_path, status="success", manifest=manifest, id_map=id_map)
        self._log_event("backup_restore_log", "import.package.apply", "data_transfer_records", risk="yellow", after={"package_path": str(package_path), "inserted_rows": inserted, "id_map_size": len(id_map)})
        return {"imported": True, "inserted_rows": inserted, "id_map": id_map, "manifest": manifest}

    def _repair_import_optional_foreign_keys(self, connection) -> None:
        # Portable exports may omit pending_changes while preserving active domain rows.
        # These created_via_* references are provenance/audit pointers, not core domain ownership.
        # If their parent row is not present in the imported package, clear the optional pointer
        # rather than rejecting the whole restore drill.
        optional_refs = [
            ("memory_cards", "created_via_pending_change_id", "pending_changes"),
            ("public_memory_chunks", "created_via_pending_change_id", "pending_changes"),
            ("reference_bridges", "created_via_pending_change_id", "pending_changes"),
            ("private_notebook_pages", "created_via_pending_change_id", "pending_changes"),
        ]

        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        for table, column, parent_table in optional_refs:
            if table not in table_names or parent_table not in table_names:
                continue

            columns = {
                row[1]
                for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
            }

            if column not in columns:
                continue

            connection.execute(
                f"""
                UPDATE {table}
                SET {column} = NULL
                WHERE {column} IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1
                    FROM {parent_table}
                    WHERE {parent_table}.id = {table}.{column}
                  )
                """
            )


    def run_migration_drill(self, drill_dir: Path | None = None) -> dict[str, Any]:
        self._ensure_upgraded()
        resolved = drill_dir or (self._data_dir / "restore_drills")
        resolved.mkdir(parents=True, exist_ok=True)
        backup = self.create_consistent_backup(resolved, reason="M20 migration restore drill")
        restore_path = resolved / f"restore-drill-{self._safe_timestamp()}.sqlite3"
        restored = self.restore_backup_package(Path(backup["package_path"]), restore_path=restore_path)
        import_dir = resolved / "exports"
        export = self.export_data_package(import_dir, reason="M20 import-to-empty drill")
        empty_settings = Settings(app_env=self._settings.app_env, data_dir=resolved / "empty_instance", debug=self._settings.debug)
        MigrationRunner(empty_settings.database_path).upgrade()
        BackupTransferService(empty_settings).import_data_package(Path(export["package_path"]))
        result = {"backup": backup, "restore": restored, "export": export, "empty_import_database": str(empty_settings.database_path)}
        self._record_transfer("migration_drill", package_path=Path(backup["package_path"]), target_database_path=restore_path, status="success", manifest=backup["manifest"], preflight=result)
        self._log_event("backup_restore_log", "migration.drill.success", "data_transfer_records", risk="green", after=result)
        return result

    def _ensure_upgraded(self) -> None:
        MigrationRunner(self._database_path).upgrade()

    def _base_manifest(self, package_kind: str, *, migration_version: str | None = None) -> dict[str, Any]:
        status = MigrationRunner(self._database_path).status() if self._database_path.exists() else {"current_version": None}
        return {
            "manifest_version": 1,
            "package_kind": package_kind,
            "app_version": getattr(self._settings, "app_version", None) or __version__,
            "code_version": __version__,
            "migration_version": migration_version or status.get("current_version"),
            "created_at": utc_now(),
            "database_filename": self._settings.database_filename,
            "exclusions": {
                "api_keys": "real keys and secret storage are never exported",
                "must_not_export_raw": True,
                "raw_sensitive_snapshots": True,
                "private_notebooks": "excluded from ordinary data_export; only protected local recovery backup may contain them",
            },
        }

    def _iter_safe_local_files(self) -> Iterable[Path]:
        if not self._data_dir.exists():
            return []
        excluded_roots = {self._database_path.resolve(), (self._data_dir / "backups").resolve(), (self._data_dir / "exports").resolve(), (self._data_dir / "restore_drills").resolve()}
        safe_dirs = [self._data_dir / "files", self._data_dir / "documents"]
        files: list[Path] = []
        for root in safe_dirs:
            if not root.exists():
                continue
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                resolved = path.resolve()
                if any(resolved == ex or ex in resolved.parents for ex in excluded_roots):
                    continue
                if self._is_sensitive_path(path):
                    continue
                files.append(path)
        return files

    def _entry_manifest(self, path: Path, arc_path: str) -> dict[str, Any]:
        return {"path": arc_path, "size_bytes": path.stat().st_size, "sha256": self._sha256(path)}

    def _write_json_to_zip(self, zf: zipfile.ZipFile, path: str, value: dict[str, Any]) -> None:
        zf.writestr(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"))

    def _write_text_to_zip(self, zf: zipfile.ZipFile, path: str, value: str) -> None:
        zf.writestr(path, value.encode("utf-8"))

    def _validate_zip_paths(self, zf: zipfile.ZipFile) -> None:
        seen: set[str] = set()
        for info in zf.infolist():
            raw_name = info.filename.replace("\\", "/")
            if not raw_name or raw_name.startswith("/") or raw_name.startswith("~") or "//" in raw_name:
                raise AppError("PTA-BACKUP-0400", "Unsafe or empty archive path.", 400, details={"path": raw_name})
            parts = raw_name.split("/")
            if any(part in ("", ".", "..") for part in parts):
                raise AppError("PTA-BACKUP-0400", "Zip-slip path rejected.", 400, details={"path": raw_name})
            if os.path.isabs(raw_name):
                raise AppError("PTA-BACKUP-0400", "Absolute archive path rejected.", 400, details={"path": raw_name})
            normalized = str(Path(*parts).as_posix())
            if normalized in seen:
                raise AppError("PTA-BACKUP-0400", "Duplicate archive path rejected.", 400, details={"path": raw_name})
            seen.add(normalized)
            if self._is_sensitive_name(raw_name):
                raise AppError("PTA-BACKUP-0400", "Sensitive filename rejected from portable package.", 400, details={"path": raw_name})

    def _read_manifest(self, zf: zipfile.ZipFile) -> dict[str, Any]:
        try:
            return json.loads(zf.read("manifest.json").decode("utf-8"))
        except KeyError as exc:
            raise AppError("PTA-BACKUP-0400", "Package is missing manifest.json.", 400) from exc

    def _validate_manifest_shape(self, manifest: dict[str, Any]) -> None:
        required = {"manifest_version", "package_kind", "created_at", "migration_version", "files", "exclusions"}
        missing = sorted(required - set(manifest))
        if missing:
            raise AppError("PTA-BACKUP-0400", "Package manifest is missing required fields.", 400, details={"missing": missing})
        if manifest["package_kind"] not in {"consistent_backup", "data_export"}:
            raise AppError("PTA-BACKUP-0400", "Unsupported package kind.", 400)
        exclusions = manifest.get("exclusions") or {}
        if not exclusions.get("must_not_export_raw"):
            raise AppError("PTA-BACKUP-0400", "Package does not declare raw-output exclusion.", 400)

    def _validate_checksums(self, zf: zipfile.ZipFile, manifest: dict[str, Any]) -> None:
        names = set(zf.namelist())
        for item in manifest.get("files", []):
            path = item.get("path")
            if path not in names:
                raise AppError("PTA-BACKUP-0400", "Manifest references missing package file.", 400, details={"path": path})
            data = zf.read(path)
            digest = hashlib.sha256(data).hexdigest()
            if digest != item.get("sha256"):
                raise AppError("PTA-BACKUP-0400", "Package checksum mismatch.", 400, details={"path": path})

    def _scan_for_export_secret_leaks(self, zf: zipfile.ZipFile, manifest: dict[str, Any]) -> None:
        if manifest.get("package_kind") != "data_export":
            return
        for item in manifest.get("files", []):
            path = str(item.get("path"))
            if self._is_sensitive_name(path):
                raise AppError("PTA-BACKUP-0400", "Sensitive filename in export package.", 400, details={"path": path})
            raw = zf.read(path)[:2_000_000]
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                # Non-JSON payloads are uncommon in data_export. For them, only scan high-confidence
                # secret token shapes. Do not reject harmless schema words such as api_key_ref.
                text = raw.decode("utf-8", errors="ignore").lower()
                for marker in SECRET_VALUE_MARKERS:
                    if marker in text:
                        raise AppError("PTA-BACKUP-0400", "Secret-like value rejected in export package.", 400, details={"path": path})
                continue
            self._scan_json_values_for_export_secret_leaks(payload, path)

    def _scan_json_values_for_export_secret_leaks(self, value: Any, path: str) -> None:
        # Scan JSON values only. Keys such as api_key_ref are schema metadata, not leaked secrets.
        if isinstance(value, dict):
            for child in value.values():
                self._scan_json_values_for_export_secret_leaks(child, path)
            return
        if isinstance(value, list):
            for child in value:
                self._scan_json_values_for_export_secret_leaks(child, path)
            return
        if not isinstance(value, str):
            return
        lowered = value.lower()
        for marker in SECRET_VALUE_MARKERS:
            if marker in lowered:
                raise AppError("PTA-BACKUP-0400", "Secret-like value rejected in export package.", 400, details={"path": path})

    def _filter_portable_export_rows(self, table: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if table == "spaces":
            return [row for row in rows if row.get("space_type") != "core_ai_private_notebook"]
        return rows

    def _redact_export_row(self, table: str, row: dict[str, Any], *, redacted: bool) -> dict[str, Any]:
        safe = dict(row)
        if not redacted:
            return safe
        for field in SENSITIVE_TABLE_FIELDS.get(table, set()):
            if field in safe:
                safe[field] = "{}" if field.endswith("_json") else "[REDACTED]"
        if table == "model_instances" and "api_key_ref" in safe:
            # Export model identity metadata so context records can be restored,
            # but never carry secret/key references into a portable export.
            safe["api_key_ref"] = ""
        if table == "logs":
            safe["privacy_level"] = "redacted_snapshot" if "privacy_level" in safe else safe.get("privacy_level")
        return safe

    def _remap_import_row(self, connection: sqlite3.Connection, table: str, row: dict[str, Any], columns: list[str], id_map: dict[str, str]) -> dict[str, Any]:
        remapped = dict(row)
        if "id" in remapped:
            old_id = str(remapped["id"])
            if old_id in id_map:
                remapped["id"] = id_map[old_id]
            elif self._row_id_exists(connection, table, old_id):
                # Canonical seed rows are already present after migration; keep the stable id and let
                # INSERT OR IGNORE preserve the target row so children can keep pointing at it.
                id_map.setdefault(old_id, old_id)
        for column in ID_COLUMNS.get(table, []):
            if column in remapped and remapped[column] in id_map:
                remapped[column] = id_map[str(remapped[column])]
        now = utc_now()
        for column in ("created_at", "updated_at", "started_at", "finished_at"):
            if column in columns and column not in remapped:
                remapped[column] = now
        return remapped

    def _row_id_exists(self, connection: sqlite3.Connection, table: str, row_id: str) -> bool:
        try:
            return connection.execute(f"SELECT 1 FROM {table} WHERE id = ? LIMIT 1", (row_id,)).fetchone() is not None
        except sqlite3.OperationalError:
            return False

    def _record_manifest(self, *, package_path: Path, kind: str, manifest: dict[str, Any], manifest_hash: str, status: str) -> str:
        manifest_id = new_id()
        now = utc_now()
        with SQLiteUnitOfWork(self._database_path) as uow:
            assert uow.connection is not None
            uow.connection.execute(
                """
                INSERT INTO backup_package_manifests(
                    id, package_kind, package_path, manifest_hash, manifest_json, app_version,
                    migration_version, status, verified_at, created_at, updated_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    manifest_id,
                    kind,
                    str(package_path),
                    manifest_hash,
                    to_json_text(manifest),
                    str(manifest.get("app_version") or ""),
                    str(manifest.get("migration_version") or ""),
                    status,
                    utc_now() if status == "verified" else None,
                    now,
                    now,
                    "{}",
                ),
            )
            uow.commit()
        return manifest_id

    def _record_transfer(
        self,
        operation: str,
        *,
        package_path: Path | None = None,
        source_database_path: Path | None = None,
        target_database_path: Path | None = None,
        status: str,
        scope: dict[str, Any] | None = None,
        manifest: dict[str, Any] | None = None,
        id_map: dict[str, str] | None = None,
        preflight: dict[str, Any] | None = None,
        rollback_snapshot_path: Path | None = None,
        error_message: str | None = None,
    ) -> str:
        record_id = new_id()
        now = utc_now()
        with SQLiteUnitOfWork(self._database_path) as uow:
            assert uow.connection is not None
            uow.connection.execute(
                """
                INSERT INTO data_transfer_records(
                    id, operation, package_path, source_database_path, target_database_path,
                    status, scope_json, manifest_json, id_map_json, preflight_json,
                    rollback_snapshot_path, error_message, started_at, finished_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    operation,
                    str(package_path or ""),
                    str(source_database_path or self._database_path),
                    str(target_database_path or ""),
                    status,
                    to_json_text(scope or {}),
                    to_json_text(manifest or {}),
                    to_json_text(id_map or {}),
                    to_json_text(preflight or {}),
                    str(rollback_snapshot_path or ""),
                    error_message,
                    now,
                    now,
                    "{}",
                ),
            )
            uow.commit()
        return record_id

    def _log_event(self, log_type: str, action_type: str, target_type: str, *, target_id: str | None = None, risk: str = "green", after: dict[str, Any] | None = None, reason: str = "") -> None:
        try:
            with SQLiteUnitOfWork(self._database_path) as uow:
                assert uow.logs is not None
                uow.logs.insert(
                    log_type=log_type,
                    action_type=action_type,
                    target_type=target_type,
                    target_id=target_id,
                    risk_level=risk,
                    after=after or {},
                    reason=reason,
                    status="success",
                )
                uow.commit()
        except Exception:
            # Logging must never corrupt a finished backup/restore package operation.
            return

    def _ensure_database_readable(self, path: Path) -> None:
        conn = connect_sqlite(path)
        try:
            conn.execute("PRAGMA integrity_check").fetchone()
            conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchall()
        finally:
            close_quietly(conn)

    def _table_names(self, connection: sqlite3.Connection) -> set[str]:
        return {str(row["name"]) for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

    def _safe_timestamp(self) -> str:
        return utc_now().replace(":", "").replace(".", "").replace("Z", "Z")

    def _sha256(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _hash_json(self, value: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def _is_sensitive_path(self, path: Path) -> bool:
        return self._is_sensitive_name(path.as_posix())

    def _is_sensitive_name(self, name: str) -> bool:
        lowered = name.lower()
        return any(marker in lowered for marker in SENSITIVE_NAME_MARKERS)
