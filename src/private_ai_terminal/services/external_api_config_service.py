"""M15 service for room-level external API configuration."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.provider_gateway_service import ProviderGatewayService
from private_ai_terminal.services.request_scope_service import RequestScopeService

EXTERNAL_SYSTEM_IDENTITIES = {"room_external_model", "tool_model"}
EXTERNAL_SCOPE_TYPES = {"app_room_scoped", "cabinet_scoped", "object_scoped", "one_turn_scoped", "tool_scoped"}
EXTERNAL_RUNTIME_ROLES = {
    "creative_assistant",
    "html_code_helper",
    "document_summary",
    "tool_helper",
    "none",
}
EXTERNAL_MEMORY_LAYERS = {"space_memory", "object_memory"}


class ExternalApiConfigService:
    """Coordinates external API config proposals, application, and connection tests."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def propose_create_config(
        self,
        *,
        payload: dict[str, Any],
        actor_id: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        clean = self._validated_payload(payload, creating=True)
        return PendingChangeService(self._settings).propose_change(
            change_type="external_api_config.create",
            target_type="external_api_configs",
            operation="external_api_config.create",
            target_id=None,
            scope_space_id=str(clean["space_id"]),
            actor_type="user" if actor_id else "system",
            actor_id=actor_id,
            idempotency_key=idempotency_key or payload.get("idempotency_key"),
            proposed_after=clean,
            apply_payload=clean,
            metadata={"m15": True, "external_api_config_create": True, "formal_write_gateway": "perm01"},
            request_id=request_id,
            request_context=request_context,
        )

    def propose_update_config(
        self,
        *,
        config_id: str,
        patch: dict[str, Any],
        actor_id: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        before = self.get_config(config_id, request_context=request_context, mutation=True)["external_api_config"]
        clean = self._validated_patch(patch)
        proposed = {**before, **clean}
        return PendingChangeService(self._settings).propose_change(
            change_type="external_api_config.update",
            target_type="external_api_configs",
            operation="external_api_config.update",
            target_id=config_id,
            scope_space_id=str(before["space_id"]),
            actor_type="user" if actor_id else "system",
            actor_id=actor_id,
            idempotency_key=idempotency_key or patch.get("idempotency_key"),
            before=before,
            proposed_after=proposed,
            apply_payload={"config_id": config_id, **clean},
            metadata={"m15": True, "external_api_config_update": True, "formal_write_gateway": "perm01"},
            request_id=request_id,
            request_context=request_context,
        )

    def propose_enabled(
        self,
        *,
        config_id: str,
        enabled: bool,
        actor_id: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        before = self.get_config(config_id, request_context=request_context, mutation=True)["external_api_config"]
        change_type = "external_api_config.enable" if enabled else "external_api_config.disable"
        operation = change_type
        return PendingChangeService(self._settings).propose_change(
            change_type=change_type,
            target_type="external_api_configs",
            operation=operation,
            target_id=config_id,
            scope_space_id=str(before["space_id"]),
            actor_type="user" if actor_id else "system",
            actor_id=actor_id,
            idempotency_key=idempotency_key,
            before=before,
            proposed_after={**before, "enabled": enabled},
            apply_payload={"config_id": config_id, "enabled": enabled},
            metadata={"m15": True, "external_api_config_enabled": enabled, "formal_write_gateway": "perm01"},
            request_id=request_id,
            request_context=request_context,
        )

    def list_configs(
        self,
        *,
        space_id: str | None = None,
        include_disabled: bool = False,
        system_identity_type: str | None = None,
        scope_type: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        scope_service = RequestScopeService(self._settings)
        if request_context is not None and space_id is not None:
            scope_service.assert_space_access(request_context, space_id, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.external_api_configs is not None
            configs = uow.external_api_configs.list(
                space_id=space_id,
                include_disabled=include_disabled,
                system_identity_type=system_identity_type,
                scope_type=scope_type,
            )
            uow.commit()
        if request_context is not None and not request_context.is_root_scope:
            visible = scope_service.visible_space_ids(request_context) or set()
            configs = [row for row in configs if str(row.get("space_id") or "") in visible]
        return {"external_api_configs": configs}

    def get_config(
        self,
        config_id: str,
        *,
        request_context: RequestContext | None = None,
        mutation: bool = False,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.external_api_configs is not None
            config = uow.external_api_configs.get(config_id)
            uow.commit()
        if config is None:
            raise AppError("PTA-M15-CONFIG-0404", "External API config not found.", 404)
        if request_context is not None:
            RequestScopeService(self._settings).assert_space_access(
                request_context, str(config["space_id"]), mutation=mutation
            )
        return {"external_api_config": config}

    def test_connection(
        self,
        *,
        config_id: str,
        request_id: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        config = self.get_config(
            config_id, request_context=request_context, mutation=True
        )["external_api_config"]
        status = "failure"
        error_code = None
        output: dict[str, Any] = {}
        try:
            api_key_ref = str(config.get("api_key_ref") or "") or None
            if api_key_ref == "[redacted]":
                api_key_ref = None
            output = ProviderGatewayService(self._settings).list_models(
                provider_name=str(config["provider_name"]),
                api_key_ref_id=api_key_ref,
                base_url=str(config.get("api_base_url") or "") or None,
                timeout_seconds=15.0,
            )
            status = "success"
        except AppError as exc:
            error_code = exc.code
            output = {"error_code": exc.code, "message": exc.public_message}
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.external_api_configs is not None
            assert uow.audit_logs is not None
            updated = uow.external_api_configs.update(
                config_id,
                test_status=status,
                last_tested_at=utc_now(),
            )
            uow.audit_logs.insert_event(
                log_type="external_api_config_log",
                action_type="external_api_test_connection",
                event_name="external_api_config.test_connection.v1",
                actor_type="system",
                target_type="external_api_configs",
                target_id=config_id,
                scope_space_id=str(config["space_id"]),
                provider=str(config["provider_name"]),
                risk_level="green",
                status="success" if status == "success" else "failure",
                error_code=error_code,
                request_id=request_id,
                output_data={"test_status": status, "provider_output": output},
                metadata={"secret_logged": False, "m15": True},
            )
            uow.commit()
        return {"external_api_config": updated, "test_status": status, "provider_output": output}

    @classmethod
    def apply_pending_change(cls, uow: SQLiteUnitOfWork, pending: dict[str, Any]) -> dict[str, Any]:
        assert uow.external_api_configs is not None
        assert uow.model_instances is not None
        assert uow.audit_logs is not None
        change_type = str(pending["change_type"])
        payload = pending.get("apply_payload") or {}
        pending_id = str(pending["id"])
        if change_type == "external_api_config.create":
            model_id = uow.model_instances.create(
                provider_name=str(payload["provider_name"]).strip(),
                api_base_url=str(payload.get("api_base_url") or "").strip(),
                api_key_ref=str(payload.get("api_key_ref_id_safe") or payload.get("api_key_ref") or "").strip(),
                upstream_model_id=str(payload["upstream_model_id"]).strip(),
                user_display_name=str(payload["user_display_name"]).strip(),
                system_identity_type=str(payload["system_identity_type"]),
                core_ai_binding=None,
                runtime_role=str(payload["runtime_role"]),
                owner_scope_type=str(payload["scope_type"]),
                owner_space_id=str(payload["scope_space_id"]),
                owner_object_id=payload.get("scope_object_id"),
                enabled=bool(payload.get("enabled", True)),
                is_default_for_binding=False,
                max_context_messages=int(payload.get("max_context_messages") or 40),
                max_input_tokens=payload.get("max_input_tokens"),
                max_output_tokens=payload.get("max_output_tokens"),
                allowed_memory_layers=list(payload.get("allowed_memory_layers") or []),
                allowed_object_ids=list(payload.get("allowed_object_ids") or []),
                allowed_tools=list(payload.get("allowed_tools") or []),
                metadata={"created_from_external_api_config": True, "pending_change_id": pending_id},
            )
            config = uow.external_api_configs.create(
                space_id=str(payload["space_id"]),
                model_instance_id=model_id,
                provider_name=str(payload["provider_name"]).strip(),
                api_base_url=str(payload.get("api_base_url") or "").strip(),
                api_key_ref=str(payload.get("api_key_ref_id_safe") or payload.get("api_key_ref") or "").strip(),
                upstream_model_id=str(payload["upstream_model_id"]).strip(),
                user_display_name=str(payload["user_display_name"]).strip(),
                system_identity_type=str(payload["system_identity_type"]),
                runtime_role=str(payload["runtime_role"]),
                enabled=bool(payload.get("enabled", True)),
                scope_type=str(payload["scope_type"]),
                scope_space_id=str(payload["scope_space_id"]),
                scope_object_id=payload.get("scope_object_id"),
                max_context_messages=int(payload.get("max_context_messages") or 40),
                max_input_tokens=payload.get("max_input_tokens"),
                max_output_tokens=payload.get("max_output_tokens"),
                allowed_memory_layers=list(payload.get("allowed_memory_layers") or []),
                allowed_object_ids=list(payload.get("allowed_object_ids") or []),
                allowed_tools=list(payload.get("allowed_tools") or []),
                created_via_pending_change_id=pending_id,
                metadata={"pending_change_id": pending_id},
            )
            uow.audit_logs.insert_event(
                log_type="external_api_config_log",
                action_type="external_api_config_create",
                event_name="external_api_config.created.v1",
                actor_type="system",
                target_type="external_api_configs",
                target_id=str(config["id"]),
                scope_space_id=str(config["space_id"]),
                risk_level=str(pending.get("risk_level") or "yellow"),
                decision="confirm",
                status="success",
                user_confirmed=True,
                output_data={"external_api_config_id": config["id"], "model_instance_id": model_id},
                metadata={"pending_change_id": pending_id, "core_ai_binding": None},
            )
            return {"applied": True, "framework": change_type, "external_api_config_id": config["id"], "model_instance_id": model_id}
        if change_type in {"external_api_config.update", "external_api_config.enable", "external_api_config.disable"}:
            config_id = str(payload.get("config_id") or pending.get("target_id") or "")
            if not config_id:
                raise AppError("PTA-M15-CONFIG-1001", "External API config change missing config_id.", 400)
            before = uow.external_api_configs.require(config_id)
            config = uow.external_api_configs.update(
                config_id,
                api_base_url=payload.get("api_base_url"),
                api_key_ref=payload.get("api_key_ref_id_safe") if "api_key_ref_id_safe" in payload else payload.get("api_key_ref"),
                user_display_name=payload.get("user_display_name"),
                enabled=payload.get("enabled"),
                max_context_messages=payload.get("max_context_messages"),
                max_input_tokens=payload.get("max_input_tokens"),
                max_output_tokens=payload.get("max_output_tokens"),
                allowed_memory_layers=payload.get("allowed_memory_layers"),
                allowed_object_ids=payload.get("allowed_object_ids"),
                allowed_tools=payload.get("allowed_tools"),
                metadata=payload.get("metadata"),
            )
            if config.get("model_instance_id"):
                uow.model_instances.update_external_scope_fields(
                    str(config["model_instance_id"]),
                    api_base_url=payload.get("api_base_url"),
                    api_key_ref=payload.get("api_key_ref_id_safe") if "api_key_ref_id_safe" in payload else payload.get("api_key_ref"),
                    user_display_name=payload.get("user_display_name"),
                    enabled=payload.get("enabled"),
                    max_context_messages=payload.get("max_context_messages"),
                    max_input_tokens=payload.get("max_input_tokens"),
                    max_output_tokens=payload.get("max_output_tokens"),
                    allowed_memory_layers=payload.get("allowed_memory_layers"),
                    allowed_object_ids=payload.get("allowed_object_ids"),
                    allowed_tools=payload.get("allowed_tools"),
                )
            action = "external_api_config_update"
            if change_type.endswith(".enable"):
                action = "external_api_config_enable"
            if change_type.endswith(".disable"):
                action = "external_api_config_disable"
            uow.audit_logs.insert_event(
                log_type="external_api_config_log",
                action_type=action,
                event_name=f"{action}.v1",
                actor_type="system",
                target_type="external_api_configs",
                target_id=config_id,
                scope_space_id=str(config["space_id"]),
                risk_level=str(pending.get("risk_level") or "yellow"),
                decision="confirm",
                status="success",
                user_confirmed=True,
                before=before,
                after=config,
                metadata={"pending_change_id": pending_id},
            )
            return {"applied": True, "framework": change_type, "external_api_config_id": config_id}
        raise AppError("PTA-PENDING-1004", "No registered external API config applier exists for this change type.", 501)

    def _validated_payload(self, payload: dict[str, Any], *, creating: bool) -> dict[str, Any]:
        required = ["space_id", "provider_name", "upstream_model_id", "user_display_name", "system_identity_type", "runtime_role", "scope_type", "scope_space_id"]
        missing = [field for field in required if not str(payload.get(field) or "").strip()]
        if missing:
            raise AppError("PTA-M15-CONFIG-1000", "External API config payload is missing required fields.", 400, details={"missing": missing})
        identity = str(payload["system_identity_type"])
        if identity not in EXTERNAL_SYSTEM_IDENTITIES:
            raise AppError("PTA-M15-CONFIG-1002", "External API config must be room_external_model or tool_model.", 400)
        if payload.get("core_ai_binding") is not None:
            raise AppError("PTA-M15-CONFIG-1003", "External API config cannot carry core_ai_binding.", 400)
        scope_type = str(payload["scope_type"])
        if scope_type not in EXTERNAL_SCOPE_TYPES:
            raise AppError("PTA-M15-CONFIG-1004", "Invalid external API scope_type.", 400)
        runtime_role = str(payload["runtime_role"])
        if runtime_role not in EXTERNAL_RUNTIME_ROLES:
            raise AppError("PTA-M15-CONFIG-1005", "Invalid external API runtime_role.", 400)
        allowed_memory_layers = list(payload.get("allowed_memory_layers") or [])
        invalid_layers = sorted(set(allowed_memory_layers) - EXTERNAL_MEMORY_LAYERS)
        if invalid_layers:
            raise AppError("PTA-M15-CONFIG-1006", "Invalid external API memory layer grant.", 400, details={"invalid_layers": invalid_layers})
        return {
            "space_id": str(payload["space_id"]),
            "provider_name": str(payload["provider_name"]).strip(),
            "api_base_url": str(payload.get("api_base_url") or "").strip(),
            "api_key_ref": str(payload.get("api_key_ref") or "").strip(),
            "api_key_ref_id_safe": str(payload.get("api_key_ref") or "").strip(),
            "upstream_model_id": str(payload["upstream_model_id"]).strip(),
            "user_display_name": str(payload["user_display_name"]).strip(),
            "system_identity_type": identity,
            "core_ai_binding": None,
            "runtime_role": runtime_role,
            "enabled": bool(payload.get("enabled", True)),
            "scope_type": scope_type,
            "scope_space_id": str(payload["scope_space_id"]),
            "scope_object_id": payload.get("scope_object_id"),
            "max_context_messages": int(payload.get("max_context_messages") or 40),
            "max_input_tokens": payload.get("max_input_tokens"),
            "max_output_tokens": payload.get("max_output_tokens"),
            "allowed_memory_layers": allowed_memory_layers,
            "allowed_object_ids": list(payload.get("allowed_object_ids") or []),
            "allowed_tools": list(payload.get("allowed_tools") or []),
            "metadata": dict(payload.get("metadata") or {}),
        }

    def _validated_patch(self, patch: dict[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        allowed = {
            "api_base_url",
            "api_key_ref",
            "user_display_name",
            "enabled",
            "max_context_messages",
            "max_input_tokens",
            "max_output_tokens",
            "allowed_memory_layers",
            "allowed_object_ids",
            "allowed_tools",
            "metadata",
        }
        for key in allowed:
            if key in patch:
                clean[key] = patch[key]
        if "api_key_ref" in clean:
            clean["api_key_ref_id_safe"] = str(clean.get("api_key_ref") or "")
        if "allowed_memory_layers" in clean:
            invalid_layers = sorted(set(clean["allowed_memory_layers"] or []) - EXTERNAL_MEMORY_LAYERS)
            if invalid_layers:
                raise AppError("PTA-M15-CONFIG-1006", "Invalid external API memory layer grant.", 400, details={"invalid_layers": invalid_layers})
        return clean
