"""V42 PERM-01 model instance and Core AI identity API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import require_root_scope
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService

router = APIRouter(tags=["models"])


class ModelInstanceCreateRequest(BaseModel):
    provider_name: str
    upstream_model_id: str
    user_display_name: str
    system_identity_type: str
    runtime_role: str
    owner_scope_type: str
    core_ai_binding: str | None = None
    api_base_url: str = ""
    api_key_ref: str = ""
    owner_space_id: str | None = None
    owner_object_id: str | None = None
    enabled: bool = True
    is_default_for_binding: bool = False
    max_context_messages: int = 40
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    allowed_memory_layers: list[str] = Field(default_factory=list)
    allowed_object_ids: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    capability_policy: dict[str, Any] = Field(default_factory=dict)
    cost_profile: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EnabledRequest(BaseModel):
    enabled: bool


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _propose_model_change(
    *,
    request: Request,
    idempotency_key: str,
    action_type: str,
    operation: str,
    target_id: str | None,
    before: dict[str, Any] | None,
    proposed_after: dict[str, Any],
    apply_payload: dict[str, Any],
) -> dict[str, Any]:
    context = require_root_scope(request)
    return PendingChangeService(get_settings(request)).propose_change(
        change_type=action_type,
        target_type="model_instances",
        target_id=target_id,
        operation=operation,
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": "model-instance",
                "action_type": action_type,
                "target_type": "model_instances",
                "target_id": target_id,
                "is_required": True,
                "before": before or {},
                "proposed_after": proposed_after,
                "apply_payload": apply_payload,
                "metadata": {"source_api": "model_instances"},
            }
        ],
        metadata={"formal_write_gateway": "perm01"},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/api/model-instances")
def list_model_instances(
    request: Request,
    include_disabled: bool = Query(default=False),
    system_identity_type: str | None = Query(default=None),
    core_ai_binding: str | None = Query(default=None),
    owner_scope_type: str | None = Query(default=None),
) -> dict[str, Any]:
    require_root_scope(request)
    service = ModelInstanceService(get_settings(request))
    return {
        "model_instances": service.list_model_instances(
            include_disabled=include_disabled,
            system_identity_type=system_identity_type,
            core_ai_binding=core_ai_binding,
            owner_scope_type=owner_scope_type,
        )
    }


@router.post("/api/model-instances")
def create_model_instance(
    payload: ModelInstanceCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    settings = get_settings(request)
    validator = ModelInstanceService(settings)
    validator._validate_instance_input(
        provider_name=payload.provider_name,
        upstream_model_id=payload.upstream_model_id,
        user_display_name=payload.user_display_name,
        system_identity_type=payload.system_identity_type,
        core_ai_binding=payload.core_ai_binding,
        runtime_role=payload.runtime_role,
        owner_scope_type=payload.owner_scope_type,
        owner_space_id=payload.owner_space_id,
        owner_object_id=payload.owner_object_id,
        enabled=payload.enabled,
        is_default_for_binding=payload.is_default_for_binding,
        max_context_messages=payload.max_context_messages,
        max_input_tokens=payload.max_input_tokens,
        max_output_tokens=payload.max_output_tokens,
    )
    # The generic redactor treats the legacy field name ``api_key_ref`` as a
    # secret. PERM stores only an opaque reference, under a non-secret key.
    apply_payload = {
        "provider_name": payload.provider_name,
        "api_base_url": payload.api_base_url,
        "api_key_ref_id": payload.api_key_ref,
        "upstream_model_id": payload.upstream_model_id,
        "user_display_name": payload.user_display_name,
        "system_identity_type": payload.system_identity_type,
        "core_ai_binding": payload.core_ai_binding,
        "runtime_role": payload.runtime_role,
        "owner_scope_type": payload.owner_scope_type,
        "owner_space_id": payload.owner_space_id,
        "owner_object_id": payload.owner_object_id,
        "enabled": payload.enabled,
        "is_default_for_binding": payload.is_default_for_binding,
        "max_context_messages": payload.max_context_messages,
        "max_input_tokens": payload.max_input_tokens,
        "max_output_tokens": payload.max_output_tokens,
        "allowed_memory_layers": payload.allowed_memory_layers,
        "allowed_object_ids": payload.allowed_object_ids,
        "allowed_tools": payload.allowed_tools,
        "capability_policy": payload.capability_policy,
        "cost_profile": payload.cost_profile,
        "metadata": payload.metadata,
    }
    return _propose_model_change(
        request=request,
        idempotency_key=idempotency_key,
        action_type="model_instance.create",
        operation="model_instance.create",
        target_id=None,
        before=None,
        proposed_after={key: value for key, value in apply_payload.items() if key != "api_key_ref_id"},
        apply_payload=apply_payload,
    )


@router.get("/api/model-instances/{model_instance_id}")
def get_model_instance(model_instance_id: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = ModelInstanceService(get_settings(request))
    return {"model_instance": service.get_model_instance(model_instance_id)}


def _propose_enabled(
    *,
    model_instance_id: str,
    enabled: bool,
    request: Request,
    idempotency_key: str,
) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    before = service.get_model_instance(model_instance_id)
    operation = "model_instance.enable" if enabled else "model_instance.disable"
    return _propose_model_change(
        request=request,
        idempotency_key=idempotency_key,
        action_type=operation,
        operation=operation,
        target_id=model_instance_id,
        before=before,
        proposed_after={**before, "enabled": enabled},
        apply_payload={"model_instance_id": model_instance_id, "enabled": enabled},
    )


@router.patch("/api/model-instances/{model_instance_id}/enable")
def enable_model_instance(
    model_instance_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_enabled(
        model_instance_id=model_instance_id,
        enabled=True,
        request=request,
        idempotency_key=idempotency_key,
    )


@router.patch("/api/model-instances/{model_instance_id}/disable")
def disable_model_instance(
    model_instance_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_enabled(
        model_instance_id=model_instance_id,
        enabled=False,
        request=request,
        idempotency_key=idempotency_key,
    )


@router.patch("/api/model-instances/{model_instance_id}/enabled")
def set_model_instance_enabled(
    model_instance_id: str,
    payload: EnabledRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_enabled(
        model_instance_id=model_instance_id,
        enabled=payload.enabled,
        request=request,
        idempotency_key=idempotency_key,
    )


@router.post("/api/model-instances/{model_instance_id}/make-default")
def make_default_model_instance(
    model_instance_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    before = service.get_model_instance(model_instance_id)
    return _propose_model_change(
        request=request,
        idempotency_key=idempotency_key,
        action_type="model_instance.make_default",
        operation="model_instance.default_switch",
        target_id=model_instance_id,
        before=before,
        proposed_after={**before, "is_default_for_binding": True},
        apply_payload={"model_instance_id": model_instance_id},
    )


@router.get("/api/model-instances/{model_instance_id}/capabilities")
def get_model_instance_capabilities(model_instance_id: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = ModelInstanceService(get_settings(request))
    return {"capability_result": service.calculate_capabilities(model_instance_id)}


@router.get("/api/core-ai-identities", operation_id="list_registered_core_ai_identities")
def list_core_ai_identities(request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = ModelInstanceService(get_settings(request))
    return {"core_ai_identities": service.list_core_ai_identities()}


@router.get("/api/core-ai-identities/{core_ai_type}")
def get_core_ai_identity(core_ai_type: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = ModelInstanceService(get_settings(request))
    return {"core_ai_identity": service.get_core_ai_identity(core_ai_type)}
