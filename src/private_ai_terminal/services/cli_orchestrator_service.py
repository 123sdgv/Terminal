"""M35 Chat Orchestrator boundary for controlled CLI tasks."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.contracts import CliOrchestratorAction, CliRunMode
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.capability_result_service import CapabilityResultService
from private_ai_terminal.services.cli_run_service import CliRunService
from private_ai_terminal.services.cli_reflection_preflight_service import CliReflectionPreflightService
from private_ai_terminal.services.tui_capability_manifest_service import (
    TUI_MANIFEST_POLICY_VERSION,
    TuiCapabilityManifestService,
)


_ALLOWED_TASK_CONTEXT_SOURCES = {
    "system_identity",
    "messages",
    "space_memory",
    "object_memory",
    "reference_bridge",
    "project_files",
}
_FORBIDDEN_TASK_CONTEXT_SOURCES = {
    "private_notebook",
    "public_core_memory",
    "tool_results",
    "cli_tool_results",
    "python_sandbox",
    "web_search",
    "media_assets",
    "mcp_tool_results",
    "state_digest",
    "corridor_notes",
    "compression_layer",
    "model_switch_summary",
}
_ACTION_MODE = {
    CliOrchestratorAction.DESCRIBE: CliRunMode.READ_ONLY,
    CliOrchestratorAction.LIST_WORKSPACE: CliRunMode.READ_ONLY,
    CliOrchestratorAction.READ_FILE: CliRunMode.READ_ONLY,
    CliOrchestratorAction.PROPOSE_PATCH: CliRunMode.PROPOSE_CHANGE,
    CliOrchestratorAction.LONG_RUNNING: CliRunMode.LONG_RUNNING,
}
_TERMINAL_STATUSES = {"completed", "cancelled", "failed"}


class CliOrchestratorService:
    """Creates CLI work only through Context Builder and backend-owned scope policy."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._cli = CliRunService(settings)

    def overview(self) -> dict[str, Any]:
        return {
            "milestone": "M35",
            "protocol_version": "pta.cli.v1",
            "task_contract": "pta.cli.orchestrator.v1",
            "context_source": "context_builder_record",
            "runtime_receives_context_content": False,
            "result_enters_context_automatically": False,
            "result_requires_explicit_grant": True,
            "result_receipt": "run01_unified_capability_context_result",
            "legacy_execution_context_eligible": False,
            "private_notebook_forwarding": False,
            "public_core_memory_forwarding": False,
            "tui_contract": TuiCapabilityManifestService().overview(),
            "tui_manifest_policy_version": TUI_MANIFEST_POLICY_VERSION,
            "scope_profiles": {
                "root_chat": "root_tui",
                "room": "room_tui_restricted",
                "project": "project_tui_restricted",
            },
        }

    def create_task(
        self,
        *,
        conversation_id: str,
        model_instance_id: str,
        task_summary: str,
        action: str,
        turn_id: str | None = None,
        request_context: RequestContext | None = None,
        request_id: str,
        branch_id: str | None = None,
        trigger_message_id: str | None = None,
        project_id: str | None = None,
        workspace_root: str | None = None,
        user_confirmed_workspace: bool = False,
        runtime_kind: str | None = None,
        relative_path: str | None = None,
        unified_diff: str | None = None,
        max_entries: int | None = None,
        max_bytes: int | None = None,
        requested_sources: list[str] | None = None,
        required_sources: list[str] | None = None,
        context_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        summary = self._validate_task_summary(task_summary)
        try:
            action_kind = CliOrchestratorAction(action)
        except ValueError as exc:
            raise AppError("PTA-M35-ACTION-0400", "Unsupported CLI orchestrator action.", 400) from exc
        run_mode = _ACTION_MODE[action_kind]
        requested = tuple(requested_sources or ["system_identity", "messages"])
        required = tuple(required_sources or ["system_identity", "messages"])
        self._validate_task_context_sources(requested=requested, required=required)

        resolved = self._resolve_caller_scope(
            conversation_id=conversation_id,
            model_instance_id=model_instance_id,
            branch_id=branch_id,
            trigger_message_id=trigger_message_id,
            project_id=project_id,
            workspace_root=workspace_root,
            user_confirmed_workspace=user_confirmed_workspace,
        )
        selected_runtime = runtime_kind or self._settings.cli_runtime_kind
        metadata = dict(context_metadata or {})
        metadata["project_id"] = resolved.get("project_id")
        context_result = ContextBuilderService(self._settings).build(
            ContextBuildRequest(
                request_id=request_id,
                conversation_id=conversation_id,
                branch_id=resolved["branch_id"],
                trigger_message_id=trigger_message_id,
                model_instance_id=model_instance_id,
                space_id=resolved["space_id"],
                turn_id=turn_id,
                strategy="recent_n",
                max_context_messages=int(resolved["context_limit"]),
                requested_sources=requested,
                required_sources=required,
                metadata=metadata,
            )
        )

        reflection_preflight = CliReflectionPreflightService(self._settings).evaluate(
            action=action_kind.value,
            task_summary=summary,
            space_id=resolved["space_id"],
            project_id=resolved.get("project_id"),
            relative_path=relative_path,
            request_id=request_id,
        )

        task = self._create_task_record(
            request_id=request_id,
            resolved=resolved,
            trigger_message_id=trigger_message_id,
            context_result=context_result,
            runtime_kind=selected_runtime,
            action=action_kind.value,
            mode=run_mode.value,
            task_summary=summary,
            metadata={
                "turn_id": turn_id,
                "context_sources_requested": list(requested),
                "context_sources_forwarded_to_runtime": [],
                "runtime_receives_context_content": False,
                "task_summary_forwarded": selected_runtime == "fake",
                "structured_orchestrator_envelope": True,
                "relative_path": relative_path,
                "max_entries": max_entries,
                "max_bytes": max_bytes,
                "unified_diff_sha256": self._hash_text(unified_diff or "") if unified_diff else None,
                "reflection_preflight": CliReflectionPreflightService.metadata(reflection_preflight),
            },
        )

        manifest = self._capability_manifest(
            task=task,
            action=action_kind,
            workspace_root=resolved["workspace_root"],
        )
        trusted_tui_overlay = TuiCapabilityManifestService().build_overlay(
            scope_type=resolved["scope_type"],
            workspace_root=resolved["workspace_root"],
            workspace_binding_source=resolved["workspace_binding_source"],
            action=action_kind,
            project_id=resolved.get("project_id"),
        )
        try:
            session_result = self._cli.create_session(
                workspace_root=resolved["workspace_root"],
                caller_space_id=resolved["space_id"],
                runtime_kind=selected_runtime,
                capability_manifest=manifest,
                metadata={
                    "m35_orchestrator_task_id": task["id"],
                    "conversation_id": conversation_id,
                    "project_id": resolved.get("project_id"),
                    "context_build_record_id": context_result.record_id,
                    "context_plan_hash": context_result.plan_hash,
                    "context_snapshot_hash": context_result.snapshot_hash,
                    "context_content_forwarded": False,
                },
                request_context=request_context,
                request_id=request_id,
                trusted_manifest_overlay=trusted_tui_overlay,
            )
        except Exception:
            self._link_task(str(task["id"]), status="failed", metadata={"session_create_failed": True})
            raise
        session = session_result["cli_session"]
        self._link_task(
            str(task["id"]),
            cli_session_id=str(session["id"]),
            status="running",
            metadata={
                "session_created": True,
                "tui_manifest_policy_version": trusted_tui_overlay["manifest_policy_version"],
                "tui_manifest_sha256": trusted_tui_overlay["manifest_sha256"],
            },
        )

        try:
            run_result = self._cli.start_run(
                session_id=str(session["id"]),
                task=summary,
                mode=run_mode.value,
                proposed_relative_path=relative_path or "example.txt",
                metadata={
                    "m35_orchestrator_task_id": task["id"],
                    "conversation_id": conversation_id,
                    "context_build_record_id": context_result.record_id,
                    "context_plan_hash": context_result.plan_hash,
                    "context_snapshot_hash": context_result.snapshot_hash,
                    "context_resolved_hash": context_result.resolved_context_hash,
                    "context_content_forwarded": False,
                    "source_scope_type": resolved["scope_type"],
                },
                action=action_kind.value,
                relative_path=relative_path,
                unified_diff=unified_diff,
                max_entries=max_entries,
                max_bytes=max_bytes,
                turn_id=turn_id,
                model_instance_id=model_instance_id if turn_id is not None else None,
                request_context=request_context,
                request_id=request_id,
            )
        except Exception:
            self._link_task(str(task["id"]), status="failed", metadata={"run_start_failed": True})
            try:
                self._cli.end_session(str(session["id"]), request_id=request_id)
            except Exception:
                pass
            raise

        task = self._sync_task_from_cli(str(task["id"]), run_result)
        self._audit(
            action_type="cli.orchestrator.task.create",
            event_name="cli.orchestrator.task.created.v1",
            task=task,
            request_id=request_id,
            status="success",
            risk_level="yellow" if run_mode == CliRunMode.PROPOSE_CHANGE else "green",
            decision="confirm" if run_mode == CliRunMode.PROPOSE_CHANGE else "allow",
            output_data={
                "cli_session_id": session["id"],
                "cli_run_id": task.get("cli_run_id"),
                "context_build_record_id": context_result.record_id,
                "context_forwarded": False,
            },
        )
        bundle = self.get_task(str(task["id"]), sync=True)
        bundle["reflection_preflight"] = reflection_preflight
        return bundle

    def list_tasks(
        self,
        *,
        conversation_id: str | None = None,
        caller_space_id: str | None = None,
        project_id: str | None = None,
        status: str | None = None,
        result_context_status: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_orchestrator_tasks is not None
            tasks = uow.cli_orchestrator_tasks.list(
                conversation_id=conversation_id,
                caller_space_id=caller_space_id,
                project_id=project_id,
                status=status,
                result_context_status=result_context_status,
            )
            uow.commit()
        return tasks

    def get_task(self, task_id: str, *, sync: bool = True) -> dict[str, Any]:
        task = self._require_task(task_id)
        cli_run: dict[str, Any] | None = None
        if sync and task.get("cli_run_id"):
            try:
                cli_run = self._cli.get_run(str(task["cli_run_id"]))
                task = self._sync_task_from_cli(task_id, cli_run)
            except AppError as exc:
                if exc.code != "PTA-CLI-RUNTIME-1002":
                    raise
        if cli_run is None and task.get("cli_run_id"):
            try:
                cli_run = self._cli.get_run(str(task["cli_run_id"]), sync_live=False)
            except AppError:
                cli_run = None
        return {"cli_orchestrator_task": task, "cli_runtime": cli_run}

    def confirm_task(self, task_id: str, *, actor_id: str | None, request_id: str) -> dict[str, Any]:
        task = self._require_task(task_id)
        run_id = self._require_run_id(task)
        result = self._cli.confirm_run(run_id, actor_id=actor_id, request_id=request_id)
        self._sync_task_from_cli(task_id, result)
        return self.get_task(task_id, sync=False)

    def reject_task(self, task_id: str, *, actor_id: str | None, request_id: str) -> dict[str, Any]:
        task = self._require_task(task_id)
        run_id = self._require_run_id(task)
        result = self._cli.reject_run(run_id, actor_id=actor_id, request_id=request_id)
        self._sync_task_from_cli(task_id, result)
        return self.get_task(task_id, sync=False)

    def cancel_task(self, task_id: str, *, request_id: str) -> dict[str, Any]:
        task = self._require_task(task_id)
        run_id = self._require_run_id(task)
        result = self._cli.cancel_run(run_id, request_id=request_id)
        task = self._sync_task_from_cli(task_id, result)
        self._audit(
            action_type="cli.orchestrator.task.cancel",
            event_name="cli.orchestrator.task.cancelled.v1",
            task=task,
            request_id=request_id,
            status="blocked",
            risk_level="green",
            decision="allow",
            output_data={"cli_run_id": run_id, "stop_reason": "cancelled"},
        )
        return self.get_task(task_id, sync=False)

    def grant_result_context(
        self,
        task_id: str,
        *,
        actor_id: str | None,
        request_context: RequestContext,
        confirm: bool,
        request_id: str,
    ) -> dict[str, Any]:
        if not confirm:
            raise AppError("PTA-M35-CONTEXT-GRANT-0400", "Explicit confirmation is required.", 400)
        task_bundle = self.get_task(task_id, sync=True)
        task = task_bundle["cli_orchestrator_task"]
        runtime = task_bundle.get("cli_runtime") or {}
        run = runtime.get("cli_run") or {}
        result_id = run.get("capability_context_result_id")
        if task["status"] != "completed" or not result_id:
            raise AppError(
                "PTA-M35-CONTEXT-GRANT-1001",
                "Only a completed CLI result with a trusted capability receipt can be granted.",
                409,
            )
        frozen = CapabilityResultService(self._settings).grant_context(
            str(result_id), request_context=request_context
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_orchestrator_tasks is not None
            task = uow.cli_orchestrator_tasks.set_context_grant(
                task_id,
                status="granted",
                actor_id=actor_id,
            )
            uow.commit()
        self._audit(
            action_type="cli.orchestrator.result.grant",
            event_name="cli.orchestrator.result.context_granted.v2",
            task=task,
            request_id=request_id,
            status="success",
            risk_level="yellow",
            decision="allow",
            output_data={
                "result_context_status": "granted",
                "capability_context_result_id": result_id,
                "actor_id": actor_id,
            },
        )
        return {"cli_orchestrator_task": task, "capability_context_result": frozen}

    def revoke_result_context(
        self,
        task_id: str,
        *,
        actor_id: str | None,
        request_context: RequestContext,
        request_id: str,
    ) -> dict[str, Any]:
        task_bundle = self.get_task(task_id, sync=True)
        task = task_bundle["cli_orchestrator_task"]
        runtime = task_bundle.get("cli_runtime") or {}
        run = runtime.get("cli_run") or {}
        result_id = run.get("capability_context_result_id")
        if task["result_context_status"] != "granted" or not result_id:
            raise AppError("PTA-M35-CONTEXT-GRANT-1002", "CLI result is not currently granted.", 409)
        frozen = CapabilityResultService(self._settings).revoke_context(
            str(result_id), request_context=request_context
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_orchestrator_tasks is not None
            task = uow.cli_orchestrator_tasks.set_context_grant(
                task_id,
                status="revoked",
                actor_id=actor_id,
            )
            uow.commit()
        self._audit(
            action_type="cli.orchestrator.result.revoke",
            event_name="cli.orchestrator.result.context_revoked.v2",
            task=task,
            request_id=request_id,
            status="success",
            risk_level="green",
            decision="allow",
            output_data={
                "result_context_status": "revoked",
                "capability_context_result_id": result_id,
                "actor_id": actor_id,
            },
        )
        return {"cli_orchestrator_task": task, "capability_context_result": frozen}

    def _resolve_caller_scope(
        self,
        *,
        conversation_id: str,
        model_instance_id: str,
        branch_id: str | None,
        trigger_message_id: str | None,
        project_id: str | None,
        workspace_root: str | None,
        user_confirmed_workspace: bool,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.spaces is not None
            assert uow.model_instances is not None
            assert uow.projects is not None
            assert uow.project_conversation_links is not None
            try:
                conversation = uow.conversations.require_conversation(conversation_id)
            except KeyError as exc:
                raise AppError("PTA-M35-SCOPE-0404", "Conversation was not found.", 404) from exc
            model = uow.model_instances.get(model_instance_id)
            if model is None:
                raise AppError("PTA-M35-SCOPE-0404", "Model instance was not found.", 404)
            space = uow.spaces.get(str(conversation["space_id"]))
            if space is None:
                raise AppError("PTA-M35-SCOPE-0404", "Conversation space was not found.", 404)
            selected_branch_id = branch_id or str(conversation["active_branch_id"])
            branch = uow.conversations.get_branch(selected_branch_id)
            if branch is None or str(branch["conversation_id"]) != conversation_id:
                raise AppError("PTA-M35-BRANCH-0400", "Branch does not belong to the conversation.", 400)
            if trigger_message_id:
                message = uow.conversations.get_message(trigger_message_id)
                if message is None or str(message["conversation_id"]) != conversation_id:
                    raise AppError("PTA-M35-MESSAGE-0400", "Trigger message does not belong to the conversation.", 400)
            project = None
            link = uow.project_conversation_links.get_by_conversation(conversation_id)
            if project_id is not None:
                try:
                    project = uow.projects.require(project_id)
                except KeyError as exc:
                    raise AppError("PTA-M35-PROJECT-0404", "Project was not found.", 404) from exc
                if link is None or str(link["project_id"]) != project_id:
                    raise AppError("PTA-M35-PROJECT-0403", "Conversation is not linked to the requested project.", 403)
            elif link is not None:
                project_id = str(link["project_id"])
                project = uow.projects.require(project_id)
            uow.commit()

        if str(model.get("system_identity_type")) != "core_ai" or not model.get("core_ai_binding"):
            raise AppError(
                "PTA-M35-IDENTITY-0403",
                "Only an explicitly bound Core AI may create a CLI orchestrator task.",
                403,
            )
        if model.get("owner_space_id") not in {None, str(conversation["space_id"])}:
            raise AppError("PTA-M35-IDENTITY-0403", "Model instance is bound to another space.", 403)

        if project is not None:
            bound_root = self._workspace_from_project(project)
            selected_root = self._require_bound_workspace(
                requested=workspace_root,
                bound=bound_root,
                code="PTA-M35-PROJECT-WORKSPACE-0403",
                message="Project CLI workspace is not configured or does not match the request.",
            )
            scope_type = "project"
            binding_source = "project_binding"
            context_limit = int(project.get("default_context_limit") or space.get("default_context_limit") or 40)
        elif str(space.get("space_type")) == "app_room":
            bound_root = str((space.get("metadata_json") or {}).get("cli_workspace_root") or "")
            selected_root = self._require_bound_workspace(
                requested=workspace_root,
                bound=bound_root,
                code="PTA-M35-ROOM-WORKSPACE-0403",
                message="Room CLI workspace is not configured or does not match the request.",
            )
            scope_type = "room"
            binding_source = "room_binding"
            context_limit = int(space.get("default_context_limit") or 40)
        elif str(space.get("space_type")) in {"root", "core_ai_mainline"}:
            if not user_confirmed_workspace:
                raise AppError(
                    "PTA-M35-ROOT-WORKSPACE-0403",
                    "Root Chat CLI workspace requires explicit user confirmation.",
                    403,
                )
            selected_root = self._normalize_workspace(workspace_root)
            scope_type = "root_chat"
            binding_source = "user_confirmed"
            context_limit = int(space.get("default_context_limit") or 40)
        else:
            raise AppError(
                "PTA-M35-SCOPE-0403",
                "This Space type cannot create a CLI task in M35.",
                403,
            )

        return {
            "conversation_id": conversation_id,
            "branch_id": selected_branch_id,
            "space_id": str(conversation["space_id"]),
            "space_type": str(space.get("space_type") or ""),
            "project_id": project_id,
            "scope_type": scope_type,
            "workspace_root": selected_root,
            "workspace_binding_source": binding_source,
            "context_limit": max(1, min(context_limit, 500)),
            "model_instance_id": model_instance_id,
            "core_ai_binding": str(model["core_ai_binding"]),
        }

    def _workspace_from_project(self, project: dict[str, Any]) -> str:
        tool_settings = project.get("tool_settings") or {}
        metadata = project.get("metadata") or {}
        return str(tool_settings.get("cli_workspace_root") or metadata.get("cli_workspace_root") or "")

    def _require_bound_workspace(self, *, requested: str | None, bound: str, code: str, message: str) -> str:
        if not bound:
            raise AppError(code, message, 403)
        normalized_bound = self._normalize_workspace(bound)
        if requested is not None and self._normalize_workspace(requested) != normalized_bound:
            raise AppError(code, message, 403)
        return normalized_bound

    def _normalize_workspace(self, workspace_root: str | None) -> str:
        if not workspace_root:
            raise AppError("PTA-M35-WORKSPACE-0400", "CLI workspace_root is required.", 400)
        root = Path(workspace_root).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise AppError("PTA-M35-WORKSPACE-0404", "CLI workspace_root does not exist.", 404)
        return str(root)

    def _validate_task_context_sources(self, *, requested: tuple[str, ...], required: tuple[str, ...]) -> None:
        all_sources = set(requested) | set(required)
        forbidden = sorted(all_sources & _FORBIDDEN_TASK_CONTEXT_SOURCES)
        unknown = sorted(all_sources - _ALLOWED_TASK_CONTEXT_SOURCES - _FORBIDDEN_TASK_CONTEXT_SOURCES)
        if forbidden:
            raise AppError(
                "PTA-M35-CONTEXT-0403",
                "CLI task preparation cannot include private, global, derived, or prior tool-result sources.",
                403,
                details={"denied_sources": forbidden},
            )
        if unknown:
            raise AppError(
                "PTA-M35-CONTEXT-0400",
                "Unsupported CLI task context source.",
                400,
                details={"unsupported_sources": unknown},
            )
        if not set(required).issubset(set(requested)):
            raise AppError("PTA-M35-CONTEXT-0400", "Required sources must also be requested.", 400)

    def _validate_task_summary(self, value: str) -> str:
        summary = value.strip()
        if not summary or len(summary) > 2_000:
            raise AppError("PTA-M35-TASK-0400", "task_summary must contain 1..2000 characters.", 400)
        return summary

    def _create_task_record(
        self,
        *,
        request_id: str,
        resolved: dict[str, Any],
        trigger_message_id: str | None,
        context_result: Any,
        runtime_kind: str,
        action: str,
        mode: str,
        task_summary: str,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_orchestrator_tasks is not None
            task = uow.cli_orchestrator_tasks.create(
                request_id=request_id,
                conversation_id=resolved["conversation_id"],
                branch_id=resolved["branch_id"],
                trigger_message_id=trigger_message_id,
                model_instance_id=resolved["model_instance_id"],
                core_ai_binding=resolved["core_ai_binding"],
                context_build_record_id=context_result.record_id,
                context_plan_hash=context_result.plan_hash,
                context_snapshot_hash=context_result.snapshot_hash,
                context_resolved_hash=context_result.resolved_context_hash,
                caller_space_id=resolved["space_id"],
                project_id=resolved.get("project_id"),
                scope_type=resolved["scope_type"],
                workspace_root=resolved["workspace_root"],
                workspace_binding_source=resolved["workspace_binding_source"],
                runtime_kind=runtime_kind,
                action=action,
                mode=mode,
                task_summary=task_summary,
                metadata=metadata,
            )
            uow.commit()
        return task

    def _capability_manifest(
        self,
        *,
        task: dict[str, Any],
        action: CliOrchestratorAction,
        workspace_root: str,
    ) -> dict[str, Any]:
        allowed = ["workspace.list", "workspace.read"]
        if action == CliOrchestratorAction.PROPOSE_PATCH:
            allowed.append("workspace.patch_propose")
        return {
            "m35_scope_type": task["scope_type"],
            "m35_orchestrator_task_id": task["id"],
            "authorized_paths": [workspace_root],
            "allowed_operations": allowed,
            "denied_paths": [".env", ".git", ".venv", "auth.json", "data", "secure_store"],
            "formal_write_mode": "propose_only_then_m34_review",
            "context_content_forwarded": False,
            "private_notebook_forwarded": False,
            "public_core_memory_forwarded": False,
            "other_room_content_forwarded": False,
            "result_context_requires_explicit_grant": True,
        }

    def _sync_task_from_cli(self, task_id: str, cli_result: dict[str, Any]) -> dict[str, Any]:
        run = cli_result["cli_run"]
        change_set = cli_result.get("cli_change_set")
        status = str(run["status"])
        mapped = status if status in {"awaiting_confirmation", "completed", "cancelled", "failed"} else "running"
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_orchestrator_tasks is not None
            current = uow.cli_orchestrator_tasks.require(task_id)
            if mapped == "completed" and run.get("capability_context_result_id"):
                current_result_status = str(current.get("result_context_status") or "")
                result_status = (
                    current_result_status
                    if current_result_status in {"granted", "revoked"}
                    else "available"
                )
            else:
                result_status = "blocked"
            task = uow.cli_orchestrator_tasks.update_runtime_links(
                task_id,
                cli_run_id=str(run["id"]),
                change_set_id=str(change_set["id"]) if change_set else None,
                status=mapped,
                result_context_status=result_status,
                metadata={
                    "cli_stop_reason": run.get("stop_reason"),
                    "cli_permission_decision": run.get("permission_decision"),
                    "cli_error_code": run.get("error_code"),
                    "cli_event_count": len(cli_result.get("cli_events") or []),
                },
            )
            uow.commit()
        return task

    def _link_task(self, task_id: str, **kwargs: Any) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_orchestrator_tasks is not None
            task = uow.cli_orchestrator_tasks.update_runtime_links(task_id, **kwargs)
            uow.commit()
        return task

    def _require_task(self, task_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_orchestrator_tasks is not None
            try:
                task = uow.cli_orchestrator_tasks.require(task_id)
            except KeyError as exc:
                raise AppError("PTA-M35-TASK-0404", "CLI orchestrator task was not found.", 404) from exc
            uow.commit()
        return task

    def _require_run_id(self, task: dict[str, Any]) -> str:
        run_id = task.get("cli_run_id")
        if not run_id:
            raise AppError("PTA-M35-RUN-1001", "CLI task has no runtime run.", 409)
        return str(run_id)

    def _audit(
        self,
        *,
        action_type: str,
        event_name: str,
        task: dict[str, Any],
        request_id: str,
        status: str,
        risk_level: str,
        decision: str,
        output_data: dict[str, Any],
    ) -> None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="tool_log",
                action_type=action_type,
                event_name=event_name,
                actor_type="user" if "grant" in action_type or "revoke" in action_type else "core_ai",
                target_type="cli_orchestrator_tasks",
                target_id=str(task["id"]),
                scope_space_id=str(task["caller_space_id"]),
                risk_level=risk_level,
                decision=decision,
                privacy_level="redacted_snapshot",
                status=status,
                reason="M35 CLI task remained inside Context Builder and Permission Kernel boundaries.",
                request_id=request_id,
                input_data={
                    "scope_type": task["scope_type"],
                    "action": task["action"],
                    "context_build_record_id": task["context_build_record_id"],
                    "context_content_forwarded": False,
                },
                output_data=output_data,
            )
            uow.commit()

    def _hash_text(self, value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
