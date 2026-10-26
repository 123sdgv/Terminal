"""M20 backup/export/import routes protected by the PERM-01 write gateway."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import require_root_scope
from private_ai_terminal.services.backup_transfer_permission_service import BackupTransferPermissionService
from private_ai_terminal.services.backup_transfer_service import BackupTransferService
from private_ai_terminal.services.pending_change_service import PendingChangeService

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


def _propose_external_execution(
    *,
    operation: str,
    raw_payload: dict[str, Any],
    request: Request,
    idempotency_key: str,
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    apply_payload = BackupTransferPermissionService(settings).preflight_request(
        operation=operation,
        payload=raw_payload,
    )
    return PendingChangeService(settings).propose_change(
        change_type=operation,
        target_type="backup_transfer",
        target_id=None,
        operation=operation,
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "backup-transfer-execution",
            "action_type": "backup_transfer.authorize",
            "target_type": "backup_transfer",
            "target_id": None,
            "is_required": True,
            "before": {},
            "proposed_after": {
                "operation": operation,
                "request_payload_hash": __import__(
                    "private_ai_terminal.services.pending_change_service",
                    fromlist=["_canonical_hash"],
                )._canonical_hash(apply_payload),
                "requires_specialized_execution": True,
            },
            "apply_payload": apply_payload,
            "metadata": {"source_api": "backup_transfer", "execution_phase": "authorize"},
        }],
        metadata={
            "formal_write_gateway": "perm01",
            "external_side_effect_runs_after_authorization": True,
            "live_database_restore_disabled": True,
        },
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.post("/backups")
def create_consistent_backup(
    payload: BackupCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_external_execution(
        operation="backup_transfer.backup_create",
        raw_payload=payload.model_dump(),
        request=request,
        idempotency_key=idempotency_key,
    )


@router.post("/validate")
def validate_package(payload: PackagePathRequest, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    return BackupTransferService(get_settings(request)).validate_package(Path(payload.package_path))


@router.post("/restore")
def restore_package(
    payload: RestoreRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_external_execution(
        operation="backup_transfer.restore_apply",
        raw_payload=payload.model_dump(),
        request=request,
        idempotency_key=idempotency_key,
    )


@router.post("/exports")
def create_export(
    payload: ExportCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_external_execution(
        operation="backup_transfer.export_create",
        raw_payload=payload.model_dump(),
        request=request,
        idempotency_key=idempotency_key,
    )


@router.post("/imports")
def import_export(
    payload: ImportRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_external_execution(
        operation="backup_transfer.import_apply",
        raw_payload=payload.model_dump(),
        request=request,
        idempotency_key=idempotency_key,
    )


@router.post("/migration-drill")
def migration_drill(
    payload: DrillRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_external_execution(
        operation="backup_transfer.migration_drill",
        raw_payload=payload.model_dump(),
        request=request,
        idempotency_key=idempotency_key,
    )


@router.get("/executions/{pending_change_id}")
def get_authorized_execution(pending_change_id: str, request: Request) -> dict[str, Any]:
    context = require_root_scope(request)
    return BackupTransferPermissionService(get_settings(request)).get_execution(
        pending_change_id=pending_change_id,
        request_context=context,
    )


@router.post("/executions/{pending_change_id}")
def execute_authorized_transfer(pending_change_id: str, request: Request) -> dict[str, Any]:
    context = require_root_scope(request)
    return BackupTransferPermissionService(get_settings(request)).execute_authorized(
        pending_change_id=pending_change_id,
        request_context=context,
        request_id=str(request.state.request_id),
    )
