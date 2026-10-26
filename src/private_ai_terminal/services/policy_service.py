"""M07 backend policy decision service."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.redaction_service import RedactionService

CORE_IDENTITY = "core_ai"
NON_CORE_IDENTITIES = {"room_external_model", "compression_worker", "tool_model", "none"}
CORE_AI_TYPES = {"gemini", "gpt", "claude", "grok"}
YELLOW_OPERATIONS = {
    "space.restore",
    "space.archive",
    "space.reorder",
    "space.move",
    "space.create",
    "api_key_ref.create",
    "api_key_ref.update",
    "api_key_ref.deactivate",
    "prompt.update",
    "settings.update",
    "model_instance.create",
    "model_instance.default_switch",
    "model_instance.enable",
    "model_instance.disable",
    "external_model.read_space_memory",
    "external_model.read_object_memory",
    "memory_card.activate_candidate",
    "memory_card.update",
    "memory_card.archive",
    "memory_card.promote_to_public_core_shell",
    "memory_card.mark_deprecated",
    "memory_card.mark_conflicted",
    "private_notebook.page.delete_important",
    "private_notebook.page.archive_important",
    "private_notebook.promote_to_public_core",
    "private_notebook.important_judgment",
    "reference_bridge.persist",
    "reference_bridge.create_external_allowed",
    "reference_bridge.snapshot_refresh",
    "reference_bridge.writeback_suggest",
    "document.apply_change",
    "html.apply_change",
    "task_plan.update",
    "notification.send",
    "pending_change.apply",
    "external_api_config.create",
    "provider_group.create",
    "provider_config.create",
    "provider_config.enable",
    "provider_config.disable",
    "provider_config.cache_models",
    "model_role_assignment.upsert",
    "model_role_assignment.enable",
    "model_role_assignment.disable",
    "search_config.create",
    "search_config.enable",
    "search_config.disable",
    "compression_config.create",
    "compression_config.update",
    "project.create",
    "project.update",
    "project.archive",
    "mcp_server.create",
    "mcp_config.import",
    "mcp_server.cache_tools",
    "media_config.create",
    "media_config.enable",
    "media_config.disable",
    "backup_transfer.backup_create",
    "backup_transfer.export_create",
    "backup_transfer.restore_apply",
    "backup_transfer.import_apply",
    "backup_transfer.migration_drill",
    "capability_registry.create",
    "capability_registry.update",
    "capability_binding.mount",
    "capability_binding.unmount",
    "memory_card.decay.recalculate",
    "memory.timeline_digest.create",
    "memory.timeline_digest.update",
    "memory.timeline_digest.suppress",
    "memory.future_hook.create",
    "memory.future_hook.trigger_candidate",
}
YELLOW_RESOURCES = {
    "spaces",
    "api_key_refs",
    "prompts",
    "settings",
    "model_instances",
    "public_core_memory",
    "reference_bridges",
    "external_api_configs",
    "provider_groups",
    "provider_configs",
    "model_role_assignments",
    "search_tool_configs",
    "local_compression_configs",
    "projects",
    "mcp_servers",
    "mcp_config_imports",
    "media_tool_configs",
    "backup_transfer",
    "capability_registry",
    "space_capability_bindings",
    "state_digests",
    "future_hooks",
}
RED_RESOURCES = {
    "important_file",
    "sensitive_account",
    "system_key_config",
}
COMPRESSION_FORBIDDEN_OPERATIONS = {
    "decide_risk",
    "apply_change",
    "promote_memory",
    "write_formal",
    "final_answer",
    "grant_permission",
    "public_core_memory.retrieve",
    "public_memory.retrieve",
    "memory_card.context_retrieve",
    "private_notebook.retrieve",
    "private_notebook.context_retrieve",
}
PRIVATE_NOTEBOOK_READ_OPERATIONS = {
    "read",
    "access",
    "retrieve",
    "raw_read",
    "export",
    "context_retrieve",
    "private_notebook.read",
    "private_notebook.retrieve",
    "private_notebook.context_retrieve",
}
PRIVATE_NOTEBOOK_GREEN_OPERATIONS = {
    "private_notebook.decoration.update",
    "private_notebook.page.sort",
    "private_notebook.page.fold",
    "private_notebook.block.sort",
    "private_notebook.block.fold",
}
PRIVATE_NOTEBOOK_YELLOW_OPERATIONS = {
    "private_notebook.page.delete_important",
    "private_notebook.page.archive_important",
    "private_notebook.promote_to_public_core",
    "private_notebook.important_judgment",
}

PUBLIC_CORE_READ_OPERATIONS = {
    "read",
    "access",
    "search",
    "retrieve",
    "raw_read",
    "export",
    "read_summary",
    "read_chunk",
    "read_full",
    "context_retrieve",
    "memory_card.context_retrieve",
    "memory_card.read_full",
    "public_memory.retrieve",
    "public_core_memory.retrieve",
}


class PolicyService:
    """Maps backend-known actors, resources, and operations to allow/confirm/deny."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._redaction = RedactionService()

    def decide(
        self,
        *,
        resource_type: str,
        operation: str,
        actor_type: str = "system",
        actor_id: str | None = None,
        model_instance_id: str | None = None,
        system_identity_type: str | None = None,
        core_ai_binding: str | None = None,
        runtime_role: str | None = None,
        resource_id: str | None = None,
        scope_space_id: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_identity(system_identity_type, core_ai_binding)
        result = self._classify(
            resource_type=resource_type,
            operation=operation,
            system_identity_type=system_identity_type,
            core_ai_binding=core_ai_binding,
            runtime_role=runtime_role,
            metadata=metadata or {},
        )
        safe_metadata = self._redaction.redact_snapshot(metadata, privacy_level="redacted_snapshot")
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.policy_decisions is not None
            assert uow.audit_logs is not None
            decision = uow.policy_decisions.create(
                request_id=request_id,
                actor_type=actor_type,
                actor_id=actor_id,
                model_instance_id=model_instance_id,
                system_identity_type=system_identity_type,
                core_ai_binding=core_ai_binding,
                runtime_role=runtime_role,
                resource_type=resource_type,
                resource_id=resource_id,
                operation=operation,
                scope_space_id=scope_space_id,
                risk_level=result["risk_level"],
                decision=result["decision"],
                reason=result["reason"],
                requires_confirmation=result["requires_confirmation"],
                is_red_zone=result["is_red_zone"],
                metadata=safe_metadata,
            )
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="policy.decide",
                event_name="policy.decision.created.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type=resource_type,
                target_id=resource_id,
                scope_space_id=scope_space_id,
                risk_level=result["risk_level"],
                decision=result["decision"],
                privacy_level="redacted_snapshot",
                status="blocked" if result["decision"] == "deny" else "success",
                reason=result["reason"],
                request_id=request_id,
                input_data={
                    "resource_type": resource_type,
                    "operation": operation,
                    "system_identity_type": system_identity_type,
                    "core_ai_binding": core_ai_binding,
                    "runtime_role": runtime_role,
                },
                output_data={"policy_decision_id": decision["id"], "decision": result["decision"]},
                metadata=safe_metadata,
            )
            uow.commit()
        return decision

    def _validate_identity(self, system_identity_type: str | None, core_ai_binding: str | None) -> None:
        if system_identity_type == CORE_IDENTITY and core_ai_binding not in CORE_AI_TYPES:
            raise AppError("PTA-POLICY-1001", "Core AI policy decisions require an explicit core_ai_binding.", 400)
        if system_identity_type != CORE_IDENTITY and core_ai_binding is not None:
            raise AppError("PTA-POLICY-1002", "Non-core model policy decisions cannot carry core_ai_binding.", 400)

    def _classify(
        self,
        *,
        resource_type: str,
        operation: str,
        system_identity_type: str | None,
        core_ai_binding: str | None,
        runtime_role: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._is_red_zone(resource_type, operation, system_identity_type, core_ai_binding, metadata or {}):
            return {
                "risk_level": "red",
                "decision": "deny",
                "requires_confirmation": False,
                "is_red_zone": True,
                "reason": "Backend policy denies red-zone or non-core access regardless of UI input.",
            }
        if self._is_yellow_zone(resource_type, operation, system_identity_type, runtime_role):
            return {
                "risk_level": "yellow",
                "decision": "confirm",
                "requires_confirmation": True,
                "is_red_zone": False,
                "reason": "Operation changes or exposes controlled state and requires user confirmation.",
            }
        return {
            "risk_level": "green",
            "decision": "allow",
            "requires_confirmation": False,
            "is_red_zone": False,
            "reason": f"Allowed for {core_ai_binding or system_identity_type or 'system'} within current backend policy.",
        }

    def _is_red_zone(
        self,
        resource_type: str,
        operation: str,
        system_identity_type: str | None,
        core_ai_binding: str | None,
        metadata: dict[str, Any],
    ) -> bool:
        lowered_operation = operation.lower()
        if resource_type in RED_RESOURCES and lowered_operation in {"delete", "modify", "login", "send"}:
            return True
        if resource_type == "public_core_memory" and lowered_operation in PUBLIC_CORE_READ_OPERATIONS:
            if system_identity_type != CORE_IDENTITY:
                return True
        if resource_type in {"core_ai_notebook", "private_notebook"}:
            if lowered_operation in PRIVATE_NOTEBOOK_READ_OPERATIONS:
                if system_identity_type != CORE_IDENTITY:
                    return True
                resource_core = metadata.get("resource_core_ai_type")
                if resource_core is not None and resource_core != core_ai_binding:
                    return True
            if lowered_operation in {"delete", "raw_delete", "drop"}:
                return True
        if resource_type == "reference_bridges":
            source_type = str(metadata.get("source_type") or "")
            target_type = str(metadata.get("target_type") or "")
            protected = {"public_core_memory", "public_core", "private_notebook", "core_ai_notebook"}
            if source_type in protected or target_type in protected:
                return True
            if system_identity_type == "compression_worker" and lowered_operation in {
                "reference_bridge.create",
                "reference_bridge.persist",
                "reference_bridge.read",
                "reference_bridge.expand",
                "reference_bridge.snapshot_refresh",
                "reference_bridge.writeback_suggest",
            }:
                return True
            if str(metadata.get("writeback_policy") or "") in {"auto_apply", "direct_write"}:
                return True
        if system_identity_type == "compression_worker" and lowered_operation in COMPRESSION_FORBIDDEN_OPERATIONS:
            return True
        if lowered_operation in {"external_model.assume_core_identity", "external_model.read_core_raw_history", "external_model.read_public_core_memory", "external_model.read_private_notebook"}:
            return True
        return False

    def _is_yellow_zone(
        self,
        resource_type: str,
        operation: str,
        system_identity_type: str | None,
        runtime_role: str | None,
    ) -> bool:
        lowered_operation = operation.lower()
        if resource_type == "public_core_memory" and lowered_operation in PUBLIC_CORE_READ_OPERATIONS:
            return False
        if resource_type in {"core_ai_notebook", "private_notebook"}:
            if lowered_operation in PRIVATE_NOTEBOOK_GREEN_OPERATIONS:
                return False
            if lowered_operation in PRIVATE_NOTEBOOK_YELLOW_OPERATIONS:
                return True
            return False
        if operation in YELLOW_OPERATIONS or resource_type in YELLOW_RESOURCES:
            return True
        if operation == "memory_card.read_full" and system_identity_type in NON_CORE_IDENTITIES:
            return True
        if lowered_operation.startswith(("write", "update", "apply", "archive", "delete", "send")):
            return True
        if system_identity_type in NON_CORE_IDENTITIES and runtime_role not in {None, "main_chat"}:
            if lowered_operation.startswith(("read_space", "read_object", "cross_space")):
                return True
        return False
