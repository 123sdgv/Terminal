"""M34 formal Change Set review and hash-verified workspace application."""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.unified_patch import (
    UnifiedPatchError,
    apply_single_file_unified_diff,
    sha256_bytes,
)
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.pending_change_service import PendingChangeService


_PROTECTED_PARTS = {".env", ".git", ".grok", ".private-ai", ".venv", "auth.json", "data", "secure_store"}
_TERMINAL_PENDING = {"applied", "rejected", "expired", "failed"}


class CliChangeApplicationService:
    """Backend-owned formal write boundary for CLI Change Sets.

    The sidecar can only propose a diff. This service owns selection, explicit
    confirmation, baseline hash revalidation, snapshotting, atomic writes,
    rollback, persistence, and audit records.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def get_change_set(self, change_set_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_change_sets is not None
            assert uow.cli_change_files is not None
            assert uow.cli_runs is not None
            assert uow.cli_sessions is not None
            try:
                change_set = uow.cli_change_sets.require(change_set_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-CHANGE-0404", "CLI Change Set was not found.", 404) from exc
            run = uow.cli_runs.require(str(change_set["run_id"]))
            session = uow.cli_sessions.require(str(run["session_id"]))
            files = uow.cli_change_files.list_by_change_set(change_set_id)
            uow.commit()
        preview = [self._preview_file(Path(str(session["workspace_root"])), item) for item in files]
        return {
            "cli_change_set": change_set,
            "cli_change_files": files,
            "workspace_preview": preview,
        }

    def review_change_set(
        self,
        change_set_id: str,
        *,
        approved_file_ids: list[str],
        actor_id: str | None = None,
        confirm: bool = True,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        approved = {str(item) for item in approved_file_ids}
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_change_sets is not None
            assert uow.cli_change_files is not None
            assert uow.pending_changes is not None
            assert uow.audit_logs is not None
            try:
                change_set = uow.cli_change_sets.require(change_set_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-CHANGE-0404", "CLI Change Set was not found.", 404) from exc
            pending_id = change_set.get("pending_change_id")
            if not pending_id:
                raise AppError("PTA-CLI-CHANGE-1001", "CLI Change Set is not linked to Pending Changes.", 409)
            pending = uow.pending_changes.require(str(pending_id))
            if pending["status"] in _TERMINAL_PENDING or pending["status"] == "applying":
                raise AppError("PTA-CLI-CHANGE-1002", "This Change Set can no longer be reviewed.", 409)
            files = uow.cli_change_files.list_by_change_set(change_set_id)
            known = {str(item["id"]) for item in files}
            unknown = sorted(approved - known)
            if unknown:
                raise AppError(
                    "PTA-CLI-CHANGE-0400",
                    "Approved file ids must belong to this Change Set.",
                    400,
                    details={"unknown_file_ids": unknown},
                )
            if not approved:
                raise AppError(
                    "PTA-CLI-CHANGE-0400",
                    "At least one file must be approved; reject the Change Set to approve none.",
                    400,
                )
            reviewed_at = utc_now()
            for item in files:
                file_id = str(item["id"])
                uow.cli_change_files.update_metadata(
                    file_id,
                    metadata={
                        "review_decision": "approved" if file_id in approved else "rejected",
                        "reviewed_by_actor_id": actor_id,
                        "reviewed_at": reviewed_at,
                    },
                )
            uow.cli_change_sets.update_state(
                change_set_id,
                status="proposed",
                metadata={
                    "approved_file_ids": sorted(approved),
                    "selection_complete": True,
                    "selection_frozen": False,
                    "partial_approval": len(approved) != len(files),
                },
            )
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="cli.change_set.review",
                event_name="cli.change_set.reviewed.v1",
                actor_type="user",
                actor_id=actor_id,
                target_type="cli_change_sets",
                target_id=change_set_id,
                scope_space_id=pending.get("scope_space_id"),
                risk_level="yellow",
                decision="not_applicable",
                privacy_level="redacted_snapshot",
                status="success",
                request_id=request_id,
                user_confirmed=False,
                output_data={
                    "approved_count": len(approved),
                    "rejected_count": len(files) - len(approved),
                    "partial_approval": len(approved) != len(files),
                },
            )
            uow.commit()

        confirmation = None
        if confirm:
            confirmation = PendingChangeService(self._settings).confirm_change(
                pending_change_id=str(pending_id),
                actor_type="user",
                actor_id=actor_id,
                confirmation_kind="explicit_cli_change_set_selection",
                metadata={"change_set_id": change_set_id, "approved_file_ids": sorted(approved)},
                request_id=request_id,
            )
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.cli_change_sets is not None
                assert uow.audit_logs is not None
                uow.cli_change_sets.update_state(
                    change_set_id,
                    status="approved",
                    metadata={"selection_frozen": True},
                    confirmed=True,
                )
                uow.audit_logs.insert_event(
                    log_type="permission_log",
                    action_type="cli.change_set.confirm",
                    event_name="cli.change_set.confirmed.v1",
                    actor_type="user",
                    actor_id=actor_id,
                    target_type="cli_change_sets",
                    target_id=change_set_id,
                    scope_space_id=pending.get("scope_space_id"),
                    risk_level="yellow",
                    decision="confirm",
                    privacy_level="redacted_snapshot",
                    status="success",
                    request_id=request_id,
                    user_confirmed=True,
                    output_data={"approved_file_ids": sorted(approved)},
                )
                uow.commit()
        result = self.get_change_set(change_set_id)
        result["pending_confirmation"] = confirmation
        return result

    def reject_change_set(
        self,
        change_set_id: str,
        *,
        actor_id: str | None = None,
        reason: str = "",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_change_sets is not None
            try:
                change_set = uow.cli_change_sets.require(change_set_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-CHANGE-0404", "CLI Change Set was not found.", 404) from exc
            pending_id = change_set.get("pending_change_id")
            uow.commit()
        if not pending_id:
            raise AppError("PTA-CLI-CHANGE-1001", "CLI Change Set is not linked to Pending Changes.", 409)
        pending = PendingChangeService(self._settings).reject_change(
            pending_change_id=str(pending_id),
            actor_type="user",
            actor_id=actor_id,
            reason=reason,
            request_id=request_id,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_change_sets is not None
            uow.cli_change_sets.update_state(
                change_set_id,
                status="rejected",
                metadata={"rejected_by_actor_id": actor_id, "rejection_reason": reason},
            )
            uow.commit()
        result = self.get_change_set(change_set_id)
        result["pending_rejection"] = pending
        return result

    def apply_change_set(
        self,
        change_set_id: str,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_change_sets is not None
            try:
                change_set = uow.cli_change_sets.require(change_set_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-CHANGE-0404", "CLI Change Set was not found.", 404) from exc
            pending_id = change_set.get("pending_change_id")
            uow.commit()
        if not pending_id:
            raise AppError("PTA-CLI-CHANGE-1001", "CLI Change Set is not linked to Pending Changes.", 409)
        pending = PendingChangeService(self._settings).apply_change(
            pending_change_id=str(pending_id),
            actor_type="user",
            actor_id=actor_id,
            request_id=request_id,
        )
        result = self.get_change_set(change_set_id)
        result["pending_application"] = pending
        return result

    @classmethod
    def apply_pending_change(
        cls,
        settings: Settings,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
    ) -> dict[str, Any]:
        assert uow.cli_change_sets is not None
        assert uow.cli_change_files is not None
        assert uow.cli_runs is not None
        assert uow.cli_sessions is not None
        assert uow.audit_logs is not None

        payload = pending.get("apply_payload") or {}
        change_set_id = str(payload.get("change_set_id") or pending.get("target_id") or "")
        if not change_set_id:
            raise AppError("PTA-CLI-CHANGE-1001", "Pending Change does not identify a CLI Change Set.", 409)
        try:
            change_set = uow.cli_change_sets.require(change_set_id)
        except KeyError as exc:
            raise AppError("PTA-CLI-CHANGE-0404", "CLI Change Set was not found.", 404) from exc
        if change_set["status"] == "applied":
            return {
                "applied": True,
                "idempotent_replay": True,
                "change_set_id": change_set_id,
                "snapshot": (change_set.get("metadata") or {}).get("snapshot"),
            }
        metadata = change_set.get("metadata") or {}
        if not metadata.get("selection_complete") or not metadata.get("selection_frozen"):
            raise AppError(
                "PTA-CLI-CHANGE-REVIEW-1001",
                "Change Set files must be explicitly selected and confirmed before apply.",
                409,
            )

        run = uow.cli_runs.require(str(change_set["run_id"]))
        session = uow.cli_sessions.require(str(run["session_id"]))
        workspace = Path(str(session["workspace_root"])).resolve()
        if not workspace.is_dir():
            raise AppError("PTA-CLI-WORKSPACE-0404", "Authorized CLI workspace no longer exists.", 404)
        files = uow.cli_change_files.list_by_change_set(change_set_id)
        approved = [item for item in files if (item.get("metadata") or {}).get("review_decision") == "approved"]
        unresolved = [item for item in files if (item.get("metadata") or {}).get("review_decision") not in {"approved", "rejected"}]
        if unresolved or not approved:
            raise AppError(
                "PTA-CLI-CHANGE-REVIEW-1001",
                "Change Set review is incomplete or approves no files.",
                409,
            )

        plan = [cls._build_apply_plan(workspace, item) for item in approved]
        snapshot_root = (settings.data_dir / "cli_change_snapshots" / change_set_id).resolve()
        snapshot_root.mkdir(parents=True, exist_ok=True)
        snapshot_dir = Path(tempfile.mkdtemp(prefix="apply-", dir=snapshot_root))
        journal_path = snapshot_dir / "manifest.json"
        journal: dict[str, Any] = {
            "change_set_id": change_set_id,
            "pending_change_id": pending["id"],
            "workspace_root": str(workspace),
            "created_at": utc_now(),
            "status": "prepared",
            "files": [],
        }
        for entry in plan:
            snap_rel = Path("before") / entry["relative_path"]
            snap_path = snapshot_dir / snap_rel
            if entry["before_bytes"] is not None:
                snap_path.parent.mkdir(parents=True, exist_ok=True)
                snap_path.write_bytes(entry["before_bytes"])
            journal["files"].append(
                {
                    "file_id": entry["file_id"],
                    "relative_path": entry["relative_path"],
                    "operation": entry["operation"],
                    "before_sha256": entry["before_sha256"],
                    "after_sha256": entry["after_sha256"],
                    "snapshot_relative_path": snap_rel.as_posix() if entry["before_bytes"] is not None else None,
                }
            )
        cls._write_json(journal_path, journal)

        applied: list[dict[str, Any]] = []
        try:
            for entry in plan:
                cls._apply_entry(entry)
                applied.append(entry)
                actual = entry["target"].read_bytes() if entry["target"].is_file() else None
                if sha256_bytes(actual) != entry["after_sha256"]:
                    raise AppError(
                        "PTA-CLI-CHANGE-VERIFY-1001",
                        "A workspace file failed post-write hash verification.",
                        500,
                    )
            journal["status"] = "applied"
            journal["applied_at"] = utc_now()
            cls._write_json(journal_path, journal)
        except Exception as exc:
            rollback_errors = cls._rollback(applied)
            journal["status"] = "rollback_failed" if rollback_errors else "rolled_back"
            journal["rolled_back_at"] = utc_now()
            journal["error"] = type(exc).__name__
            journal["rollback_errors"] = rollback_errors
            cls._write_json(journal_path, journal)
            if rollback_errors:
                raise AppError(
                    "PTA-CLI-CHANGE-ROLLBACK-1500",
                    "Change Set apply failed and rollback verification also failed.",
                    500,
                    details={"rollback_errors": rollback_errors},
                ) from exc
            if isinstance(exc, AppError):
                raise
            if isinstance(exc, UnifiedPatchError):
                raise AppError("PTA-CLI-CHANGE-PATCH-0400", str(exc), 409) from exc
            raise AppError("PTA-CLI-CHANGE-APPLY-1500", "Change Set apply failed and was rolled back.", 500) from exc

        for entry in plan:
            uow.cli_change_files.update_metadata(
                entry["file_id"],
                metadata={
                    "apply_status": "applied",
                    "applied_at": utc_now(),
                    "snapshot_manifest": str(journal_path),
                },
                after_sha256=entry["after_sha256"],
            )
        updated = uow.cli_change_sets.update_state(
            change_set_id,
            status="applied",
            applied_to_workspace=True,
            formal_target_modified=True,
            metadata={
                "application_implemented": True,
                "snapshot": str(snapshot_dir),
                "snapshot_manifest": str(journal_path),
                "applied_file_ids": [entry["file_id"] for entry in plan],
                "rejected_file_ids": [
                    str(item["id"])
                    for item in files
                    if (item.get("metadata") or {}).get("review_decision") == "rejected"
                ],
            },
            applied=True,
        )
        uow.audit_logs.insert_event(
            log_type="mutation_log",
            action_type="cli.change_set.apply",
            event_name="cli.change_set.applied.v1",
            actor_type="user",
            target_type="cli_change_sets",
            target_id=change_set_id,
            scope_space_id=pending.get("scope_space_id"),
            risk_level="yellow",
            decision="confirm",
            privacy_level="redacted_snapshot",
            status="success",
            user_confirmed=True,
            output_data={
                "applied_file_count": len(plan),
                "partial_approval": len(plan) != len(files),
                "snapshot_manifest": str(journal_path),
            },
        )
        return {
            "applied": True,
            "framework": "cli_change_set.m34",
            "change_set_id": change_set_id,
            "applied_file_ids": [entry["file_id"] for entry in plan],
            "rejected_file_ids": [
                str(item["id"])
                for item in files
                if (item.get("metadata") or {}).get("review_decision") == "rejected"
            ],
            "snapshot": str(snapshot_dir),
            "snapshot_manifest": str(journal_path),
            "formal_target_modified": bool(updated["formal_target_modified"]),
        }

    @classmethod
    def _build_apply_plan(cls, workspace: Path, item: dict[str, Any]) -> dict[str, Any]:
        relative = str(item["relative_path"]).replace("\\", "/")
        target = cls._resolve_target(workspace, relative)
        if target.is_file() and target.stat().st_size > 1_048_576:
            raise AppError("PTA-CLI-CHANGE-SIZE-0413", "M34 only applies text files up to 1 MiB.", 413)
        before = target.read_bytes() if target.is_file() else None
        current_hash = sha256_bytes(before)
        expected_hash = item.get("before_sha256")
        if current_hash != expected_hash:
            raise AppError(
                "PTA-CLI-CHANGE-CONFLICT-1001",
                "Workspace changed after the Change Set was proposed; refresh and propose again.",
                409,
                details={
                    "relative_path": relative,
                    "expected_before_sha256": expected_hash,
                    "current_sha256": current_hash,
                },
            )
        try:
            patch = apply_single_file_unified_diff(
                relative_path=relative,
                original_bytes=before,
                unified_diff=str(item["unified_diff"]),
            )
        except UnifiedPatchError as exc:
            raise AppError("PTA-CLI-CHANGE-PATCH-0400", str(exc), 409) from exc
        if str(item["operation"]) not in {patch.operation, "add" if patch.operation == "create" else patch.operation}:
            raise AppError("PTA-CLI-CHANGE-PATCH-0400", "Stored file operation does not match the patch.", 409)
        return {
            "file_id": str(item["id"]),
            "relative_path": relative,
            "operation": patch.operation,
            "target": target,
            "before_bytes": before,
            "after_bytes": patch.after_bytes,
            "before_sha256": patch.before_sha256,
            "after_sha256": patch.after_sha256,
        }

    @classmethod
    def _resolve_target(cls, workspace: Path, relative: str) -> Path:
        path = PurePosixPath(relative)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise AppError("PTA-CLI-PATH-0400", "Change Set path escaped the authorized workspace.", 400)
        if any(part.lower() in _PROTECTED_PARTS or part.lower().startswith(".env.") for part in path.parts):
            raise AppError("PTA-CLI-PERMISSION-0403", "Change Set targets a protected path.", 403)
        windows_reserved = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
        for part in path.parts:
            stem = part.split(".", 1)[0].lower()
            if any(char in part for char in '<>:"|?*') or part.endswith((" ", ".")) or stem in windows_reserved:
                raise AppError("PTA-CLI-PATH-0400", "Change Set contains a platform-invalid path component.", 400)
        target = (workspace / Path(*path.parts)).resolve(strict=False)
        try:
            target.relative_to(workspace)
        except ValueError as exc:
            raise AppError("PTA-CLI-PATH-0400", "Change Set path escaped the authorized workspace.", 400) from exc
        current = workspace
        for part in path.parts[:-1]:
            current = current / part
            if current.exists() and current.is_symlink():
                raise AppError("PTA-CLI-PATH-0403", "Change Set cannot traverse a symbolic link.", 403)
        if target.exists() and target.is_symlink():
            raise AppError("PTA-CLI-PATH-0403", "Change Set cannot modify a symbolic link.", 403)
        if not target.parent.is_dir():
            raise AppError("PTA-CLI-PATH-0404", "Change Set parent directory does not exist.", 404)
        return target

    @classmethod
    def _apply_entry(cls, entry: dict[str, Any]) -> None:
        target: Path = entry["target"]
        if entry["operation"] == "delete":
            if target.exists():
                target.unlink()
            return
        after: bytes = entry["after_bytes"]
        fd, temp_name = tempfile.mkstemp(prefix=".pta-change-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(after)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    @classmethod
    def _rollback(cls, applied: list[dict[str, Any]]) -> list[str]:
        errors: list[str] = []
        for entry in reversed(applied):
            target: Path = entry["target"]
            try:
                before = entry["before_bytes"]
                if before is None:
                    if target.exists():
                        target.unlink()
                else:
                    fd, temp_name = tempfile.mkstemp(prefix=".pta-rollback-", dir=target.parent)
                    try:
                        with os.fdopen(fd, "wb") as handle:
                            handle.write(before)
                            handle.flush()
                            os.fsync(handle.fileno())
                        os.replace(temp_name, target)
                    finally:
                        if os.path.exists(temp_name):
                            os.unlink(temp_name)
                actual = target.read_bytes() if target.is_file() else None
                if sha256_bytes(actual) != entry["before_sha256"]:
                    errors.append(f"{entry['relative_path']}: hash verification failed")
            except Exception as exc:  # pragma: no cover - defensive recovery path
                errors.append(f"{entry['relative_path']}: {type(exc).__name__}")
        return errors

    def _preview_file(self, workspace: Path, item: dict[str, Any]) -> dict[str, Any]:
        relative = str(item["relative_path"])
        try:
            target = self._resolve_target(workspace, relative)
            current = target.read_bytes() if target.is_file() else None
            current_hash = sha256_bytes(current)
            conflict = current_hash != item.get("before_sha256")
            error = None
        except AppError as exc:
            current_hash = None
            conflict = True
            error = exc.code
        return {
            "file_id": item["id"],
            "relative_path": relative,
            "review_decision": (item.get("metadata") or {}).get("review_decision"),
            "expected_before_sha256": item.get("before_sha256"),
            "current_sha256": current_hash,
            "conflict": conflict,
            "error_code": error,
        }

    @staticmethod
    def _write_json(path: Path, value: dict[str, Any]) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
