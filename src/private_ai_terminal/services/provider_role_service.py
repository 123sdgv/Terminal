"""M23 provider settings and model role slot service."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.model_instance_service import SYSTEM_IDENTITY_TYPES

API_MODES = {"chat_completions", "responses_api", "ollama", "custom"}
ROLE_SCOPE_TYPES = {"global", "project", "space", "object"}
ROLE_CATEGORIES = {"chat", "core_ai", "external", "organizer", "search", "vision", "image", "audio", "embedding", "code", "fallback"}
CORE_ROLE_BINDINGS = {
    "core_ai_gemini": "gemini",
    "core_ai_gpt": "gpt",
    "core_ai_claude": "claude",
    "core_ai_grok": "grok",
}


class ProviderRoleService:
    """Owns v3.12 provider settings and role-slot assignments.

    M23 role assignment only selects a model for a role. It does not mutate
    model identity, grant memory access, or override Context Builder policy.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_groups is not None
            assert uow.provider_configs is not None
            assert uow.model_role_slots is not None
            assert uow.model_role_assignments is not None
            assert uow.model_instances is not None
            groups = uow.provider_groups.list()
            configs = uow.provider_configs.list(include_disabled=True)
            slots = uow.model_role_slots.list(include_disabled=True)
            assignments = uow.model_role_assignments.list(include_disabled=True)
            models = uow.model_instances.list_active(include_disabled=True)
            uow.commit()
        model_by_id = {str(item["id"]): item for item in models}
        config_by_id = {str(item["id"]): item for item in configs}
        expanded_assignments = []
        for assignment in assignments:
            expanded_assignments.append(
                {
                    **assignment,
                    "model_instance": model_by_id.get(str(assignment["model_instance_id"])),
                    "provider_config": config_by_id.get(str(assignment["provider_config_id"])) if assignment.get("provider_config_id") else None,
                }
            )
        return {
            "provider_groups": groups,
            "provider_configs": configs,
            "model_role_slots": slots,
            "model_role_assignments": expanded_assignments,
            "model_instances": models,
            "m23_boundaries": {
                "role_assignment_changes_identity": False,
                "role_assignment_grants_memory": False,
                "frontend_decides_permissions": False,
                "external_models_read_public_core_memory": False,
                "external_models_read_private_notebooks": False,
            },
        }

    def create_provider_group(
        self,
        *,
        name: str,
        sort_order: int = 100,
        is_default: bool = False,
        metadata: dict[str, Any] | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not name.strip():
            raise AppError("PTA-M23-GROUP-1000", "Provider group name is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_groups is not None
            assert uow.logs is not None
            created = uow.provider_groups.create(
                name=name.strip(),
                sort_order=sort_order,
                is_default=is_default,
                metadata=metadata,
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="provider_group.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="provider_groups",
                target_id=str(created["id"]),
                risk_level="green",
                after=created,
                request_id=request_id,
            )
            uow.commit()
        return created

    def list_provider_groups(self) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_groups is not None
            rows = uow.provider_groups.list()
            uow.commit()
        return rows

    def create_provider_config(
        self,
        *,
        provider_group_id: str,
        name: str,
        provider_name: str,
        api_base_url: str = "",
        api_path: str = "",
        api_mode: str = "chat_completions",
        network_proxy: str = "",
        enabled: bool = True,
        supports_multiple_keys: bool = False,
        model_list_cache: list[dict[str, Any]] | None = None,
        account_balance: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not name.strip() or not provider_name.strip():
            raise AppError("PTA-M23-PROVIDER-1000", "Provider config name and provider_name are required.", 400)
        if api_mode not in API_MODES:
            raise AppError("PTA-M23-PROVIDER-1001", "Invalid provider api_mode.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_groups is not None
            assert uow.provider_configs is not None
            assert uow.logs is not None
            if uow.provider_groups.get(provider_group_id) is None:
                raise AppError("PTA-M23-GROUP-0404", "Provider group not found.", 404)
            created = uow.provider_configs.create(
                provider_group_id=provider_group_id,
                name=name.strip(),
                provider_name=provider_name.strip(),
                api_base_url=api_base_url,
                api_path=api_path,
                api_mode=api_mode,
                network_proxy=network_proxy,
                enabled=enabled,
                supports_multiple_keys=supports_multiple_keys,
                model_list_cache=model_list_cache,
                account_balance=account_balance,
                metadata=metadata,
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="provider_config.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="provider_configs",
                target_id=str(created["id"]),
                risk_level="yellow" if api_base_url or network_proxy else "green",
                after=created,
                request_id=request_id,
                metadata={"secret_present_in_log": False},
            )
            uow.commit()
        return created

    def list_provider_configs(
        self,
        *,
        include_disabled: bool = False,
        provider_group_id: str | None = None,
        provider_name: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_configs is not None
            rows = uow.provider_configs.list(
                include_disabled=include_disabled,
                provider_group_id=provider_group_id,
                provider_name=provider_name,
            )
            uow.commit()
        return rows

    def set_provider_config_enabled(
        self,
        *,
        provider_config_id: str,
        enabled: bool,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_configs is not None
            assert uow.logs is not None
            before = uow.provider_configs.get(provider_config_id)
            if before is None:
                raise AppError("PTA-M23-PROVIDER-0404", "Provider config not found.", 404)
            after = uow.provider_configs.set_enabled(provider_config_id, enabled=enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="provider_config.enable" if enabled else "provider_config.disable",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="provider_configs",
                target_id=provider_config_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def cache_provider_models(
        self,
        *,
        provider_config_id: str,
        models: list[dict[str, Any]],
        account_balance: dict[str, Any] | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_configs is not None
            assert uow.logs is not None
            before = uow.provider_configs.get(provider_config_id)
            if before is None:
                raise AppError("PTA-M23-PROVIDER-0404", "Provider config not found.", 404)
            after = uow.provider_configs.cache_model_list(
                provider_config_id,
                model_list_cache=models,
                account_balance=account_balance,
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="provider_config.cache_models",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="provider_configs",
                target_id=provider_config_id,
                risk_level="green",
                before={"model_count": len(before.get("model_list_cache") or [])},
                after={"model_count": len(models)},
                request_id=request_id,
            )
            uow.commit()
        return after

    def list_role_slots(self, *, include_disabled: bool = False, role_category: str | None = None) -> list[dict[str, Any]]:
        if role_category is not None and role_category not in ROLE_CATEGORIES:
            raise AppError("PTA-M23-ROLE-1000", "Invalid role category.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_role_slots is not None
            rows = uow.model_role_slots.list(include_disabled=include_disabled, role_category=role_category)
            uow.commit()
        return rows

    def assign_model_role(
        self,
        *,
        role_key: str,
        model_instance_id: str,
        scope_type: str = "global",
        scope_id: str | None = None,
        provider_config_id: str | None = None,
        enabled: bool = True,
        metadata: dict[str, Any] | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if scope_type not in ROLE_SCOPE_TYPES:
            raise AppError("PTA-M23-ASSIGN-1000", "Invalid role assignment scope_type.", 400)
        if scope_type == "global" and scope_id is not None:
            raise AppError("PTA-M23-ASSIGN-1001", "Global role assignments cannot have scope_id.", 400)
        if scope_type != "global" and not scope_id:
            raise AppError("PTA-M23-ASSIGN-1002", "Scoped role assignments require scope_id.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_role_slots is not None
            assert uow.model_role_assignments is not None
            assert uow.model_instances is not None
            assert uow.provider_configs is not None
            assert uow.logs is not None
            slot = uow.model_role_slots.get(role_key)
            if slot is None:
                raise AppError("PTA-M23-ROLE-0404", "Model role slot not found.", 404)
            model_instance = uow.model_instances.get(model_instance_id)
            if model_instance is None:
                raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
            provider_config = None
            if provider_config_id is not None:
                provider_config = uow.provider_configs.get(provider_config_id)
                if provider_config is None:
                    raise AppError("PTA-M23-PROVIDER-0404", "Provider config not found.", 404)
            self._validate_assignment(slot, model_instance)
            before = uow.model_role_assignments.get_for_scope(role_key=role_key, scope_type=scope_type, scope_id=scope_id)
            after = uow.model_role_assignments.upsert(
                role_key=role_key,
                model_instance_id=model_instance_id,
                scope_type=scope_type,
                scope_id=scope_id,
                provider_config_id=provider_config_id,
                enabled=enabled,
                metadata=metadata,
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_role_assignment.upsert",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="model_role_assignments",
                target_id=str(after["id"]),
                risk_level="yellow",
                before=before,
                after={"assignment": after, "slot": slot, "model_identity": model_instance, "provider_config": provider_config},
                request_id=request_id,
                metadata={
                    "changes_model_identity": False,
                    "grants_memory_access": False,
                    "permissions_still_decided_by_context_builder": True,
                },
            )
            uow.commit()
        return after

    def list_role_assignments(
        self,
        *,
        include_disabled: bool = False,
        role_key: str | None = None,
        scope_type: str | None = None,
        scope_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_role_assignments is not None
            rows = uow.model_role_assignments.list(
                include_disabled=include_disabled,
                role_key=role_key,
                scope_type=scope_type,
                scope_id=scope_id,
            )
            uow.commit()
        return rows

    def set_role_assignment_enabled(
        self,
        *,
        assignment_id: str,
        enabled: bool,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_role_assignments is not None
            assert uow.logs is not None
            before = uow.model_role_assignments.get(assignment_id)
            if before is None:
                raise AppError("PTA-M23-ASSIGN-0404", "Model role assignment not found.", 404)
            after = uow.model_role_assignments.set_enabled(assignment_id, enabled=enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_role_assignment.enable" if enabled else "model_role_assignment.disable",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="model_role_assignments",
                target_id=assignment_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def preflight_provider_group_create(
        self,
        *,
        name: str,
        sort_order: int = 100,
        is_default: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        resolved_name = name.strip()
        if not resolved_name:
            raise AppError("PTA-M23-GROUP-1000", "Provider group name is required.", 400)
        return {
            "name": resolved_name,
            "sort_order": sort_order,
            "is_default": bool(is_default),
            "metadata": metadata or {},
        }

    def preflight_provider_config_create(
        self,
        *,
        provider_group_id: str,
        name: str,
        provider_name: str,
        api_base_url: str = "",
        api_path: str = "",
        api_mode: str = "chat_completions",
        network_proxy: str = "",
        enabled: bool = True,
        supports_multiple_keys: bool = False,
        model_list_cache: list[dict[str, Any]] | None = None,
        account_balance: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not name.strip() or not provider_name.strip():
            raise AppError("PTA-M23-PROVIDER-1000", "Provider config name and provider_name are required.", 400)
        if api_mode not in API_MODES:
            raise AppError("PTA-M23-PROVIDER-1001", "Invalid provider api_mode.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_groups is not None
            group = uow.provider_groups.get(provider_group_id)
            uow.commit()
        if group is None:
            raise AppError("PTA-M23-GROUP-0404", "Provider group not found.", 404)
        return {
            "provider_group_id": provider_group_id,
            "name": name.strip(),
            "provider_name": provider_name.strip(),
            "api_base_url": api_base_url,
            "api_path": api_path,
            "api_mode": api_mode,
            "network_proxy": network_proxy,
            "enabled": bool(enabled),
            "supports_multiple_keys": bool(supports_multiple_keys),
            "model_list_cache": model_list_cache or [],
            "account_balance": account_balance or {},
            "metadata": metadata or {},
        }

    def preflight_provider_config_mutation(self, provider_config_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_configs is not None
            row = uow.provider_configs.get(provider_config_id)
            uow.commit()
        if row is None:
            raise AppError("PTA-M23-PROVIDER-0404", "Provider config not found.", 404)
        return row

    def preflight_role_assignment(
        self,
        *,
        role_key: str,
        model_instance_id: str,
        scope_type: str = "global",
        scope_id: str | None = None,
        provider_config_id: str | None = None,
        enabled: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if scope_type not in ROLE_SCOPE_TYPES:
            raise AppError("PTA-M23-ASSIGN-1000", "Invalid role assignment scope_type.", 400)
        if scope_type == "global" and scope_id is not None:
            raise AppError("PTA-M23-ASSIGN-1001", "Global role assignments cannot have scope_id.", 400)
        if scope_type != "global" and not scope_id:
            raise AppError("PTA-M23-ASSIGN-1002", "Scoped role assignments require scope_id.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_role_slots is not None
            assert uow.model_role_assignments is not None
            assert uow.model_instances is not None
            assert uow.provider_configs is not None
            slot = uow.model_role_slots.get(role_key)
            model_instance = uow.model_instances.get(model_instance_id)
            provider_config = uow.provider_configs.get(provider_config_id) if provider_config_id is not None else None
            before = uow.model_role_assignments.get_for_scope(
                role_key=role_key,
                scope_type=scope_type,
                scope_id=scope_id,
            )
            uow.commit()
        if slot is None:
            raise AppError("PTA-M23-ROLE-0404", "Model role slot not found.", 404)
        if model_instance is None:
            raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
        if provider_config_id is not None and provider_config is None:
            raise AppError("PTA-M23-PROVIDER-0404", "Provider config not found.", 404)
        self._validate_assignment(slot, model_instance)
        return {
            "before": before or {},
            "apply_payload": {
                "role_key": role_key,
                "model_instance_id": model_instance_id,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "provider_config_id": provider_config_id,
                "enabled": bool(enabled),
                "metadata": metadata or {},
            },
            "proposed_after": {
                "role_key": role_key,
                "model_instance_id": model_instance_id,
                "scope_type": scope_type,
                "scope_id": scope_id,
                "provider_config_id": provider_config_id,
                "enabled": bool(enabled),
                "metadata": metadata or {},
            },
        }

    def preflight_role_assignment_mutation(self, assignment_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_role_assignments is not None
            row = uow.model_role_assignments.get(assignment_id)
            uow.commit()
        if row is None:
            raise AppError("PTA-M23-ASSIGN-0404", "Model role assignment not found.", 404)
        return row

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        action_type = str(item.get("action_type") or "")
        payload = dict(item.get("apply_payload") or {})
        actor_type = str(pending.get("proposed_by_actor_type") or "system")
        actor_id = pending.get("proposed_by_actor_id")
        request_id = pending.get("request_id")
        before_snapshot = dict(item.get("before") or {})
        assert uow.logs is not None

        if action_type == "provider_group.create":
            assert uow.provider_groups is not None
            validated = self.preflight_provider_group_create(
                name=str(payload.get("name") or ""),
                sort_order=int(payload.get("sort_order") or 100),
                is_default=bool(payload.get("is_default", False)),
                metadata=dict(payload.get("metadata") or {}),
            )
            created = uow.provider_groups.create(**validated)
            uow.logs.insert(
                log_type="mutation_log",
                action_type=action_type,
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="provider_groups",
                target_id=str(created["id"]),
                risk_level="yellow",
                after=created,
                request_id=request_id,
                metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"},
            )
            return {"applied": True, "framework": action_type, "provider_group": created}

        if action_type == "provider_config.create":
            assert uow.provider_groups is not None
            assert uow.provider_configs is not None
            name = str(payload.get("name") or "").strip()
            provider_name = str(payload.get("provider_name") or "").strip()
            api_mode = str(payload.get("api_mode") or "chat_completions")
            provider_group_id = str(payload.get("provider_group_id") or "")
            if not name or not provider_name:
                raise AppError("PTA-M23-PROVIDER-1000", "Provider config name and provider_name are required.", 400)
            if api_mode not in API_MODES:
                raise AppError("PTA-M23-PROVIDER-1001", "Invalid provider api_mode.", 400)
            if uow.provider_groups.get(provider_group_id) is None:
                raise AppError("PTA-M23-GROUP-0404", "Provider group not found.", 404)
            created = uow.provider_configs.create(
                provider_group_id=provider_group_id,
                name=name,
                provider_name=provider_name,
                api_base_url=str(payload.get("api_base_url") or ""),
                api_path=str(payload.get("api_path") or ""),
                api_mode=api_mode,
                network_proxy=str(payload.get("network_proxy") or ""),
                enabled=bool(payload.get("enabled", True)),
                supports_multiple_keys=bool(payload.get("supports_multiple_keys", False)),
                model_list_cache=list(payload.get("model_list_cache") or []),
                account_balance=dict(payload.get("account_balance") or {}),
                metadata=dict(payload.get("metadata") or {}),
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type=action_type,
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="provider_configs",
                target_id=str(created["id"]),
                risk_level="yellow",
                after=created,
                request_id=request_id,
                metadata={"pending_change_id": pending["id"], "secret_present_in_log": False},
            )
            return {"applied": True, "framework": action_type, "provider_config": created}

        if action_type in {"provider_config.enable", "provider_config.disable", "provider_config.cache_models"}:
            assert uow.provider_configs is not None
            provider_config_id = str(payload.get("provider_config_id") or item.get("target_id") or "")
            current = uow.provider_configs.get(provider_config_id)
            if current is None:
                raise AppError("PTA-M23-PROVIDER-0404", "Provider config not found.", 404)
            self._assert_not_stale(before_snapshot, current)
            if action_type == "provider_config.cache_models":
                after = uow.provider_configs.cache_model_list(
                    provider_config_id,
                    model_list_cache=list(payload.get("models") or []),
                    account_balance=dict(payload.get("account_balance") or {}),
                )
                log_before = {"model_count": len(current.get("model_list_cache") or [])}
                log_after = {"model_count": len(after.get("model_list_cache") or [])}
            else:
                enabled = action_type == "provider_config.enable"
                after = uow.provider_configs.set_enabled(provider_config_id, enabled=enabled)
                log_before = current
                log_after = after
            uow.logs.insert(
                log_type="mutation_log",
                action_type=action_type,
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="provider_configs",
                target_id=provider_config_id,
                risk_level="yellow",
                before=log_before,
                after=log_after,
                request_id=request_id,
                metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"},
            )
            return {"applied": True, "framework": action_type, "provider_config": after}

        if action_type == "model_role_assignment.upsert":
            assert uow.model_role_slots is not None
            assert uow.model_role_assignments is not None
            assert uow.model_instances is not None
            assert uow.provider_configs is not None
            role_key = str(payload.get("role_key") or "")
            scope_type = str(payload.get("scope_type") or "global")
            scope_id = payload.get("scope_id")
            model_instance_id = str(payload.get("model_instance_id") or "")
            provider_config_id = payload.get("provider_config_id")
            if scope_type not in ROLE_SCOPE_TYPES:
                raise AppError("PTA-M23-ASSIGN-1000", "Invalid role assignment scope_type.", 400)
            if scope_type == "global" and scope_id is not None:
                raise AppError("PTA-M23-ASSIGN-1001", "Global role assignments cannot have scope_id.", 400)
            if scope_type != "global" and not scope_id:
                raise AppError("PTA-M23-ASSIGN-1002", "Scoped role assignments require scope_id.", 400)
            slot = uow.model_role_slots.get(role_key)
            model_instance = uow.model_instances.get(model_instance_id)
            provider_config = uow.provider_configs.get(str(provider_config_id)) if provider_config_id else None
            if slot is None:
                raise AppError("PTA-M23-ROLE-0404", "Model role slot not found.", 404)
            if model_instance is None:
                raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
            if provider_config_id and provider_config is None:
                raise AppError("PTA-M23-PROVIDER-0404", "Provider config not found.", 404)
            self._validate_assignment(slot, model_instance)
            current = uow.model_role_assignments.get_for_scope(
                role_key=role_key,
                scope_type=scope_type,
                scope_id=scope_id,
            )
            self._assert_not_stale(before_snapshot, current or {})
            after = uow.model_role_assignments.upsert(
                role_key=role_key,
                model_instance_id=model_instance_id,
                scope_type=scope_type,
                scope_id=scope_id,
                provider_config_id=str(provider_config_id) if provider_config_id else None,
                enabled=bool(payload.get("enabled", True)),
                metadata=dict(payload.get("metadata") or {}),
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type=action_type,
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="model_role_assignments",
                target_id=str(after["id"]),
                risk_level="yellow",
                before=current,
                after={"assignment": after, "slot": slot, "model_identity": model_instance, "provider_config": provider_config},
                request_id=request_id,
                metadata={
                    "pending_change_id": pending["id"],
                    "changes_model_identity": False,
                    "grants_memory_access": False,
                },
            )
            return {"applied": True, "framework": action_type, "model_role_assignment": after}

        if action_type in {"model_role_assignment.enable", "model_role_assignment.disable"}:
            assert uow.model_role_assignments is not None
            assignment_id = str(payload.get("assignment_id") or item.get("target_id") or "")
            current = uow.model_role_assignments.get(assignment_id)
            if current is None:
                raise AppError("PTA-M23-ASSIGN-0404", "Model role assignment not found.", 404)
            self._assert_not_stale(before_snapshot, current)
            enabled = action_type == "model_role_assignment.enable"
            after = uow.model_role_assignments.set_enabled(assignment_id, enabled=enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type=action_type,
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="model_role_assignments",
                target_id=assignment_id,
                risk_level="yellow",
                before=current,
                after=after,
                request_id=request_id,
                metadata={"pending_change_id": pending["id"], "formal_write_gateway": "perm01"},
            )
            return {"applied": True, "framework": action_type, "model_role_assignment": after}

        raise AppError("PTA-PENDING-1004", "No provider-role applier exists for this change type.", 501)

    @staticmethod
    def _assert_not_stale(expected: dict[str, Any], current: dict[str, Any]) -> None:
        if expected != current:
            raise AppError(
                "PTA-PENDING-STALE-0409",
                "The provider configuration changed after the pending action was proposed.",
                409,
            )

    def _validate_assignment(self, slot: dict[str, Any], model_instance: dict[str, Any]) -> None:
        identity_type = str(model_instance.get("system_identity_type") or "none")
        runtime_role = str(model_instance.get("runtime_role") or "none")
        if identity_type not in SYSTEM_IDENTITY_TYPES:
            raise AppError("PTA-M23-ASSIGN-1003", "Model instance has invalid identity type.", 400)
        allowed_identity_types = set(slot.get("allowed_identity_types") or [])
        allowed_runtime_roles = set(slot.get("allowed_runtime_roles") or [])
        if allowed_identity_types and identity_type not in allowed_identity_types:
            raise AppError(
                "PTA-M23-ASSIGN-1004",
                "Model identity type is not allowed for this role slot.",
                400,
                details={"role_key": slot.get("role_key"), "identity_type": identity_type},
            )
        if allowed_runtime_roles and runtime_role not in allowed_runtime_roles:
            raise AppError(
                "PTA-M23-ASSIGN-1005",
                "Model runtime role is not allowed for this role slot.",
                400,
                details={"role_key": slot.get("role_key"), "runtime_role": runtime_role},
            )
        required_binding = CORE_ROLE_BINDINGS.get(str(slot.get("role_key")))
        if required_binding is not None and model_instance.get("core_ai_binding") != required_binding:
            raise AppError(
                "PTA-M23-ASSIGN-1006",
                "Core AI role slot requires a matching core_ai_binding.",
                400,
                details={"required_core_ai_binding": required_binding},
            )
