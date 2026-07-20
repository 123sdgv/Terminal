"""Database maintenance services for M02 persistence foundation."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.db.uow import SQLiteUnitOfWork


class DatabaseService:
    """Owns database upgrade, status, backup snapshot, and restore drill helpers."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._database_path = settings.database_path

    @property
    def database_path(self) -> Path:
        return self._database_path

    def status(self) -> dict[str, Any]:
        runner = MigrationRunner(self._database_path)
        return runner.status()

    def upgrade(self) -> list[str]:
        runner = MigrationRunner(self._database_path)
        applied = runner.upgrade()
        if applied:
            self._record_migration_log(applied)
        return applied

    def _record_migration_log(self, applied: list[str]) -> None:
        with SQLiteUnitOfWork(self._database_path) as uow:
            assert uow.logs is not None
            uow.logs.insert(
                log_type="migration_log",
                action_type="database.upgrade",
                target_type="schema_migrations",
                risk_level="green",
                after={"applied_versions": applied},
                status="success",
            )
            uow.commit()

    def create_backup_snapshot(self, backup_dir: Path | None = None, *, reason: str = "manual snapshot") -> dict[str, Any]:
        if not self._database_path.exists():
            self.upgrade()
        resolved_backup_dir = backup_dir or (self._settings.data_dir / "backups")
        resolved_backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = resolved_backup_dir / f"{self._database_path.stem}-{self._safe_timestamp()}.sqlite3"
        source = connect_sqlite(self._database_path)
        target = connect_sqlite(backup_path)
        try:
            source.backup(target)
        finally:
            close_quietly(target)
            close_quietly(source)
        sha256 = self._sha256(backup_path)
        size_bytes = backup_path.stat().st_size
        with SQLiteUnitOfWork(self._database_path) as uow:
            assert uow.backups is not None
            backup_id = uow.backups.insert_metadata(
                source_database_path=str(self._database_path),
                backup_path=str(backup_path),
                size_bytes=size_bytes,
                sha256=sha256,
                reason=reason,
                metadata={"schema_version": self.status()["current_version"]},
            )
            assert uow.logs is not None
            uow.logs.insert(
                log_type="backup_restore_log",
                action_type="database.backup_snapshot",
                target_type="backups",
                target_id=backup_id,
                risk_level="green",
                after={"backup_path": str(backup_path), "sha256": sha256},
                status="success",
            )
            uow.commit()
        return {
            "backup_id": backup_id,
            "backup_path": str(backup_path),
            "sha256": sha256,
            "size_bytes": size_bytes,
        }

    def restore_snapshot_to_path(self, backup_path: Path, restore_path: Path) -> dict[str, Any]:
        restore_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_path, restore_path)
        return {
            "restore_path": str(restore_path),
            "sha256": self._sha256(restore_path),
            "size_bytes": restore_path.stat().st_size,
        }

    def _safe_timestamp(self) -> str:
        from private_ai_terminal.db.common import utc_now

        return utc_now().replace(":", "").replace(".", "").replace("Z", "Z")

    def _sha256(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
