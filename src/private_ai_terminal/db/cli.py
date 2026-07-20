"""Command line database maintenance entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from private_ai_terminal.api.config import Settings, load_settings
from private_ai_terminal.services.backup_transfer_service import BackupTransferService
from private_ai_terminal.services.database_service import DatabaseService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Private AI Terminal SQLite maintenance")
    parser.add_argument(
        "command",
        choices=[
            "status",
            "upgrade",
            "init",
            "backup",
            "restore-test",
            "backup-package",
            "validate-package",
            "restore-package",
            "export-package",
            "import-package",
            "migration-drill",
        ],
    )
    parser.add_argument("--data-dir", type=Path, default=None, help="Override PTA_DATA_DIR for this run")
    parser.add_argument("--backup-dir", type=Path, default=None, help="Directory for legacy backup snapshots or M20 packages")
    parser.add_argument("--export-dir", type=Path, default=None, help="Directory for M20 data export packages")
    parser.add_argument("--drill-dir", type=Path, default=None, help="Directory for M20 migration/restore drills")
    parser.add_argument("--package-path", type=Path, default=None, help="Backup/export package path")
    parser.add_argument("--restore-path", type=Path, default=None, help="Restore target database path")
    parser.add_argument("--allow-overwrite", action="store_true", help="Allow restoring over the current configured database")
    parser.add_argument("--require-empty", action="store_true", help="Require target import instance to be empty")
    parser.add_argument("--no-redact", action="store_true", help="Create a non-redacted data export. Use only for local trusted drills")
    return parser


def resolve_settings(data_dir: Path | None) -> Settings:
    if data_dir is None:
        return load_settings()
    return Settings(data_dir=data_dir)


def require_package_path(path: Path | None) -> Path:
    if path is None:
        raise SystemExit("--package-path is required for this command")
    return path


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = resolve_settings(args.data_dir)
    service = DatabaseService(settings)
    transfer = BackupTransferService(settings)
    if args.command == "status":
        payload = service.status()
    elif args.command in {"upgrade", "init"}:
        payload = {"applied": service.upgrade(), "status": service.status()}
    elif args.command == "backup":
        payload = service.create_backup_snapshot(args.backup_dir)
    elif args.command == "restore-test":
        snapshot = service.create_backup_snapshot(args.backup_dir, reason="restore drill")
        restore_path = settings.data_dir / "restore_drills" / "restore-test.sqlite3"
        payload = {
            "backup": snapshot,
            "restore": service.restore_snapshot_to_path(Path(snapshot["backup_path"]), restore_path),
        }
    elif args.command == "backup-package":
        payload = transfer.create_consistent_backup(args.backup_dir)
    elif args.command == "validate-package":
        payload = transfer.validate_package(require_package_path(args.package_path))
    elif args.command == "restore-package":
        payload = transfer.restore_backup_package(
            require_package_path(args.package_path),
            restore_path=args.restore_path,
            allow_overwrite=args.allow_overwrite,
        )
    elif args.command == "export-package":
        payload = transfer.export_data_package(args.export_dir, redacted=not args.no_redact)
    elif args.command == "import-package":
        payload = transfer.import_data_package(require_package_path(args.package_path), require_empty=args.require_empty)
    else:
        payload = transfer.run_migration_drill(args.drill_dir)
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
