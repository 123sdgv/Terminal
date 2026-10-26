"""M31 controlled CLI session, run, event, and change-set service."""

from __future__ import annotations

from pathlib import Path
import hashlib
import json
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.contracts import (
    CliOrchestratorAction,
    CliOrchestratorRequest,
    CliRunMode,
    CliRunRequest,
    CliRuntimeKind,
)
from private_ai_terminal.cli.runtime_registry import GLOBAL_CLI_RUNTIME_REGISTRY
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.capability_runtime_bridge_service import CapabilityRuntimeBridgeService
from private_ai_terminal.services.request_scope_service import RequestScopeService
from private_ai_terminal.services.cli_runtime_readiness_service import CliRuntimeReadinessService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.tui_capability_manifest_service import TuiCapabilityManifestService


_CLI_ALLOWED_OPERATIONS = {
    "workspace.list",
    "workspace.read",
    "workspace.patch_propose",
}
_CLI_PROTECTED_PATHS = {".env", ".git", ".venv", "auth.json", "data", "secure_store"}
_CLI_RESERVED_MANIFEST_KEYS = {
    "workspace_root",
    "runtime_kind",
    "allowed_operations",
    "denied_paths",
    "formal_write_mode",
    "runtime_capabilities",
    "manifest_policy_version",
    "manifest_sha256",
    "tui_contract",
}
_SECRET_KEY_FRAGMENTS = ("token", "secret", "password", "api_key", "private_key", "credential")
_CLI_TRUSTED_OVERLAY_KEYS = {"manifest_policy_version", "manifest_sha256", "tui_contract"}


def _cli_recovery(
    recommended_action: str,
    *,
    retry_allowed: bool,
    doctor_check: str,
    next_endpoint: str = "/api/cli/doctor",
    next_method: str = "GET",
) -> dict[str, Any]:
    return {
        "recoverable": True,
        "retry_allowed": retry_allowed,
        "recommended_action": recommended_action,
        "doctor_check": doctor_check,
        "next_endpoint": next_endpoint,
        "next_method": next_method,
        "authority_grant": False,
    }


