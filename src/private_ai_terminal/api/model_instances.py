"""M04 model instance and Core AI identity API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.model_instance_service import ModelInstanceService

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


@router.get("/api/model-instances")
def list_model_instances(
    request: Request,
    include_disabled: bool = Query(default=False),
    system_identity_type: str | None = Query(default=None),
    core_ai_binding: str | None = Query(default=None),
    owner_scope_type: str | None = Query(default=None),
) -> dict[str, Any]:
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
def create_model_instance(payload: ModelInstanceCreateRequest, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {
        "model_instance": service.create_model_instance(
            provider_name=payload.provider_name,
            api_base_url=payload.api_base_url,
            api_key_ref=payload.api_key_ref,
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
            allowed_memory_layers=payload.allowed_memory_layers,
            allowed_object_ids=payload.allowed_object_ids,
            allowed_tools=payload.allowed_tools,
            capability_policy=payload.capability_policy,
            cost_profile=payload.cost_profile,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.get("/api/model-instances/{model_instance_id}")
def get_model_instance(model_instance_id: str, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {"model_instance": service.get_model_instance(model_instance_id)}


@router.patch("/api/model-instances/{model_instance_id}/enable")
def enable_model_instance(model_instance_id: str, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {
        "model_instance": service.set_enabled(
            model_instance_id=model_instance_id,
            enabled=True,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/api/model-instances/{model_instance_id}/disable")
def disable_model_instance(model_instance_id: str, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {
        "model_instance": service.set_enabled(
            model_instance_id=model_instance_id,
            enabled=False,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/api/model-instances/{model_instance_id}/enabled")
def set_model_instance_enabled(
    model_instance_id: str,
    payload: EnabledRequest,
    request: Request,
) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {
        "model_instance": service.set_enabled(
            model_instance_id=model_instance_id,
            enabled=payload.enabled,
            request_id=str(request.state.request_id),
        )
    }


@router.post("/api/model-instances/{model_instance_id}/make-default")
def make_default_model_instance(model_instance_id: str, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {
        "model_instance": service.make_default_for_binding(
            model_instance_id=model_instance_id,
            request_id=str(request.state.request_id),
        )
    }


@router.get("/api/model-instances/{model_instance_id}/capabilities")
def get_model_instance_capabilities(model_instance_id: str, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {"capability_result": service.calculate_capabilities(model_instance_id)}


@router.get("/api/core-ai-identities", operation_id="list_registered_core_ai_identities")
def list_core_ai_identities(request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {"core_ai_identities": service.list_core_ai_identities()}


@router.get("/api/core-ai-identities/{core_ai_type}")
def get_core_ai_identity(core_ai_type: str, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    return {"core_ai_identity": service.get_core_ai_identity(core_ai_type)}
