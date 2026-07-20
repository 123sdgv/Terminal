"""M23 provider and model-role settings routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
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


@router.get("/api/provider-role-registry/overview")
def get_provider_role_overview(request: Request) -> dict[str, Any]:
    return ProviderRoleService(get_settings(request)).overview()


@router.get("/api/provider-groups")
def list_provider_groups(request: Request) -> dict[str, Any]:
    return {"provider_groups": ProviderRoleService(get_settings(request)).list_provider_groups()}


@router.post("/api/provider-groups")
def create_provider_group(payload: ProviderGroupCreateRequest, request: Request) -> dict[str, Any]:
    return {
        "provider_group": ProviderRoleService(get_settings(request)).create_provider_group(
            name=payload.name,
            sort_order=payload.sort_order,
            is_default=payload.is_default,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.get("/api/provider-configs")
def list_provider_configs(
    request: Request,
    include_disabled: bool = Query(default=False),
    provider_group_id: str | None = Query(default=None),
    provider_name: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "provider_configs": ProviderRoleService(get_settings(request)).list_provider_configs(
            include_disabled=include_disabled,
            provider_group_id=provider_group_id,
            provider_name=provider_name,
        )
    }


@router.post("/api/provider-configs")
def create_provider_config(payload: ProviderConfigCreateRequest, request: Request) -> dict[str, Any]:
    return {
        "provider_config": ProviderRoleService(get_settings(request)).create_provider_config(
            provider_group_id=payload.provider_group_id,
            name=payload.name,
            provider_name=payload.provider_name,
            api_base_url=payload.api_base_url,
            api_path=payload.api_path,
            api_mode=payload.api_mode,
            network_proxy=payload.network_proxy,
            enabled=payload.enabled,
            supports_multiple_keys=payload.supports_multiple_keys,
            model_list_cache=payload.model_list_cache,
            account_balance=payload.account_balance,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/api/provider-configs/{provider_config_id}/enabled")
def set_provider_config_enabled(provider_config_id: str, payload: EnabledRequest, request: Request) -> dict[str, Any]:
    return {
        "provider_config": ProviderRoleService(get_settings(request)).set_provider_config_enabled(
            provider_config_id=provider_config_id,
            enabled=payload.enabled,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/api/provider-configs/{provider_config_id}/model-cache")
def cache_provider_models(provider_config_id: str, payload: ProviderModelCacheRequest, request: Request) -> dict[str, Any]:
    return {
        "provider_config": ProviderRoleService(get_settings(request)).cache_provider_models(
            provider_config_id=provider_config_id,
            models=payload.models,
            account_balance=payload.account_balance,
            request_id=str(request.state.request_id),
        )
    }


@router.get("/api/model-role-slots")
def list_model_role_slots(
    request: Request,
    include_disabled: bool = Query(default=False),
    role_category: str | None = Query(default=None),
) -> dict[str, Any]:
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
    return {
        "model_role_assignments": ProviderRoleService(get_settings(request)).list_role_assignments(
            include_disabled=include_disabled,
            role_key=role_key,
            scope_type=scope_type,
            scope_id=scope_id,
        )
    }


@router.post("/api/model-role-assignments")
def assign_model_role(payload: ModelRoleAssignRequest, request: Request) -> dict[str, Any]:
    return {
        "model_role_assignment": ProviderRoleService(get_settings(request)).assign_model_role(
            role_key=payload.role_key,
            model_instance_id=payload.model_instance_id,
            scope_type=payload.scope_type,
            scope_id=payload.scope_id,
            provider_config_id=payload.provider_config_id,
            enabled=payload.enabled,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/api/model-role-assignments/{assignment_id}/enabled")
def set_model_role_assignment_enabled(assignment_id: str, payload: EnabledRequest, request: Request) -> dict[str, Any]:
    return {
        "model_role_assignment": ProviderRoleService(get_settings(request)).set_role_assignment_enabled(
            assignment_id=assignment_id,
            enabled=payload.enabled,
            request_id=str(request.state.request_id),
        )
    }