class CliRunService:
    """Owns the durable lifecycle around an otherwise replaceable CLI runtime."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_sessions is not None
            assert uow.cli_runs is not None
            sessions = uow.cli_sessions.list(limit=100)
            runs = uow.cli_runs.list(limit=100)
            uow.commit()
        return {
            "protocol_version": "pta.cli.v1",
            "default_runtime_kind": self._settings.cli_runtime_kind,
            "real_sidecar_enabled": self._settings.cli_allow_real_sidecar,
            "production_sidecar_enabled": self._settings.cli_sidecar_production_enabled,
            "readiness_required": True,
            "readiness_ttl_seconds": self._settings.cli_readiness_ttl_seconds,
            "explicit_command_in_production_allowed": (
                self._settings.cli_allow_explicit_sidecar_in_production
            ),
            "sessions": sessions,
            "runs": runs,
            "boundaries": {
                "core_ai_identity_owned_by_backend": True,
                "memory_owned_by_backend": True,
                "workspace_must_be_explicit": True,
                "single_use_permissions": True,
                "formal_writes_require_pending_change": True,
                "formal_write_application": "m34_hash_verified_snapshot_and_rollback",
                "partial_file_approval": True,
                "supergrok_required": False,
                "xai_account_is_system_identity": False,
                "trusted_context_receipt": "run01_space_turn_model_bound",
                "successful_result_auto_granted": False,
                "legacy_execution_context_eligible": False,
                "production_activation_requires_fresh_readiness_attestation": True,
                "readiness_report_is_authority_grant": False,
                "process_tree_cleanup": "isolated_group_with_bounded_terminate_kill",
            },
        }

    def create_session(
        self,
        *,
        workspace_root: str,
        caller_space_id: str | None = None,
        runtime_kind: str | None = None,
        capability_manifest: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
        trusted_manifest_overlay: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._reject_secret_like_keys(capability_manifest or {}, field_name="capability_manifest")
        self._reject_secret_like_keys(trusted_manifest_overlay or {}, field_name="trusted_manifest_overlay")
        self._reject_secret_like_keys(metadata or {}, field_name="metadata")
        if caller_space_id is not None and request_context is not None:
            RequestScopeService(self._settings).assert_space_access(
                request_context, caller_space_id, mutation=True
            )
        root = Path(workspace_root).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise AppError("PTA-CLI-WORKSPACE-0404", "The authorized CLI workspace does not exist.", 404)
        selected_kind = runtime_kind or self._settings.cli_runtime_kind
        try:
            kind = CliRuntimeKind(selected_kind)
        except ValueError as exc:
            raise AppError("PTA-CLI-RUNTIME-0400", "Unsupported CLI runtime kind.", 400) from exc
        readiness_report: dict[str, Any] | None = None
        if kind == CliRuntimeKind.ACP_SIDECAR:
            readiness_report = CliRuntimeReadinessService(self._settings).require_activation(
                root,
                request_id=request_id,
            )

        manifest = self._build_capability_manifest(
            root=root,
            runtime_kind=kind,
            requested=capability_manifest or {},
        )
        if kind == CliRuntimeKind.FAKE:
            runtime = GLOBAL_CLI_RUNTIME_REGISTRY.get_or_create_fake(
                database_path=self._settings.database_path,
                session_id="pending",
                workspace_root=str(root),
            )
            runtime_capabilities = runtime.capabilities()
            GLOBAL_CLI_RUNTIME_REGISTRY.drop(database_path=self._settings.database_path, session_id="pending")
        else:
            runtime_capabilities = {
                "protocol_version": "pta.cli.v1",
                "runtime_kind": "acp_sidecar",
                "transport": "wsl_stdio_or_explicit_command",
                "external_orchestrator": True,
                "provider_subscription_required": False,
                "authentication_required": False,
                "direct_model_calls": False,
                "formal_workspace_application_enabled": True,
                "formal_workspace_application_requires_explicit_review": True,
                "production_readiness_gate": "exec01_hash_bound_expiring_attestation",
                "process_tree_cleanup": "isolated_group_with_bounded_terminate_kill",
                "runtime_checkpoints": True,
            }
        manifest["runtime_capabilities"] = runtime_capabilities
        if readiness_report is not None:
            manifest["runtime_readiness"] = {
                "report_id": readiness_report["id"],
                "status": readiness_report["status"],
                "config_sha256": readiness_report["config_sha256"],
                "launch_plan_sha256": readiness_report["launch_plan_sha256"],
                "expires_at": readiness_report["expires_at"],
                "authority_grant": False,
            }
        if trusted_manifest_overlay is not None:
            unknown_overlay_keys = sorted(set(trusted_manifest_overlay) - _CLI_TRUSTED_OVERLAY_KEYS)
            if unknown_overlay_keys:
                raise AppError(
                    "PTA-TUI-MANIFEST-0500",
                    "Trusted TUI manifest overlay contains unsupported fields.",
                    500,
                    details={"unsupported_fields": unknown_overlay_keys},
                )
            manifest.update(trusted_manifest_overlay)
            TuiCapabilityManifestService().verify_session_manifest(manifest)

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_sessions is not None
            assert uow.audit_logs is not None
            session = uow.cli_sessions.create(
                workspace_root=str(root),
                runtime_kind=kind.value,
                caller_space_id=caller_space_id,
                capability_manifest=manifest,
                metadata=metadata,
                readiness_report_id=(readiness_report["id"] if readiness_report is not None else None),
            )
            uow.audit_logs.insert_event(
                log_type="tool_log",
                action_type="cli.session.create",
                event_name="cli.session.created.v1",
                actor_type="user",
                target_type="cli_sessions",
                target_id=str(session["id"]),
                scope_space_id=caller_space_id,
                risk_level="green",
                decision="allow",
                privacy_level="redacted_snapshot",
                status="success",
                reason="User created a bounded CLI runtime session.",
                request_id=request_id,
                input_data={"runtime_kind": kind.value, "workspace_root": str(root)},
                output_data={
                    "session_id": session["id"],
                    "readiness_report_id": (readiness_report["id"] if readiness_report else None),
                },
            )
            uow.commit()
        if kind == CliRuntimeKind.FAKE:
            GLOBAL_CLI_RUNTIME_REGISTRY.get_or_create_fake(
                database_path=self._settings.database_path,
                session_id=str(session["id"]),
                workspace_root=str(root),
            )
        else:
            try:
                GLOBAL_CLI_RUNTIME_REGISTRY.get_or_create_acp(
                    settings=self._settings,
                    session_id=str(session["id"]),
                    workspace_root=str(root),
                )
            except (RuntimeError, ValueError) as exc:
                with SQLiteUnitOfWork(self._settings.database_path) as uow:
                    assert uow.cli_sessions is not None
                    uow.cli_sessions.end(str(session["id"]), status="failed")
                    uow.commit()
                raise AppError(
                    "PTA-CLI-BRIDGE-0502",
                    str(exc),
                    502,
                    recovery=_cli_recovery(
                        "Run the CLI doctor, correct the local Sidecar launch problem, and create a new session.",
                        retry_allowed=True,
                        doctor_check="launch.plan",
                    ),
                ) from exc
        return {"cli_session": session}

    def list_sessions(
        self,
        *,
        caller_space_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_sessions is not None
            items = uow.cli_sessions.list(caller_space_id=caller_space_id, status=status)
            uow.commit()
        return items

    def get_session(self, session_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_sessions is not None
            assert uow.cli_runs is not None
            try:
                session = uow.cli_sessions.require(session_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-SESSION-0404", "CLI session was not found.", 404) from exc
            runs = uow.cli_runs.list(session_id=session_id)
            uow.commit()
        return {"cli_session": session, "cli_runs": runs}

    def end_session(self, session_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_sessions is not None
            assert uow.audit_logs is not None
            try:
                session = uow.cli_sessions.end(session_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-SESSION-0404", "CLI session was not found.", 404) from exc
            uow.audit_logs.insert_event(
                log_type="tool_log",
                action_type="cli.session.end",
                event_name="cli.session.ended.v1",
                actor_type="user",
                target_type="cli_sessions",
                target_id=session_id,
                scope_space_id=session.get("caller_space_id"),
                risk_level="green",
                decision="allow",
                privacy_level="redacted_snapshot",
                status="success",
                request_id=request_id,
            )
            uow.commit()
        GLOBAL_CLI_RUNTIME_REGISTRY.drop(database_path=self._settings.database_path, session_id=session_id)
        return {"cli_session": session}

    def start_run(
        self,
        *,
        session_id: str,
        task: str,
        mode: str = "read_only",
        proposed_relative_path: str = "example.txt",
        metadata: dict[str, Any] | None = None,
        action: str | None = None,
        relative_path: str | None = None,
        unified_diff: str | None = None,
        max_entries: int | None = None,
        max_bytes: int | None = None,
        turn_id: str | None = None,
        model_instance_id: str | None = None,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._reject_secret_like_keys(metadata or {}, field_name="metadata")
        receipt_requested = turn_id is not None or model_instance_id is not None
        if receipt_requested and not (turn_id and model_instance_id):
            raise AppError(
                "PTA-RUN01-CLI-1000",
                "turn_id and model_instance_id must be supplied together.",
                400,
            )
        session = self._require_active_session(session_id)
        TuiCapabilityManifestService().verify_session_manifest(session["capability_manifest"])
        if receipt_requested:
            if not session.get("caller_space_id"):
                raise AppError(
                    "PTA-RUN01-CLI-0403",
                    "Trusted CLI execution requires a session bound to a caller Space.",
                    403,
                )
            if request_context is None:
                raise AppError("PTA-RUN01-CLI-0401", "Trusted request context is required.", 401)
            RequestScopeService(self._settings).assert_space_access(
                request_context, str(session["caller_space_id"]), mutation=True
            )
        try:
            run_mode = CliRunMode(mode)
        except ValueError as exc:
            raise AppError("PTA-CLI-RUN-0400", "Unsupported CLI run mode.", 400) from exc
        runtime = self._require_live_runtime(session)
        orchestrator = None
        if session["runtime_kind"] == CliRuntimeKind.ACP_SIDECAR.value:
            try:
                orchestrator = self._build_orchestrator_request(
                    run_mode=run_mode,
                    action=action,
                    relative_path=relative_path or proposed_relative_path,
                    unified_diff=unified_diff,
                    max_entries=max_entries,
                    max_bytes=max_bytes,
                )
            except ValueError as exc:
                raise AppError("PTA-CLI-ORCHESTRATOR-0400", str(exc), 400) from exc

        invocation: dict[str, Any] | None = None
        if receipt_requested:
            assert turn_id is not None and model_instance_id is not None and request_context is not None
            invocation = CapabilityRuntimeBridgeService(self._settings).start(
                capability_key="cli_runtime",
                space_id=str(session["caller_space_id"]),
                turn_id=turn_id,
                model_instance_id=model_instance_id,
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                input_data={
                    "operation": "cli_runtime.execute",
                    "session_id": session_id,
                    "mode": run_mode.value,
                    "action": action or "default",
                    "task_sha256": hashlib.sha256(task.encode("utf-8")).hexdigest(),
                    "workspace_root_sha256": hashlib.sha256(
                        str(session["workspace_root"]).encode("utf-8")
                    ).hexdigest(),
                },
                metadata={"source_type": "cli_run", "session_id": session_id},
            )
        try:
            snapshot = runtime.start(
                CliRunRequest(
                    task=task,
                    workspace_root=str(session["workspace_root"]),
                    mode=run_mode,
                    proposed_relative_path=proposed_relative_path,
                    metadata={
                        **dict(metadata or {}),
                        "receipt_mode": "unified" if invocation is not None else "legacy_untrusted",
                    },
                    orchestrator=orchestrator,
                )
            )
        except ValueError as exc:
            if invocation is not None:
                CapabilityRuntimeBridgeService(self._settings).finish(
                    invocation_id=str(invocation["id"]),
                    status="failed",
                    output_data={"status": "failed", "phase": "runtime.start"},
                    error_code="PTA-CLI-RUN-0400",
                    error_message=str(exc),
                )
            raise AppError("PTA-CLI-RUN-0400", str(exc), 400) from exc
        except Exception as exc:
            if invocation is not None:
                CapabilityRuntimeBridgeService(self._settings).finish(
                    invocation_id=str(invocation["id"]),
                    status="failed",
                    output_data={"status": "failed", "phase": "runtime.start"},
                    error_code="PTA-CLI-RUNTIME-0500",
                    error_message=f"{type(exc).__name__}: {exc}",
                )
            raise
        result = self._persist_runtime_snapshot(
            session,
            snapshot,
            runtime.list_events(snapshot["id"]),
            request_id=request_id,
            capability_invocation_id=str(invocation["id"]) if invocation is not None else None,
        )
        result = self._finalize_capability_receipt(result)
        self._ensure_pending_change_for_result(session, result, request_id=request_id)
        return self.get_run(str(snapshot["id"]), sync_live=False)

    def confirm_run(
        self,
        run_id: str,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        run, session = self._require_run_and_session(run_id)
        runtime = self._require_live_runtime(session)
        try:
            snapshot = runtime.confirm(run_id, actor_id=actor_id)
        except ValueError as exc:
            raise AppError("PTA-CLI-RUN-1001", str(exc), 409) from exc
        result = self._persist_runtime_snapshot(session, snapshot, runtime.list_events(run_id), request_id=request_id)
        result = self._finalize_capability_receipt(result)
        self._ensure_pending_change_for_result(session, result, request_id=request_id)
        return self.get_run(run_id)

    def reject_run(
        self,
        run_id: str,
        *,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        _, session = self._require_run_and_session(run_id)
        runtime = self._require_live_runtime(session)
        snapshot = runtime.reject(run_id, actor_id=actor_id)
        result = self._persist_runtime_snapshot(session, snapshot, runtime.list_events(run_id), request_id=request_id)
        self._finalize_capability_receipt(result)
        return self.get_run(run_id)

    def cancel_run(self, run_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        _, session = self._require_run_and_session(run_id)
        runtime = self._require_live_runtime(session)
        snapshot = runtime.cancel(run_id)
        result = self._persist_runtime_snapshot(session, snapshot, runtime.list_events(run_id), request_id=request_id)
        self._finalize_capability_receipt(result)
        return self.get_run(run_id)

    def list_runs(self, *, session_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runs is not None
            items = uow.cli_runs.list(session_id=session_id, status=status)
            uow.commit()
        return items

    def get_run(self, run_id: str, *, sync_live: bool = True) -> dict[str, Any]:
        if sync_live:
            self._sync_live_run(run_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runs is not None
            assert uow.cli_events is not None
            assert uow.cli_change_sets is not None
            assert uow.cli_change_files is not None
            try:
                run = uow.cli_runs.require(run_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-RUN-0404", "CLI run was not found.", 404) from exc
            events = uow.cli_events.list_by_run(run_id)
            change_set = uow.cli_change_sets.get_by_run(run_id)
            change_files = uow.cli_change_files.list_by_change_set(str(change_set["id"])) if change_set else []
            uow.commit()
        return {
            "cli_run": run,
            "cli_events": events,
            "cli_change_set": change_set,
            "cli_change_files": change_files,
        }

    def list_events(self, run_id: str, *, after_sequence: int = 0) -> list[dict[str, Any]]:
        self._sync_live_run(run_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runs is not None
            assert uow.cli_events is not None
            if uow.cli_runs.get(run_id) is None:
                raise AppError("PTA-CLI-RUN-0404", "CLI run was not found.", 404)
            events = uow.cli_events.list_by_run(run_id, after_sequence=after_sequence)
            uow.commit()
        return events

    def _build_capability_manifest(
        self,
        *,
        root: Path,
        runtime_kind: CliRuntimeKind,
        requested: dict[str, Any],
    ) -> dict[str, Any]:
        requested_operations = requested.get("allowed_operations")
        if requested_operations is None:
            allowed_operations = sorted(_CLI_ALLOWED_OPERATIONS)
        elif isinstance(requested_operations, list):
            allowed_operations = sorted(
                {str(item) for item in requested_operations} & _CLI_ALLOWED_OPERATIONS
            )
        else:
            raise AppError(
                "PTA-CLI-MANIFEST-0400",
                "CLI allowed_operations must be a list when provided.",
                400,
            )

        requested_denied = requested.get("denied_paths") or []
        if not isinstance(requested_denied, list):
            raise AppError(
                "PTA-CLI-MANIFEST-0400",
                "CLI denied_paths must be a list when provided.",
                400,
            )
        denied_paths = sorted(_CLI_PROTECTED_PATHS | {str(item) for item in requested_denied})
        caller_extensions = {
            key: value
            for key, value in requested.items()
            if key not in _CLI_RESERVED_MANIFEST_KEYS
        }
        return {
            "workspace_root": str(root),
            "runtime_kind": runtime_kind.value,
            "allowed_operations": allowed_operations,
            "denied_paths": denied_paths,
            "formal_write_mode": "change_set_then_pending_change",
            "caller_extensions": caller_extensions,
        }

    def _reject_secret_like_keys(self, payload: Any, *, field_name: str) -> None:
        def visit(value: Any, path: str) -> str | None:
            if isinstance(value, dict):
                for raw_key, child in value.items():
                    key = str(raw_key)
                    normalized = key.lower().replace("-", "_")
                    if any(fragment in normalized for fragment in _SECRET_KEY_FRAGMENTS):
                        return f"{path}.{key}"
                    match = visit(child, f"{path}.{key}")
                    if match is not None:
                        return match
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    match = visit(child, f"{path}[{index}]")
                    if match is not None:
                        return match
            return None

        secret_path = visit(payload, field_name)
        if secret_path is not None:
            raise AppError(
                "PTA-CLI-SECRET-0400",
                f"Credentials must remain in the backend credential registry and cannot be passed through CLI payload fields: {secret_path}",
                400,
            )

    def _require_active_session(self, session_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_sessions is not None
            try:
                session = uow.cli_sessions.require(session_id)
            except KeyError as exc:
                raise AppError("PTA-CLI-SESSION-0404", "CLI session was not found.", 404) from exc
            uow.commit()
        if session["status"] != "active":
            raise AppError(
                "PTA-CLI-SESSION-1001",
                "CLI session is not active.",
                409,
                recovery=_cli_recovery(
                    "Create a new CLI session for the same approved workspace.",
                    retry_allowed=False,
                    doctor_check="runtime.durable_live_consistency",
                    next_endpoint="/api/cli/sessions",
                    next_method="POST",
                ),
            )
        return session

    def _require_run_and_session(self, run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runs is not None
            assert uow.cli_sessions is not None
            try:
                run = uow.cli_runs.require(run_id)
                session = uow.cli_sessions.require(str(run["session_id"]))
            except KeyError as exc:
                raise AppError("PTA-CLI-RUN-0404", "CLI run or session was not found.", 404) from exc
            uow.commit()
        return run, session

    def _require_live_runtime(self, session: dict[str, Any]) -> Any:
        runtime = GLOBAL_CLI_RUNTIME_REGISTRY.get(
            database_path=self._settings.database_path,
            session_id=str(session["id"]),
        )
        if runtime is None:
            raise AppError(
                "PTA-CLI-RUNTIME-1002",
                "The live CLI runtime handle is unavailable after a backend restart; create a new session.",
                409,
                recovery={
                    "recoverable": True,
                    "retry_allowed": False,
                    "recommended_action": "Create a new CLI session for the same approved workspace.",
                    "doctor_check": "runtime.durable_live_consistency",
                    "next_endpoint": "/api/cli/doctor",
                    "next_method": "GET",
                    "authority_grant": False,
                },
            )
        return runtime

    def _sync_live_run(self, run_id: str) -> None:
        try:
            run, session = self._require_run_and_session(run_id)
        except AppError:
            return
        runtime = GLOBAL_CLI_RUNTIME_REGISTRY.get(
            database_path=self._settings.database_path,
            session_id=str(session["id"]),
        )
        if runtime is None:
            return
        try:
            snapshot = runtime.get_run(run_id)
            events = runtime.list_events(run_id)
        except KeyError:
            return
        result = self._persist_runtime_snapshot(session, snapshot, events, request_id=None)
        result = self._finalize_capability_receipt(result)
        self._ensure_pending_change_for_result(session, result, request_id=None)

    def _build_orchestrator_request(
        self,
        *,
        run_mode: CliRunMode,
        action: str | None,
        relative_path: str,
        unified_diff: str | None,
        max_entries: int | None,
        max_bytes: int | None,
    ) -> CliOrchestratorRequest:
        selected = action
        if selected is None:
            selected = (
                CliOrchestratorAction.LONG_RUNNING.value
                if run_mode == CliRunMode.LONG_RUNNING
                else CliOrchestratorAction.PROPOSE_PATCH.value
                if run_mode == CliRunMode.PROPOSE_CHANGE
                else CliOrchestratorAction.DESCRIBE.value
            )
        try:
            action_kind = CliOrchestratorAction(selected)
        except ValueError as exc:
            raise ValueError("Unsupported external-orchestrator action.") from exc
        return CliOrchestratorRequest(
            action=action_kind,
            relative_path=(
                relative_path
                if action_kind in {CliOrchestratorAction.READ_FILE, CliOrchestratorAction.PROPOSE_PATCH}
                else None
            ),
            unified_diff=unified_diff if action_kind == CliOrchestratorAction.PROPOSE_PATCH else None,
            max_entries=max_entries if action_kind == CliOrchestratorAction.LIST_WORKSPACE else None,
            max_bytes=max_bytes if action_kind == CliOrchestratorAction.READ_FILE else None,
        )

    def _persist_runtime_snapshot(
        self,
        session: dict[str, Any],
        snapshot: dict[str, Any],
        events: list[dict[str, Any]],
        *,
        request_id: str | None,
        capability_invocation_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_runs is not None
            assert uow.cli_events is not None
            assert uow.cli_change_sets is not None
            assert uow.cli_change_files is not None
            assert uow.audit_logs is not None
            existing = uow.cli_runs.get(str(snapshot["id"]))
            request = snapshot.get("request") or {}
            if existing is None:
                run = uow.cli_runs.create(
                    run_id=str(snapshot["id"]),
                    session_id=str(session["id"]),
                    task=str(request.get("task") or "CLI task"),
                    mode=str(request.get("mode") or "read_only"),
                    runtime_kind=str(snapshot.get("runtime_kind") or session["runtime_kind"]),
                    status=str(snapshot.get("status") or "created"),
                    proposed_relative_path=str(request.get("proposed_relative_path") or "example.txt"),
                    capability_invocation_id=capability_invocation_id,
                    metadata=request.get("metadata") or {},
                )
            else:
                run = existing
            existing_events = uow.cli_events.list_by_run(str(snapshot["id"]), limit=5000)
            last_sequence = existing_events[-1]["sequence"] if existing_events else 0
            for event in events:
                sequence = int(event["sequence"])
                if sequence <= last_sequence:
                    continue
                uow.cli_events.append(
                    run_id=str(snapshot["id"]),
                    sequence=sequence,
                    protocol_version=str(event["protocol_version"]),
                    event_type=str(event["event_type"]),
                    payload=event.get("payload") or {},
                )

            change_set_data = snapshot.get("change_set")
            change_set_id: str | None = None
            if change_set_data:
                change_set_id = str(change_set_data["id"])
                if uow.cli_change_sets.get(change_set_id) is None:
                    meta = change_set_data.get("metadata") or {}
                    uow.cli_change_sets.create(
                        change_set_id=change_set_id,
                        run_id=str(snapshot["id"]),
                        status=str(change_set_data.get("status") or "proposed"),
                        unified_diff=str(change_set_data.get("unified_diff") or ""),
                        requires_backend_review=bool(meta.get("requires_backend_review", True)),
                        applied_to_workspace=bool(meta.get("applied_to_workspace", False)),
                        formal_target_modified=bool(meta.get("formal_target_modified", False)),
                        metadata=meta,
                    )
                    for item in change_set_data.get("files") or []:
                        uow.cli_change_files.create(
                            change_set_id=change_set_id,
                            relative_path=str(item["relative_path"]),
                            operation=str(item["operation"]),
                            before_sha256=item.get("before_sha256"),
                            after_sha256=item.get("after_sha256"),
                            unified_diff=str(item.get("unified_diff") or ""),
                        )

            run = uow.cli_runs.update_snapshot(
                str(snapshot["id"]),
                status=str(snapshot.get("status") or run["status"]),
                stop_reason=snapshot.get("stop_reason"),
                permission_decision=snapshot.get("permission_decision"),
                final_text=str(snapshot.get("final_text") or ""),
                error_code=snapshot.get("error_code"),
                error_message=snapshot.get("error_message"),
                provider_session_id=snapshot.get("provider_session_id"),
                change_set_id=change_set_id,
            )
            uow.audit_logs.insert_event(
                log_type="tool_log",
                action_type="cli.run.sync",
                event_name="cli.run.snapshot.persisted.v1",
                actor_type="cli_runtime",
                target_type="cli_runs",
                target_id=str(snapshot["id"]),
                scope_space_id=session.get("caller_space_id"),
                risk_level="yellow" if change_set_id else "green",
                decision="confirm" if change_set_id else "allow",
                privacy_level="redacted_snapshot",
                status=(
                    "pending"
                    if str(snapshot.get("status")) in {"created", "starting", "running", "awaiting_confirmation"}
                    else "failure"
                    if str(snapshot.get("status")) == "failed"
                    else "blocked"
                    if str(snapshot.get("status")) == "cancelled"
                    else "success"
                ),
                request_id=request_id,
                output_data={
                    "run_id": snapshot["id"],
                    "status": snapshot.get("status"),
                    "event_count": len(events),
                    "change_set_id": change_set_id,
                },
            )
            uow.commit()
        return {"run": run, "change_set_id": change_set_id}

    def _finalize_capability_receipt(self, result: dict[str, Any]) -> dict[str, Any]:
        run = result["run"]
        invocation_id = run.get("capability_invocation_id")
        status = str(run.get("status") or "")
        if not invocation_id or status not in {"completed", "cancelled", "failed"}:
            return result
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_events is not None
            assert uow.cli_change_sets is not None
            assert uow.cli_change_files is not None
            events = uow.cli_events.list_by_run(str(run["id"]), limit=5000)
            change_set = uow.cli_change_sets.get_by_run(str(run["id"]))
            change_files = (
                uow.cli_change_files.list_by_change_set(str(change_set["id"]))
                if change_set is not None
                else []
            )
            uow.commit()
        event_counts: dict[str, int] = {}
        for event in events:
            key = str(event.get("event_type") or "unknown")
            event_counts[key] = event_counts.get(key, 0) + 1
        bridge_status = "succeeded" if status == "completed" else ("cancelled" if status == "cancelled" else "failed")
        context_text = None
        context = None
        if bridge_status == "succeeded":
            diff = str(change_set.get("unified_diff") or "") if change_set else ""
            if len(diff) > 65_536:
                diff = diff[:65_536] + "\n[diff truncated by trusted runtime bridge]"
            file_summary = ", ".join(str(item.get("relative_path")) for item in change_files[:20]) or "none"
            context_text = (
                "CLI runtime result:\n"
                f"Run ID: {run['id']}\n"
                f"Mode: {run['mode']}; status={run['status']}; stop_reason={run.get('stop_reason')}\n"
                f"Result: {run.get('final_text') or 'No final text.'}\n"
                f"Change Set: {change_set.get('id') if change_set else 'none'}; files={file_summary}\n"
                f"Event summary: {json.dumps(event_counts, ensure_ascii=False, sort_keys=True)}\n"
                f"Diff proposal (not an authority grant):\n{diff or '[none]'}\n"
                "Boundary: this is a frozen result from a succeeded, explicitly selected CLI Runtime "
                "capability invocation. It does not grant file, shell, network, memory, Notebook, Room, "
                "Project, or operating-system permissions."
            )
            context = {
                "run_id": run["id"],
                "session_id": run["session_id"],
                "mode": run["mode"],
                "status": run["status"],
                "stop_reason": run.get("stop_reason"),
                "event_counts": event_counts,
                "change_set_id": change_set.get("id") if change_set else None,
                "change_files": [
                    {
                        "id": item["id"],
                        "relative_path": item["relative_path"],
                        "operation": item["operation"],
                        "before_sha256": item.get("before_sha256"),
                        "after_sha256": item.get("after_sha256"),
                    }
                    for item in change_files
                ],
            }
        bundle = CapabilityRuntimeBridgeService(self._settings).finish(
            invocation_id=str(invocation_id),
            status=bridge_status,
            output_data={
                "status": status,
                "stop_reason": run.get("stop_reason"),
                "event_count": len(events),
                "change_file_count": len(change_files),
                "has_change_set": change_set is not None,
            },
            error_code=run.get("error_code") if bridge_status == "failed" else None,
            error_message=run.get("error_message") if bridge_status == "failed" else None,
            source_type="cli_run" if bridge_status == "succeeded" else None,
            source_id=str(run["id"]) if bridge_status == "succeeded" else None,
            source_version_id=str(run.get("finished_at") or run.get("updated_at") or "completed"),
            context_text=context_text,
            context=context,
            metadata={
                "adapter": "CliRunService",
                "runtime_kind": run.get("runtime_kind"),
                "formal_target_modified": bool(change_set and change_set.get("formal_target_modified")),
            },
        )
        frozen = bundle.get("capability_context_result")
        if frozen is not None and run.get("capability_context_result_id") != frozen["id"]:
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.cli_runs is not None
                run = uow.cli_runs.link_context_result(str(run["id"]), str(frozen["id"]))
                uow.commit()
            result = {**result, "run": run}
        return result

    def _ensure_pending_change_for_result(
        self,
        session: dict[str, Any],
        result: dict[str, Any],
        *,
        request_id: str | None,
    ) -> None:
        change_set_id = result.get("change_set_id")
        if not change_set_id:
            return
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_change_sets is not None
            existing = uow.cli_change_sets.require(str(change_set_id))
            uow.commit()
        if existing.get("pending_change_id"):
            return
        proposed = PendingChangeService(self._settings).propose_change(
            change_type="cli_change_set",
            target_type="cli_change_sets",
            operation="apply_change",
            target_id=str(change_set_id),
            scope_space_id=session.get("caller_space_id"),
            actor_type="cli_runtime",
            runtime_role="cli_sidecar",
            idempotency_key=f"cli-change-set:{change_set_id}",
            before={"formal_target_modified": False},
            proposed_after={"change_set_id": change_set_id, "status": "approved_for_apply"},
            apply_payload={
                "kind": "cli_change_set",
                "change_set_id": change_set_id,
                "application_implemented": True,
                "application_framework": "cli_change_set.m34",
            },
            metadata={
                "workspace_root": session["workspace_root"],
                "requires_hash_revalidation": True,
                "phase": "m34_review_snapshot_apply",
                "partial_file_approval_supported": True,
            },
            request_id=request_id,
        )
        pending_id = str(proposed["pending_change"]["id"])
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_change_sets is not None
            uow.cli_change_sets.link_pending_change(str(change_set_id), pending_id)
            uow.commit()
