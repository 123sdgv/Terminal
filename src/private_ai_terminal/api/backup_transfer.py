"""M20 backup/export/import/restore routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.backup_transfer_service import BackupTransferService

router = APIRouter(prefix="/api/backup-transfer", tags=["backup-transfer"])


class BackupCreateRequest(BaseModel):
    backup_dir: str | None = None
    reason: str = "manual consistent backup"


class PackagePathRequest(BaseModel):
    package_path: str


class RestoreRequest(BaseModel):
    package_path: str
    restore_path: str | None = None
    allow_overwrite: bool = False


class ExportCreateRequest(BaseModel):
    export_dir: str | None = None
    tables: list[str] | None = None
    redacted: bool = True
    reason: str = "manual data export"


class ImportRequest(BaseModel):
    package_path: str
    require_empty: bool = False


class DrillRequest(BaseModel):
    drill_dir: str | None = None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/backups")
def create_consistent_backup(payload: BackupCreateRequest, request: Request) -> dict[str, Any]:
    service = BackupTransferService(get_settings(request))
    return service.create_consistent_backup(
        Path(payload.backup_dir) if payload.backup_dir else None,
        reason=payload.reason,
    )


@router.post("/validate")
def validate_package(payload: PackagePathRequest, request: Request) -> dict[str, Any]:
    return BackupTransferService(get_settings(request)).validate_package(Path(payload.package_path))


@router.post("/restore")
def restore_package(payload: RestoreRequest, request: Request) -> dict[str, Any]:
    return BackupTransferService(get_settings(request)).restore_backup_package(
        Path(payload.package_path),
        restore_path=Path(payload.restore_path) if payload.restore_path else None,
        allow_overwrite=payload.allow_overwrite,
    )


@router.post("/exports")
def create_export(payload: ExportCreateRequest, request: Request) -> dict[str, Any]:
    return BackupTransferService(get_settings(request)).export_data_package(
        Path(payload.export_dir) if payload.export_dir else None,
        tables=payload.tables,
        redacted=payload.redacted,
        reason=payload.reason,
    )


@router.post("/imports")
def import_export(payload: ImportRequest, request: Request) -> dict[str, Any]:
    return BackupTransferService(get_settings(request)).import_data_package(Path(payload.package_path), require_empty=payload.require_empty)


@router.post("/migration-drill")
def migration_drill(payload: DrillRequest, request: Request) -> dict[str, Any]:
    return BackupTransferService(get_settings(request)).run_migration_drill(Path(payload.drill_dir) if payload.drill_dir else None)
