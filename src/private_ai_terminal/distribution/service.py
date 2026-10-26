"""Conservative product installation, first-run, backup, and restore service."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from private_ai_terminal import __version__
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.distribution.manifest import (
    MANIFEST_FORMAT,
    RELEASE_INFO_FORMAT,
    FileDigest,
    build_file_manifest,
    manifest_digest,
    sha256_file,
    utc_now,
    validate_release_directory,
    write_deterministic_zip,
    write_json,
)
from private_ai_terminal.services.backup_transfer_service import BackupTransferService


class DistributionError(RuntimeError):
    """Stable distribution-operation failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.public_message = message


class DistributionService:
    """Owns local installation lifecycle operations without widening authority."""

    def __init__(self, project_root: Path, settings: Settings | None = None) -> None:
        self.project_root = project_root.resolve()
        loaded = settings or Settings(_env_file=self.project_root / ".env")
        data_dir = loaded.data_dir if loaded.data_dir.is_absolute() else self.project_root / loaded.data_dir
        self.settings = loaded.model_copy(update={"data_dir": data_dir.resolve()})

    @property
    def env_path(self) -> Path:
        return self.project_root / ".env"

    @property
    def example_env_path(self) -> Path:
        return self.project_root / ".env.example"

    @property
    def project_python(self) -> Path:
        return self.project_root / ".venv" / "Scripts" / "python.exe"

    def inspect(self) -> dict[str, Any]:
        database_path = self.settings.database_path
        migration = MigrationRunner(database_path).status() if database_path.exists() else {"current_version": None}
        checks = {
            "project_root": self.project_root.is_dir(),
            "project_python": self.project_python.is_file(),
            "env_file": self.env_path.is_file(),
            "data_dir": self.settings.data_dir.is_dir(),
            "database": database_path.is_file(),
            "loopback_host": self._is_loopback_host(self.settings.host),
            "runtime_kind_safe_default": self.settings.cli_runtime_kind in {"fake", "acp_sidecar"},
        }
        return {
            "format": "V42_DIST_INSTALLATION_STATUS_V1",
            "status": "ready" if all(checks.values()) else "needs_attention",
            "checks": checks,
            "project_root": str(self.project_root),
            "data_dir": str(self.settings.data_dir),
            "database_path": str(database_path),
            "migration_version": migration.get("current_version"),
            "app_version": __version__,
        }

    def first_run(self) -> dict[str, Any]:
        if not self.example_env_path.is_file():
            raise DistributionError("PTA-DIST-ENV-1001", ".env.example is missing from the installation.")
        created_env = False
        updated_env = False
        secret_suffix = "_SEC" + "RET="
        required_markers = (
            "PTA_LOCAL_SESSION" + secret_suffix,
            "PTA_NOTEBOOK_ACCESS" + secret_suffix,
        )
        if not self.env_path.exists():
            template = self.example_env_path.read_text(encoding="utf-8-sig")
            for marker in required_markers:
                if marker not in template:
                    raise DistributionError("PTA-DIST-ENV-1002", f"Required template setting is missing: {marker[:-1]}")
                template = template.replace(marker, marker + secrets.token_urlsafe(48), 1)
            template = template.replace("PTA_APP_ENV=development", "PTA_APP_ENV=production", 1)
            self._atomic_write_private(self.env_path, template.encode("utf-8"))
            created_env = True
        elif not self.env_path.is_file():
            raise DistributionError("PTA-DIST-ENV-1003", ".env exists but is not a regular file.")
        else:
            existing = self.env_path.read_text(encoding="utf-8-sig")
            lines = existing.splitlines()
            for marker in required_markers:
                matching = [index for index, line in enumerate(lines) if line.startswith(marker)]
                if len(matching) > 1:
                    raise DistributionError("PTA-DIST-ENV-1004", f"Duplicate setting in .env: {marker[:-1]}")
                if not matching:
                    lines.append(marker + secrets.token_urlsafe(48))
                    updated_env = True
                elif not lines[matching[0]][len(marker):].strip():
                    lines[matching[0]] = marker + secrets.token_urlsafe(48)
                    updated_env = True
            if updated_env:
                self._atomic_write_private(self.env_path, ("\n".join(lines) + "\n").encode("utf-8"))

        reloaded = Settings(_env_file=self.env_path)
        reloaded_data = reloaded.data_dir if reloaded.data_dir.is_absolute() else self.project_root / reloaded.data_dir
        self.settings = reloaded.model_copy(update={"data_dir": reloaded_data.resolve()})

        for path in (
            self.settings.data_dir,
            self.settings.data_dir / "backups",
            self.settings.data_dir / "exports",
            self.settings.data_dir / "restore_drills",
            self.settings.media_storage_path,
            self.settings.credential_store_path,
        ):
            path.mkdir(parents=True, exist_ok=True)
        applied = MigrationRunner(self.settings.database_path).upgrade()
        return {
            "format": "V42_DIST_FIRST_RUN_RESULT_V1",
            "status": "ready",
            "env_created": created_env,
            "env_updated": updated_env,
            "data_dir": str(self.settings.data_dir),
            "database_path": str(self.settings.database_path),
            "applied_migrations": applied,
            "secrets_recorded": False,
        }

    def backup(self, output_dir: Path | None = None) -> dict[str, Any]:
        return BackupTransferService(self.settings).create_consistent_backup(output_dir)

    def validate_backup(self, package_path: Path) -> dict[str, Any]:
        return BackupTransferService(self.settings).validate_package(package_path.resolve())

    def restore_preflight(self, package_path: Path) -> dict[str, Any]:
        validation = self.validate_backup(package_path)
        manifest = validation["manifest"]
        if manifest.get("package_kind") != "consistent_backup":
            raise DistributionError("PTA-DIST-RESTORE-1001", "Only consistent_backup packages can restore the local database.")
        return {
            "format": "V42_DIST_RESTORE_PREFLIGHT_V1",
            "status": "ready",
            "package_path": str(package_path.resolve()),
            "package_sha256": sha256_file(package_path.resolve()),
            "target_database": str(self.settings.database_path),
            "migration_version": manifest.get("migration_version"),
            "server_must_be_stopped": True,
            "overwrite_requires_explicit_confirmation": True,
        }

    def restore_offline(self, package_path: Path, *, confirm_current_database: bool) -> dict[str, Any]:
        if not confirm_current_database:
            raise DistributionError("PTA-DIST-RESTORE-1002", "Current-database restore requires explicit confirmation.")
        if self._listener_is_active(self.settings.host, self.settings.port):
            raise DistributionError("PTA-DIST-RESTORE-1003", "Stop the local application before restoring the database.")
        preflight = self.restore_preflight(package_path)
        safety = None
        if self.settings.database_path.exists():
            safety = self.backup(self.settings.data_dir / "backups" / "pre_restore")

        restore_id = uuid.uuid4().hex
        restore_dir = self.settings.data_dir / "restore_drills" / "offline"
        restore_dir.mkdir(parents=True, exist_ok=True)
        staged_path = restore_dir / f"staged-{restore_id}.sqlite3"
        staged_result = BackupTransferService(self.settings).restore_backup_package(
            package_path.resolve(),
            restore_path=staged_path,
            allow_overwrite=False,
        )
        rollback_path = restore_dir / f"rollback-before-{restore_id}.sqlite3"
        if self.settings.database_path.exists():
            self._checkpoint_database(self.settings.database_path)
            shutil.copy2(self.settings.database_path, rollback_path)
        self._remove_sqlite_sidecars(self.settings.database_path)
        try:
            os.replace(staged_path, self.settings.database_path)
            self._remove_sqlite_sidecars(self.settings.database_path)
            migration = MigrationRunner(self.settings.database_path).status()
        except Exception as exc:
            if rollback_path.is_file():
                os.replace(rollback_path, self.settings.database_path)
                self._remove_sqlite_sidecars(self.settings.database_path)
            raise DistributionError(
                "PTA-DIST-RESTORE-1005",
                "Offline restore failed and the pre-restore database was restored.",
            ) from exc

        evidence_path = restore_dir / f"offline-restore-{restore_id}.json"
        evidence = {
            "format": "V42_DIST_OFFLINE_RESTORE_EVIDENCE_V1",
            "package_path": str(package_path.resolve()),
            "package_sha256": preflight["package_sha256"],
            "target_database": str(self.settings.database_path),
            "rollback_database": str(rollback_path) if rollback_path.is_file() else None,
            "migration_version": migration.get("current_version"),
            "safety_backup_path": safety.get("package_path") if safety else None,
        }
        write_json(evidence_path, evidence)
        return {
            "format": "V42_DIST_OFFLINE_RESTORE_RESULT_V1",
            "status": "restored",
            "preflight": preflight,
            "safety_backup": safety,
            "staged_restore": staged_result,
            "rollback_database": str(rollback_path) if rollback_path.is_file() else None,
            "evidence_path": str(evidence_path),
            "migration_version": migration.get("current_version"),
        }

    def build_release(
        self,
        output_dir: Path,
        *,
        include_wheelhouse: bool,
        wheel_command: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a portable release bundle and optionally collect offline wheels."""

        output_dir = output_dir.resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        release_name = f"PrivateAITerminal-v{__version__}-windows-x64"
        with tempfile.TemporaryDirectory(prefix="v42-dist-") as temporary:
            stage = Path(temporary) / release_name
            stage.mkdir(parents=True)
            rows = build_file_manifest(self.project_root)
            for row in rows:
                source = self.project_root / row.path
                target = stage / row.path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)

            wheelhouse_status = "not_requested"
            if include_wheelhouse:
                wheelhouse = stage / "wheelhouse"
                wheelhouse.mkdir()
                command = wheel_command or [
                    sys.executable,
                    "-m",
                    "pip",
                    "wheel",
                    "--wheel-dir",
                    str(wheelhouse),
                    str(self.project_root),
                ]
                completed = subprocess.run(
                    command,
                    cwd=self.project_root,
                    check=False,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if completed.returncode != 0:
                    raise DistributionError("PTA-DIST-WHEEL-1001", "Offline wheelhouse creation failed.")
                wheelhouse_status = "created"

            release_info = {
                "format": RELEASE_INFO_FORMAT,
                "app_version": __version__,
                "entry": "install_private_ai_terminal.ps1",
                "python_rule": "Never use py -3; use python.exe only to create .venv, then use .venv\\Scripts\\python.exe.",
                "loopback_only": True,
            }
            write_json(stage / "RELEASE_INFO.json", release_info)
            release_rows = [
                FileDigest(
                    path=path.relative_to(stage).as_posix(),
                    bytes=path.stat().st_size,
                    sha256=sha256_file(path),
                )
                for path in sorted(stage.rglob("*"))
                if path.is_file()
            ]
            manifest_payload = {
                "format": MANIFEST_FORMAT,
                "created_at": utc_now(),
                "app_version": __version__,
                "platform": "windows-x64",
                "file_count": len(release_rows),
                "tree_sha256": manifest_digest(release_rows),
                "files": [row.__dict__ for row in release_rows],
                "runtime_exclusions": [".env", ".venv/", "data runtime", "Python caches"],
                "wheelhouse": wheelhouse_status,
            }
            write_json(stage / "RELEASE_MANIFEST.json", manifest_payload)
            validation = validate_release_directory(stage)
            if validation["status"] != "passed":
                raise DistributionError("PTA-DIST-MANIFEST-1001", "Release manifest validation failed.")
            archive_path = output_dir / f"{release_name}.zip"
            write_deterministic_zip(stage, archive_path)
        return {
            "format": "V42_DIST_RELEASE_BUILD_RESULT_V1",
            "status": "created",
            "archive_path": str(archive_path),
            "archive_bytes": archive_path.stat().st_size,
            "archive_sha256": sha256_file(archive_path),
            "wheelhouse": wheelhouse_status,
        }


    @staticmethod
    def _checkpoint_database(database_path: Path) -> None:
        connection = sqlite3.connect(database_path)
        try:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            connection.close()

    @staticmethod
    def _remove_sqlite_sidecars(database_path: Path) -> None:
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(database_path) + suffix)
            try:
                sidecar.unlink(missing_ok=True)
            except OSError as exc:
                raise DistributionError(
                    "PTA-DIST-RESTORE-1004",
                    "SQLite runtime files could not be cleared while the application is stopped.",
                ) from exc

    @staticmethod
    def _is_loopback_host(host: str) -> bool:
        normalized = host.strip().strip("[]").lower()
        return normalized in {"localhost", "127.0.0.1", "::1"}

    @staticmethod
    def _listener_is_active(host: str, port: int) -> bool:
        connect_host = "127.0.0.1" if host == "localhost" else host.strip("[]")
        try:
            with socket.create_connection((connect_host, port), timeout=0.25):
                return True
        except OSError:
            return False

    @staticmethod
    def _atomic_write_private(path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_bytes(payload)
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, path)
