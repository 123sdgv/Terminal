"""V42 PERM-01 provider and model-role settings routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import require_root_scope
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.provider_role_service import ProviderRoleService

router = APIRouter(tags=["provider-roles"])


class ProviderGroupCreateRequest(BaseModel):
    name: str
    sort_order: int = 100
    is_default: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderConfigCreateRequest(BaseModel):
    provider_group_id: str
    name: str
    provider_name: str
    api_base_url: str = ""
    api_path: str = ""
    api_mode: str = "chat_completions"
    network_proxy: str = ""
    enabled: bool = True
    supports_multiple_keys: bool = False
    model_list_cache: list[dict[str, Any]] = Field(default_factory=list)
    account_balance: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EnabledRequest(BaseModel):
    enabled: bool


class ProviderModelCacheRequest(BaseModel):
    models: list[dict[str, Any]] = Field(default_factory=list)
    account_balance: dict[str, Any] = Field(default_factory=dict)


class ModelRoleAssignRequest(BaseModel):
    role_key: str
    model_instance_id: str
    scope_type: str = "global"
    scope_id: str | None = None
    provider_config_id: str | None = None
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _root(request: Request):
    return require_root_scope(request)


def _propose(
    *,
    request: Request,
    idempotency_key: str,
    change_type: str,
    target_type: str,
    target_id: str | None,
    operation: str,
    item_key: str,
    before: dict[str, Any] | None,
    proposed_after: dict[str, Any],
    apply_payload: dict[str, Any],
) -> dict[str, Any]:
    context = _root(request)
    return PendingChangeService(get_settings(request)).propose_change(
        change_type=change_type,
        target_type=target_type,
        target_id=target_id,
        operation=operation,
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": item_key,
                "action_type": change_type,
                "target_type": target_type,
                "target_id": target_id,
                "is_required": True,
                "before": before or {},
                "proposed_after": proposed_after,
                "apply_payload": apply_payload,
                "metadata": {"source_api": "provider_roles"},
            }
        ],
        metadata={"formal_write_gateway": "perm01", "configuration_domain": "provider_roles"},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/api/provider-role-registry/overview")
def get_provider_role_overview(request: Request) -> dict[str, Any]:
    _root(request)
    return ProviderRoleService(get_settings(request)).overview()


@router.get("/api/provider-groups")
def list_provider_groups(request: Request) -> dict[str, Any]:
    _root(request)
    return {"provider_groups": ProviderRoleService(get_settings(request)).list_provider_groups()}


@router.post("/api/provider-groups")
def create_provider_group(
    payload: ProviderGroupCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = ProviderRoleService(get_settings(request))
    apply_payload = service.preflight_provider_group_create(
        name=payload.name,
        sort_order=payload.sort_order,
        is_default=payload.is_default,
        metadata=payload.metadata,
    )
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        change_type="provider_group.create",
        target_type="provider_groups",
        target_id=None,
        operation="provider_group.create",
        item_key="provider-group",
        before=None,
        proposed_after=apply_payload,
        apply_payload=apply_payload,
    )


@router.get("/api/provider-configs")
def list_provider_configs(
    request: Request,
    include_disabled: bool = Query(default=False),
    provider_group_id: str | None = Query(default=None),
    provider_name: str | None = Query(default=None),
) -> dict[str, Any]:
    _root(request)
    return {
        "provider_configs": ProviderRoleService(get_settings(request)).list_provider_configs(
            include_disabled=include_disabled,
            provider_group_id=provider_group_id,
            provider_name=provider_name,
        )
    }


@router.post("/api/provider-configs")
def create_provider_config(
    payload: ProviderConfigCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = ProviderRoleService(get_settings(request))
    apply_payload = service.preflight_provider_config_create(**payload.model_dump())
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        change_type="provider_config.create",
        target_type="provider_configs",
        target_id=None,
        operation="provider_config.create",
        item_key="provider-config",
        before=None,
        proposed_after=apply_payload,
        apply_payload=apply_payload,
    )


@router.patch("/api/provider-configs/{provider_config_id}/enabled")
def set_provider_config_enabled(
    provider_config_id: str,
    payload: EnabledRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = ProviderRoleService(get_settings(request))
    before = service.preflight_provider_config_mutation(provider_config_id)
    action = "provider_config.enable" if payload.enabled else "provider_config.disable"
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        change_type=action,
        target_type="provider_configs",
        target_id=provider_config_id,
        operation=action,
        item_key="provider-config-enabled",
        before=before,
        proposed_after={**before, "enabled": payload.enabled},
        apply_payload={"provider_config_id": provider_config_id},
    )


@router.patch("/api/provider-configs/{provider_config_id}/model-cache")
def cache_provider_models(
    provider_config_id: str,
    payload: ProviderModelCacheRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = ProviderRoleService(get_settings(request))
    before = service.preflight_provider_config_mutation(provider_config_id)
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        change_type="provider_config.cache_models",
        target_type="provider_configs",
        target_id=provider_config_id,
        operation="provider_config.cache_models",
        item_key="provider-model-cache",
        before=before,
        proposed_after={
            **before,
            "model_list_cache": payload.models,
            "account_balance": payload.account_balance,
        },
        apply_payload={
            "provider_config_id": provider_config_id,
            "models": payload.models,
            "account_balance": payload.account_balance,
        },
    )


@router.get("/api/model-role-slots")
def list_model_role_slots(
    request: Request,
    include_disabled: bool = Query(default=False),
    role_category: str | None = Query(default=None),
) -> dict[str, Any]:
    _root(request)
    return {
        "model_role_slots": ProviderRoleService(get_settings(request)).list_role_slots(
            include_disabled=include_disabled,
            role_category=role_category,
        )
    }


@router.get("/api/model-role-assignments")
def list_model_role_assignments(
    request: Request,
    include_disabled: bool = Query(default=False),
    role_key: str | None = Query(default=None),
    scope_type: str | None = Query(default=None),
    scope_id: str | None = Query(default=None),
) -> dict[str, Any]:
    _root(request)
    return {
        "model_role_assignments": ProviderRoleService(get_settings(request)).list_role_assignments(
            include_disabled=include_disabled,
            role_key=role_key,
            scope_type=scope_type,
            scope_id=scope_id,
        )
    }


@router.post("/api/model-role-assignments")
def assign_model_role(
    payload: ModelRoleAssignRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = ProviderRoleService(get_settings(request))
    preflight = service.preflight_role_assignment(**payload.model_dump())
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        change_type="model_role_assignment.upsert",
        target_type="model_role_assignments",
        target_id=None,
        operation="model_role_assignment.upsert",
        item_key="model-role-assignment",
        before=preflight["before"],
        proposed_after=preflight["proposed_after"],
        apply_payload=preflight["apply_payload"],
    )


@router.patch("/api/model-role-assignments/{assignment_id}/enabled")
def set_model_role_assignment_enabled(
    assignment_id: str,
    payload: EnabledRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = ProviderRoleService(get_settings(request))
    before = service.preflight_role_assignment_mutation(assignment_id)
    action = "model_role_assignment.enable" if payload.enabled else "model_role_assignment.disable"
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        change_type=action,
        target_type="model_role_assignments",
        target_id=assignment_id,
        operation=action,
        item_key="model-role-assignment-enabled",
        before=before,
        proposed_after={**before, "enabled": payload.enabled},
        apply_payload={"assignment_id": assignment_id},
    )
