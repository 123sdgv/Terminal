"""M04 service for explicit model instances and Core AI identity slots."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

CORE_AI_BINDINGS = {"gemini", "gpt", "claude", "grok"}
SYSTEM_IDENTITY_TYPES = {"core_ai", "room_external_model", "compression_worker", "tool_model", "none"}
RUNTIME_ROLES = {
    "main_chat",
    "creative_assistant",
    "html_code_helper",
    "document_summary",
    "chat_short_summary",
    "search_compressor",
    "title_generator",
    "tag_generator",
    "memory_candidate_generator",
    "system_organizer",
    "tool_helper",
    "none",
}
OWNER_SCOPE_TYPES = {
    "global",
    "app_room_scoped",
    "cabinet_scoped",
    "object_scoped",
    "tool_scoped",
    "one_turn_scoped",
    "none",
}
OWNER_SCOPED_TYPES = {"app_room_scoped", "cabinet_scoped", "object_scoped", "tool_scoped", "one_turn_scoped"}
COMPRESSION_ROLES = {
    "document_summary",
    "chat_short_summary",
    "search_compressor",
    "title_generator",
    "tag_generator",
    "memory_candidate_generator",
    "system_organizer",
}


class ModelInstanceService:
    """Coordinates model registry mutations, default switching, and capability checks."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def create_model_instance(
        self,
        *,
        provider_name: str,
        upstream_model_id: str,
        user_display_name: str,
        system_identity_type: str,
        runtime_role: str,
        owner_scope_type: str,
        core_ai_binding: str | None = None,
        api_base_url: str = "",
        api_key_ref: str = "",
        owner_space_id: str | None = None,
        owner_object_id: str | None = None,
        enabled: bool = True,
        is_default_for_binding: bool = False,
        max_context_messages: int = 40,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        allowed_memory_layers: list[str] | None = None,
        allowed_object_ids: list[str] | None = None,
        allowed_tools: list[str] | None = None,
        capability_policy: dict[str, Any] | None = None,
        cost_profile: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_instance_input(
            provider_name=provider_name,
            upstream_model_id=upstream_model_id,
            user_display_name=user_display_name,
            system_identity_type=system_identity_type,
            core_ai_binding=core_ai_binding,
            runtime_role=runtime_role,
            owner_scope_type=owner_scope_type,
            owner_space_id=owner_space_id,
            owner_object_id=owner_object_id,
            enabled=enabled,
            is_default_for_binding=is_default_for_binding,
            max_context_messages=max_context_messages,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            model_instance_id = uow.model_instances.create(
                provider_name=provider_name.strip(),
                api_base_url=api_base_url.strip(),
                api_key_ref=api_key_ref.strip(),
                upstream_model_id=upstream_model_id.strip(),
                user_display_name=user_display_name.strip(),
                system_identity_type=system_identity_type,
                core_ai_binding=core_ai_binding,
                runtime_role=runtime_role,
                owner_scope_type=owner_scope_type,
                owner_space_id=owner_space_id,
                owner_object_id=owner_object_id,
                enabled=enabled,
                is_default_for_binding=False,
                max_context_messages=max_context_messages,
                max_input_tokens=max_input_tokens,
                max_output_tokens=max_output_tokens,
                allowed_memory_layers=allowed_memory_layers,
                allowed_object_ids=allowed_object_ids,
                allowed_tools=allowed_tools,
                capability_policy=capability_policy,
                cost_profile=cost_profile,
                metadata=metadata,
            )
            created = self._require_model_instance(uow, model_instance_id)
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_instance.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="model_instances",
                target_id=model_instance_id,
                risk_level="yellow" if system_identity_type == "core_ai" else "green",
                after=created,
                request_id=request_id,
            )
            if is_default_for_binding:
                assert core_ai_binding is not None
                self._switch_default_inside_uow(
                    uow,
                    model_instance_id=model_instance_id,
                    core_ai_binding=core_ai_binding,
                    actor_id=actor_id,
                    request_id=request_id,
                )
            after = self._require_model_instance(uow, model_instance_id)
            uow.commit()
        return after

    def get_model_instance(self, model_instance_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            model_instance = self._require_model_instance(uow, model_instance_id)
            uow.commit()
        return model_instance

    def list_model_instances(
        self,
        *,
        include_disabled: bool = False,
        system_identity_type: str | None = None,
        core_ai_binding: str | None = None,
        owner_scope_type: str | None = None,
        owner_space_id: str | None = None,
        owner_object_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if system_identity_type is not None and system_identity_type not in SYSTEM_IDENTITY_TYPES:
            raise AppError("PTA-MODEL-1000", "Invalid system_identity_type.", 400)
        if core_ai_binding is not None and core_ai_binding not in CORE_AI_BINDINGS:
            raise AppError("PTA-MODEL-1001", "Invalid core_ai_binding.", 400)
        if owner_scope_type is not None and owner_scope_type not in OWNER_SCOPE_TYPES:
            raise AppError("PTA-MODEL-1004", "Invalid owner_scope_type.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            rows = uow.model_instances.list_active(
                include_disabled=include_disabled,
                system_identity_type=system_identity_type,
                core_ai_binding=core_ai_binding,
                owner_scope_type=owner_scope_type,
                owner_space_id=owner_space_id,
                owner_object_id=owner_object_id,
            )
            uow.commit()
        return rows

    def set_enabled(
        self,
        *,
        model_instance_id: str,
        enabled: bool,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            before = self._require_model_instance(uow, model_instance_id)
            assert uow.model_instances is not None
            assert uow.core_ai_identities is not None
            uow.model_instances.set_enabled(model_instance_id, enabled=enabled)
            if not enabled and before["is_default_for_binding"] and before["core_ai_binding"] is not None:
                uow.core_ai_identities.set_current_model_instance(str(before["core_ai_binding"]), None)
            after = self._require_model_instance(uow, model_instance_id)
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_instance.enable" if enabled else "model_instance.disable",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="model_instances",
                target_id=model_instance_id,
                risk_level="yellow" if before["system_identity_type"] == "core_ai" else "green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def make_default_for_binding(
        self,
        *,
        model_instance_id: str,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            model_instance = self._require_model_instance(uow, model_instance_id)
            if model_instance["system_identity_type"] != "core_ai" or model_instance["core_ai_binding"] is None:
                raise AppError("PTA-MODEL-1007", "Only Core AI instances can become core defaults.", 400)
            self._switch_default_inside_uow(
                uow,
                model_instance_id=model_instance_id,
                core_ai_binding=str(model_instance["core_ai_binding"]),
                actor_id=actor_id,
                request_id=request_id,
            )
            after = self._require_model_instance(uow, model_instance_id)
            uow.commit()
        return after

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        assert uow.model_instances is not None
        assert uow.core_ai_identities is not None
        assert uow.audit_logs is not None
        payload = dict(item.get("apply_payload") or {})
        action_type = str(item.get("action_type") or "")
        actor_id = pending.get("proposed_by_actor_id")
        actor_type = str(pending.get("proposed_by_actor_type") or "system")
        if action_type == "model_instance.create":
            api_key_ref = str(payload.get("api_key_ref_id") or "")
            self._validate_instance_input(
                provider_name=str(payload.get("provider_name") or ""),
                upstream_model_id=str(payload.get("upstream_model_id") or ""),
                user_display_name=str(payload.get("user_display_name") or ""),
                system_identity_type=str(payload.get("system_identity_type") or "none"),
                core_ai_binding=payload.get("core_ai_binding"),
                runtime_role=str(payload.get("runtime_role") or "none"),
                owner_scope_type=str(payload.get("owner_scope_type") or "none"),
                owner_space_id=payload.get("owner_space_id"),
                owner_object_id=payload.get("owner_object_id"),
                enabled=bool(payload.get("enabled", True)),
                is_default_for_binding=bool(payload.get("is_default_for_binding", False)),
                max_context_messages=int(payload.get("max_context_messages", 40)),
                max_input_tokens=payload.get("max_input_tokens"),
                max_output_tokens=payload.get("max_output_tokens"),
            )
            model_instance_id = uow.model_instances.create(
                provider_name=str(payload["provider_name"]).strip(),
                api_base_url=str(payload.get("api_base_url") or "").strip(),
                api_key_ref=api_key_ref,
                upstream_model_id=str(payload["upstream_model_id"]).strip(),
                user_display_name=str(payload["user_display_name"]).strip(),
                system_identity_type=str(payload["system_identity_type"]),
                core_ai_binding=payload.get("core_ai_binding"),
                runtime_role=str(payload["runtime_role"]),
                owner_scope_type=str(payload["owner_scope_type"]),
                owner_space_id=payload.get("owner_space_id"),
                owner_object_id=payload.get("owner_object_id"),
                enabled=bool(payload.get("enabled", True)),
                is_default_for_binding=False,
                max_context_messages=int(payload.get("max_context_messages", 40)),
                max_input_tokens=payload.get("max_input_tokens"),
                max_output_tokens=payload.get("max_output_tokens"),
                allowed_memory_layers=list(payload.get("allowed_memory_layers") or []),
                allowed_object_ids=list(payload.get("allowed_object_ids") or []),
                allowed_tools=list(payload.get("allowed_tools") or []),
                capability_policy=dict(payload.get("capability_policy") or {}),
                cost_profile=dict(payload.get("cost_profile") or {}),
                metadata=dict(payload.get("metadata") or {}),
            )
            if bool(payload.get("is_default_for_binding", False)):
                binding = payload.get("core_ai_binding")
                assert binding is not None
                self._switch_default_inside_uow(
                    uow,
                    model_instance_id=model_instance_id,
                    core_ai_binding=str(binding),
                    actor_id=str(actor_id) if actor_id else None,
                    request_id=None,
                )
            after = self._require_model_instance(uow, model_instance_id)
            uow.audit_logs.insert_event(
                log_type="mutation_log",
                action_type="model_instance.create",
                event_name="model_instance.created.v2",
                actor_type=actor_type, actor_id=actor_id,
                target_type="model_instances", target_id=model_instance_id,
                scope_space_id=pending.get("scope_space_id"),
                risk_level=str(pending.get("risk_level") or "yellow"), decision="confirm",
                privacy_level="redacted_snapshot", status="success", user_confirmed=True,
                output_data={"model_instance_id": model_instance_id, "system_identity_type": after["system_identity_type"]},
                metadata={"pending_change_id": pending["id"], "pending_action_item_id": item["id"]},
            )
            return {"applied": True, "model_instance": after}
        model_instance_id = str(payload.get("model_instance_id") or item.get("target_id") or "")
        before = self._require_model_instance(uow, model_instance_id)
        if action_type in {"model_instance.set_enabled", "model_instance.enable", "model_instance.disable"}:
            enabled = bool(payload.get("enabled"))
            uow.model_instances.set_enabled(model_instance_id, enabled=enabled)
            if not enabled and before["is_default_for_binding"] and before["core_ai_binding"] is not None:
                uow.core_ai_identities.set_current_model_instance(str(before["core_ai_binding"]), None)
            after = self._require_model_instance(uow, model_instance_id)
        elif action_type == "model_instance.make_default":
            if before["system_identity_type"] != "core_ai" or before["core_ai_binding"] is None:
                raise AppError("PTA-MODEL-1007", "Only Core AI instances can become core defaults.", 400)
            self._switch_default_inside_uow(
                uow,
                model_instance_id=model_instance_id,
                core_ai_binding=str(before["core_ai_binding"]),
                actor_id=str(actor_id) if actor_id else None,
                request_id=None,
            )
            after = self._require_model_instance(uow, model_instance_id)
        else:
            raise AppError("PTA-MODEL-PENDING-0501", "Unsupported model registry pending action.", 501)
        uow.audit_logs.insert_event(
            log_type="mutation_log", action_type=action_type, event_name=f"{action_type}.applied.v2",
            actor_type=actor_type, actor_id=actor_id, target_type="model_instances", target_id=model_instance_id,
            scope_space_id=pending.get("scope_space_id"), risk_level=str(pending.get("risk_level") or "yellow"),
            decision="confirm", privacy_level="redacted_snapshot", status="success", user_confirmed=True,
            before=before, after=after,
            metadata={"pending_change_id": pending["id"], "pending_action_item_id": item["id"]},
        )
        return {"applied": True, "model_instance": after}

    def list_core_ai_identities(self) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.core_ai_identities is not None
            rows = uow.core_ai_identities.list_all()
            uow.commit()
        return rows

    def get_core_ai_identity(self, core_ai_type: str) -> dict[str, Any]:
        if core_ai_type not in CORE_AI_BINDINGS:
            raise AppError("PTA-MODEL-1001", "Invalid core_ai_binding.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.core_ai_identities is not None
            identity = uow.core_ai_identities.get_by_type(core_ai_type)
            uow.commit()
        if identity is None:
            raise AppError("PTA-MODEL-0404", "Core AI identity not found.", 404)
        return identity

    def calculate_capabilities(self, model_instance_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            model_instance = self._require_model_instance(uow, model_instance_id)
            uow.commit()
        enabled = bool(model_instance["enabled"])
        identity_type = str(model_instance["system_identity_type"])
        runtime_role = str(model_instance["runtime_role"])
        owner_scope_type = str(model_instance["owner_scope_type"])
        is_core = enabled and identity_type == "core_ai" and model_instance["core_ai_binding"] in CORE_AI_BINDINGS
        is_room_external = enabled and identity_type == "room_external_model"
        is_compression = enabled and identity_type == "compression_worker"
        is_tool = enabled and identity_type == "tool_model"
        return {
            "model_instance_id": model_instance_id,
            "system_identity_type": identity_type,
            "core_ai_binding": model_instance["core_ai_binding"],
            "runtime_role": runtime_role,
            "owner_scope_type": owner_scope_type,
            "capabilities": {
                "can_enter_core_mainline": is_core,
                "can_read_public_core_long_term_memory": is_core,
                "can_read_own_core_private_notebook": is_core,
                "can_read_other_core_private_notebook": False,
                "can_inherit_core_ai_mainline": is_core,
                "can_use_owner_scoped_context": enabled and owner_scope_type in OWNER_SCOPED_TYPES,
                "can_read_allowed_room_memory": enabled and identity_type == "room_external_model" and "space_memory" in (model_instance.get("allowed_memory_layers") or []),
                "can_read_allowed_object_memory": enabled and identity_type == "room_external_model" and "object_memory" in (model_instance.get("allowed_memory_layers") or []),
                "can_act_as_room_external_model": is_room_external,
                "can_act_as_compression_worker": is_compression,
                "can_act_as_tool_model": is_tool,
                "can_generate_compression_candidate": is_compression and runtime_role in COMPRESSION_ROLES,
                "can_prepare_user_visible_final_answer": is_core and runtime_role == "main_chat",
                "can_decide_permissions": False,
                "can_decide_risk_level": False,
                "can_apply_formal_write": False,
                "can_promote_memory": False,
                "can_decide_final_fact": False,
                "can_invoke_provider": enabled and identity_type != "none",
            },
            "resource_reads_performed": [],
        }

    def _switch_default_inside_uow(
        self,
        uow: SQLiteUnitOfWork,
        *,
        model_instance_id: str,
        core_ai_binding: str,
        actor_id: str | None,
        request_id: str | None,
    ) -> None:
        assert uow.model_instances is not None
        assert uow.core_ai_identities is not None
        assert uow.logs is not None
        target = self._require_model_instance(uow, model_instance_id)
        if target["system_identity_type"] != "core_ai" or target["core_ai_binding"] != core_ai_binding:
            raise AppError("PTA-MODEL-1007", "Only matching Core AI instances can become defaults.", 400)
        identity_before = uow.core_ai_identities.get_by_type(core_ai_binding)
        if identity_before is None:
            raise AppError("PTA-MODEL-0404", "Core AI identity not found.", 404)
        old_defaults = uow.model_instances.list_active(
            include_disabled=False,
            system_identity_type="core_ai",
            core_ai_binding=core_ai_binding,
        )
        uow.model_instances.clear_default_for_binding(core_ai_binding)
        uow.model_instances.mark_default(model_instance_id)
        uow.core_ai_identities.set_current_model_instance(core_ai_binding, model_instance_id)
        identity_after = uow.core_ai_identities.get_by_type(core_ai_binding)
        new_default = self._require_model_instance(uow, model_instance_id)
        uow.logs.insert(
            log_type="mutation_log",
            action_type="model_instance.default_switch",
            actor_type="user" if actor_id else "system",
            actor_id=actor_id,
            target_type="core_ai_identities",
            target_id=str(identity_after["id"]),
            risk_level="yellow",
            before={"identity": identity_before, "active_core_instances": old_defaults},
            after={"identity": identity_after, "default_model_instance": new_default},
            request_id=request_id,
        )

    def _require_model_instance(self, uow: SQLiteUnitOfWork, model_instance_id: str) -> dict[str, Any]:
        assert uow.model_instances is not None
        model_instance = uow.model_instances.get(model_instance_id)
        if model_instance is None:
            raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
        return model_instance

    def _validate_instance_input(
        self,
        *,
        provider_name: str,
        upstream_model_id: str,
        user_display_name: str,
        system_identity_type: str,
        core_ai_binding: str | None,
        runtime_role: str,
        owner_scope_type: str,
        owner_space_id: str | None,
        owner_object_id: str | None,
        enabled: bool,
        is_default_for_binding: bool,
        max_context_messages: int,
        max_input_tokens: int | None,
        max_output_tokens: int | None,
    ) -> None:
        if not provider_name.strip() or not upstream_model_id.strip() or not user_display_name.strip():
            raise AppError("PTA-MODEL-1005", "Provider, upstream_model_id, and display name are required.", 400)
        if system_identity_type not in SYSTEM_IDENTITY_TYPES:
            raise AppError("PTA-MODEL-1000", "Invalid system_identity_type.", 400)
        if core_ai_binding is not None and core_ai_binding not in CORE_AI_BINDINGS:
            raise AppError("PTA-MODEL-1001", "Invalid core_ai_binding.", 400)
        if system_identity_type != "core_ai" and core_ai_binding is not None:
            raise AppError("PTA-MODEL-1002", "Only Core AI instances may set core_ai_binding.", 400)
        if system_identity_type == "core_ai" and core_ai_binding is None:
            raise AppError("PTA-MODEL-1003", "Core AI instances require core_ai_binding.", 400)
        if runtime_role not in RUNTIME_ROLES:
            raise AppError("PTA-MODEL-1004", "Invalid runtime_role.", 400)
        if owner_scope_type not in OWNER_SCOPE_TYPES:
            raise AppError("PTA-MODEL-1004", "Invalid owner_scope_type.", 400)
        if owner_scope_type in {"app_room_scoped", "cabinet_scoped", "object_scoped"} and not owner_space_id:
            raise AppError("PTA-MODEL-1006", "Scoped model instances require owner_space_id.", 400)
        if owner_scope_type in {"global", "tool_scoped", "one_turn_scoped", "none"} and owner_object_id and not owner_space_id:
            raise AppError("PTA-MODEL-1006", "owner_object_id requires owner_space_id.", 400)
        if is_default_for_binding and (not enabled or system_identity_type != "core_ai"):
            raise AppError("PTA-MODEL-1007", "Only enabled Core AI instances can become defaults.", 400)
        if max_context_messages < 1 or max_context_messages > 500:
            raise AppError("PTA-MODEL-1008", "max_context_messages must be between 1 and 500.", 400)
        if max_input_tokens is not None and max_input_tokens <= 0:
            raise AppError("PTA-MODEL-1008", "max_input_tokens must be positive when provided.", 400)
        if max_output_tokens is not None and max_output_tokens <= 0:
            raise AppError("PTA-MODEL-1008", "max_output_tokens must be positive when provided.", 400)
