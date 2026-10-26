"""PERM-01 authorization and execution bridge for backup/import side effects.

The generic Pending kernel authorizes the exact request and freezes its payload.
The actual file/database side effect runs only after the Pending action is applied,
outside the Pending SQLite transaction, then receives a second execution review.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.backup_transfer_service import BackupTransferService
from private_ai_terminal.services.pending_change_service import _canonical_hash

_ALLOWED_OPERATIONS = {
    "backup_transfer.backup_create",
    "backup_transfer.export_create",
    "backup_transfer.restore_apply",
    "backup_transfer.import_apply",
    "backup_transfer.migration_drill",
}


class BackupTransferPermissionService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._transfer = BackupTransferService(settings)

    def preflight_request(self, *, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
        if operation not in _ALLOWED_OPERATIONS:
            raise AppError("PTA-BACKUP-PERM-1000", "Unsupported backup-transfer operation.", 400)
        normalized: dict[str, Any] = {"operation": operation}
        if operation == "backup_transfer.backup_create":
            normalized.update(
                backup_dir=self._normalize_optional_path(payload.get("backup_dir")),
                reason=str(payload.get("reason") or "manual consistent backup"),
            )
        elif operation == "backup_transfer.export_create":
            redacted = bool(payload.get("redacted", True))
            if not redacted:
                raise AppError("PTA-EXPORT-0403", "Portable data export must remain redacted.", 403)
            tables = payload.get("tables")
            if tables is not None and not isinstance(tables, list):
                raise AppError("PTA-EXPORT-1000", "tables must be a list.", 400)
            normalized.update(
                export_dir=self._normalize_optional_path(payload.get("export_dir")),
                tables=[str(value) for value in tables] if tables is not None else None,
                redacted=True,
                reason=str(payload.get("reason") or "manual data export"),
            )
        elif operation == "backup_transfer.migration_drill":
            normalized.update(drill_dir=self._normalize_optional_path(payload.get("drill_dir")))
        elif operation in {"backup_transfer.restore_apply", "backup_transfer.import_apply"}:
            package_path = self._normalize_required_path(payload.get("package_path"), field="package_path")
            validation = self._transfer.validate_package(Path(package_path), record=False)
            normalized.update(
                package_path=package_path,
                package_manifest_hash=str(validation["manifest_hash"]),
                package_kind=str(validation["manifest"]["package_kind"]),
            )
            if operation == "backup_transfer.restore_apply":
                if normalized["package_kind"] != "consistent_backup":
                    raise AppError("PTA-BACKUP-0400", "Only consistent_backup packages can be restored.", 400)
                restore_path = self._normalize_required_path(payload.get("restore_path"), field="restore_path")
                if Path(restore_path).resolve() == self._settings.database_path.resolve():
                    raise AppError(
                        "PTA-BACKUP-OFFLINE-0409",
                        "Restoring over the live application database is an offline OPS operation and is disabled in the online API.",
                        409,
                    )
                normalized.update(
                    restore_path=restore_path,
                    allow_overwrite=bool(payload.get("allow_overwrite", False)),
                )
            else:
                if normalized["package_kind"] != "data_export":
                    raise AppError("PTA-IMPORT-0400", "Only data_export packages can be imported.", 400)
                normalized.update(require_empty=bool(payload.get("require_empty", False)))
        return normalized

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        action_type = str(item.get("action_type") or "")
        if action_type != "backup_transfer.authorize":
            raise AppError("PTA-PENDING-APPLIER-1000", f"Unsupported backup transfer action: {action_type}", 400)
        payload = dict(item.get("apply_payload") or {})
        operation = str(payload.get("operation") or "")
        if operation not in _ALLOWED_OPERATIONS:
            raise AppError("PTA-BACKUP-PERM-1000", "Unsupported backup-transfer operation.", 400)
        assert uow.pending_external_executions is not None
        existing = uow.pending_external_executions.get_for_pending(str(pending["id"]))
        if existing is None:
            execution = uow.pending_external_executions.create_prepared(
                pending_change_id=str(pending["id"]),
                operation=operation,
                request_payload=payload,
                request_payload_hash=_canonical_hash(payload),
                metadata={"formal_write_gateway": "perm01", "requires_specialized_execution": True},
            )
        else:
            if existing["request_payload_hash"] != _canonical_hash(payload):
                raise AppError("PTA-IDEMPOTENCY-0409", "External execution payload changed after authorization.", 409)
            execution = existing
        return {
            "applied": True,
            "framework": action_type,
            "execution_authorized": True,
            "external_execution": execution,
        }

    def get_execution(self, *, pending_change_id: str, request_context: RequestContext) -> dict[str, Any]:
        if not request_context.is_root_scope:
            raise AppError("PTA-AUTH-SCOPE-0403", "Root Chat scope is required.", 403)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.pending_external_executions is not None
            pending = uow.pending_changes.get(pending_change_id)
            execution = uow.pending_external_executions.get_for_pending(pending_change_id)
            uow.commit()
        if pending is None or execution is None:
            raise AppError("PTA-BACKUP-EXEC-0404", "Authorized external execution not found.", 404)
        return {"pending_change": pending, "external_execution": execution}

    def execute_authorized(
        self,
        *,
        pending_change_id: str,
        request_context: RequestContext,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not request_context.is_root_scope:
            raise AppError("PTA-AUTH-SCOPE-0403", "Root Chat scope is required.", 403)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.pending_external_executions is not None
            assert uow.audit_logs is not None
            pending = uow.pending_changes.get(pending_change_id)
            execution = uow.pending_external_executions.get_for_pending(pending_change_id)
            if pending is None or execution is None:
                raise AppError("PTA-BACKUP-EXEC-0404", "Authorized external execution not found.", 404)
            if pending.get("scope_space_id") != "space-root":
                raise AppError("PTA-AUTH-SCOPE-0403", "Backup transfer authorization must belong to Root Chat.", 403)
            if pending.get("status") != "applied":
                raise AppError("PTA-BACKUP-EXEC-0409", "Pending authorization must be confirmed and applied first.", 409)
            if execution["status"] == "succeeded":
                uow.commit()
                return {"idempotent_replay": True, "external_execution": execution}
            if execution["status"] != "prepared" or not uow.pending_external_executions.transition_to_executing(pending_change_id):
                raise AppError("PTA-BACKUP-EXEC-0409", "External execution is already running or cannot be retried.", 409)
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="backup_transfer.external_execute",
                event_name="backup_transfer.external_execution.started.v1",
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                target_type="pending_external_executions",
                target_id=str(execution["id"]),
                scope_space_id="space-root",
                risk_level="yellow",
                decision="confirm",
                privacy_level="redacted_snapshot",
                status="pending",
                reason="Executing an exact backup-transfer payload authorized through PERM-01.",
                user_confirmed=True,
                request_id=request_id,
                input_data={"operation": execution["operation"], "request_payload_hash": execution["request_payload_hash"]},
            )
            uow.commit()

        try:
            result = self._execute_operation(str(execution["operation"]), dict(execution["request_payload"]))
        except Exception as exc:
            code = exc.code if isinstance(exc, AppError) else "PTA-BACKUP-EXEC-0500"
            message = exc.public_message if isinstance(exc, AppError) else str(exc)
            failure_snapshot = {"operation": execution["operation"], "status": "failed", "error_code": code}
            failure_hash = _canonical_hash(failure_snapshot)
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.pending_external_executions is not None
                assert uow.pending_execution_reviews is not None
                assert uow.pending_changes is not None
                assert uow.write_command_receipts is not None
                assert uow.audit_logs is not None
                uow.pending_external_executions.set_failed(
                    pending_change_id=pending_change_id,
                    error_code=code,
                    error_message=message,
                    result=failure_snapshot,
                    result_hash=failure_hash,
                )
                review = uow.pending_execution_reviews.create(
                    pending_change_id=pending_change_id,
                    status="failed",
                    counts={"total": 1, "approved": 1, "applied": 0, "failed": 1},
                    result_snapshot=failure_snapshot,
                    result_snapshot_hash=failure_hash,
                    reviewed_by_actor_type=request_context.actor_type,
                    reviewed_by_actor_id=request_context.actor_id,
                    metadata={"review_kind": "external_side_effect", "operation": execution["operation"]},
                )
                uow.pending_changes.set_verification(
                    pending_change_id,
                    status="failed",
                    snapshot=failure_snapshot,
                    snapshot_hash=failure_hash,
                    reviewed_by_actor_id=request_context.actor_id,
                )
                uow.pending_changes.set_status(
                    pending_change_id,
                    status="failed",
                    error_code=code,
                    error_message=message,
                )
                uow.write_command_receipts.update_status(
                    pending_change_id=pending_change_id,
                    status="failed",
                    response=failure_snapshot,
                    response_hash=failure_hash,
                )
                uow.audit_logs.insert_event(
                    log_type="permission_log",
                    action_type="backup_transfer.external_execute",
                    event_name="backup_transfer.external_execution.failed.v1",
                    actor_type=request_context.actor_type,
                    actor_id=request_context.actor_id,
                    target_type="pending_external_executions",
                    target_id=str(execution["id"]),
                    scope_space_id="space-root",
                    risk_level="yellow",
                    decision="confirm",
                    privacy_level="redacted_snapshot",
                    status="failure",
                    reason="Authorized backup-transfer execution failed.",
                    user_confirmed=True,
                    request_id=request_id,
                    error_code=code,
                    error_message=message,
                    output_data={"review_id": review["id"], "result_hash": failure_hash},
                )
                uow.commit()
            if isinstance(exc, AppError):
                raise
            raise AppError(code, "Authorized backup-transfer execution failed.", 500, details={"error": message}) from exc

        result_snapshot = {
            "operation": execution["operation"],
            "status": "succeeded",
            "result": result,
        }
        result_hash = _canonical_hash(result_snapshot)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_external_executions is not None
            assert uow.pending_execution_reviews is not None
            assert uow.pending_changes is not None
            assert uow.write_command_receipts is not None
            assert uow.audit_logs is not None
            uow.pending_external_executions.set_succeeded(
                pending_change_id=pending_change_id,
                result=result_snapshot,
                result_hash=result_hash,
            )
            review = uow.pending_execution_reviews.create(
                pending_change_id=pending_change_id,
                status="passed",
                counts={"total": 1, "approved": 1, "applied": 1},
                result_snapshot=result_snapshot,
                result_snapshot_hash=result_hash,
                reviewed_by_actor_type=request_context.actor_type,
                reviewed_by_actor_id=request_context.actor_id,
                metadata={"review_kind": "external_side_effect", "operation": execution["operation"]},
            )
            uow.pending_changes.set_verification(
                pending_change_id,
                status="passed",
                snapshot=result_snapshot,
                snapshot_hash=result_hash,
                reviewed_by_actor_id=request_context.actor_id,
            )
            uow.write_command_receipts.update_status(
                pending_change_id=pending_change_id,
                status="applied",
                response=result_snapshot,
                response_hash=result_hash,
            )
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="backup_transfer.external_execute",
                event_name="backup_transfer.external_execution.succeeded.v1",
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                target_type="pending_external_executions",
                target_id=str(execution["id"]),
                scope_space_id="space-root",
                risk_level="yellow",
                decision="confirm",
                privacy_level="redacted_snapshot",
                status="success",
                reason="Authorized backup-transfer execution completed and was reviewed.",
                user_confirmed=True,
                request_id=request_id,
                output_data={"review_id": review["id"], "result_hash": result_hash},
            )
            updated = uow.pending_external_executions.get_for_pending(pending_change_id)
            uow.commit()
        return {"idempotent_replay": False, "external_execution": updated, "execution_review": review}

    def _execute_operation(self, operation: str, payload: dict[str, Any]) -> dict[str, Any]:
        if operation == "backup_transfer.backup_create":
            return self._transfer.create_consistent_backup(
                Path(payload["backup_dir"]) if payload.get("backup_dir") else None,
                reason=str(payload.get("reason") or "manual consistent backup"),
            )
        if operation == "backup_transfer.export_create":
            return self._transfer.export_data_package(
                Path(payload["export_dir"]) if payload.get("export_dir") else None,
                tables=payload.get("tables"),
                redacted=True,
                reason=str(payload.get("reason") or "manual data export"),
            )
        if operation == "backup_transfer.restore_apply":
            return self._transfer.restore_backup_package(
                Path(str(payload["package_path"])),
                restore_path=Path(str(payload["restore_path"])),
                allow_overwrite=bool(payload.get("allow_overwrite", False)),
            )
        if operation == "backup_transfer.import_apply":
            return self._transfer.import_data_package(
                Path(str(payload["package_path"])),
                require_empty=bool(payload.get("require_empty", False)),
            )
        if operation == "backup_transfer.migration_drill":
            return self._transfer.run_migration_drill(
                Path(payload["drill_dir"]) if payload.get("drill_dir") else None,
            )
        raise AppError("PTA-BACKUP-PERM-1000", "Unsupported backup-transfer operation.", 400)

    @staticmethod
    def _normalize_optional_path(value: Any) -> str | None:
        if value in {None, ""}:
            return None
        return str(Path(str(value)).expanduser().resolve())

    @staticmethod
    def _normalize_required_path(value: Any, *, field: str) -> str:
        if value in {None, ""}:
            raise AppError("PTA-BACKUP-PERM-1001", f"{field} is required.", 400)
        return str(Path(str(value)).expanduser().resolve())
