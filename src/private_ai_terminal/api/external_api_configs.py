"""M15 room-level external API config routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.external_api_config_service import ExternalApiConfigService
from private_ai_terminal.services.external_output_service import ExternalOutputService

router = APIRouter(tags=["external-api-configs"])


class ExternalApiConfigCreateRequest(BaseModel):
    space_id: str
    provider_name: str
    upstream_model_id: str
    user_display_name: str
    system_identity_type: str = "room_external_model"
    runtime_role: str = "creative_assistant"
    scope_type: str = "app_room_scoped"
    scope_space_id: str
    api_base_url: str = ""
    api_key_ref: str = ""
    scope_object_id: str | None = None
    enabled: bool = True
    max_context_messages: int = 40
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    allowed_memory_layers: list[str] = Field(default_factory=list)
    allowed_object_ids: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None


class ExternalApiConfigPatchRequest(BaseModel):
    api_base_url: str | None = None
    api_key_ref: str | None = None
    user_display_name: str | None = None
    enabled: bool | None = None
    max_context_messages: int | None = None
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    allowed_memory_layers: list[str] | None = None
    allowed_object_ids: list[str] | None = None
    allowed_tools: list[str] | None = None
    metadata: dict[str, Any] | None = None
    idempotency_key: str | None = None


class ExternalEnabledRequest(BaseModel):
    enabled: bool


class ExternalOutputRecordRequest(BaseModel):
    model_instance_id: str
    external_api_config_id: str | None = None
    provider_invocation_record_id: str | None = None
    conversation_id: str | None = None
    branch_id: str | None = None
    message_id: str | None = None
    output_kind: str = "assistant_raw"
    raw_output_snapshot: dict[str, Any] = Field(default_factory=dict)


class ExternalOutputExportSuggestRequest(BaseModel):
    summary_text: str
    source_core_ai_type: str | None = None
    target_core_ai_type: str | None = None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/external-api-configs")
def list_external_api_configs(
    request: Request,
    space_id: str | None = Query(default=None),
    include_disabled: bool = Query(default=False),
    system_identity_type: str | None = Query(default=None),
    scope_type: str | None = Query(default=None),
) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).list_configs(
        space_id=space_id,
        include_disabled=include_disabled,
        system_identity_type=system_identity_type,
        scope_type=scope_type,
        request_context=get_request_context(request),
    )


@router.post("/api/external-api-configs")
def create_external_api_config(
    payload: ExternalApiConfigCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).propose_create_config(
        payload=payload.model_dump(exclude={"idempotency_key"}),
        idempotency_key=idempotency_key,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.get("/api/external-api-configs/{config_id}")
def get_external_api_config(config_id: str, request: Request) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).get_config(
        config_id, request_context=get_request_context(request), mutation=False
    )


@router.patch("/api/external-api-configs/{config_id}")
def update_external_api_config(
    config_id: str,
    payload: ExternalApiConfigPatchRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).propose_update_config(
        config_id=config_id,
        patch=payload.model_dump(exclude_unset=True, exclude={"idempotency_key"}),
        idempotency_key=idempotency_key,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.patch("/api/external-api-configs/{config_id}/enable")
def enable_external_api_config(
    config_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).propose_enabled(
        config_id=config_id,
        enabled=True,
        idempotency_key=idempotency_key,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.patch("/api/external-api-configs/{config_id}/disable")
def disable_external_api_config(
    config_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).propose_enabled(
        config_id=config_id,
        enabled=False,
        idempotency_key=idempotency_key,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.patch("/api/external-api-configs/{config_id}/enabled")
def set_external_api_config_enabled(
    config_id: str,
    payload: ExternalEnabledRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).propose_enabled(
        config_id=config_id,
        enabled=payload.enabled,
        idempotency_key=idempotency_key,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/api/external-api-configs/{config_id}/test-connection")
def test_external_api_config_connection(config_id: str, request: Request) -> dict[str, Any]:
    return ExternalApiConfigService(get_settings(request)).test_connection(
        config_id=config_id,
        request_id=str(request.state.request_id),
        request_context=get_request_context(request),
    )


@router.post("/api/external-model-outputs")
def record_external_model_output(payload: ExternalOutputRecordRequest, request: Request) -> dict[str, Any]:
    output = ExternalOutputService(get_settings(request)).record_output(
        model_instance_id=payload.model_instance_id,
        external_api_config_id=payload.external_api_config_id,
        provider_invocation_record_id=payload.provider_invocation_record_id,
        conversation_id=payload.conversation_id,
        branch_id=payload.branch_id,
        message_id=payload.message_id,
        output_kind=payload.output_kind,
        raw_output_snapshot=payload.raw_output_snapshot,
        request_id=str(request.state.request_id),
        request_context=get_request_context(request),
    )
    return {"external_model_output": output}


@router.post("/api/external-model-outputs/{output_id}/export-suggest")
def suggest_external_model_output_export(output_id: str, payload: ExternalOutputExportSuggestRequest, request: Request) -> dict[str, Any]:
    return ExternalOutputService(get_settings(request)).suggest_export_to_core(
        external_model_output_id=output_id,
        summary_text=payload.summary_text,
        source_core_ai_type=payload.source_core_ai_type,
        target_core_ai_type=payload.target_core_ai_type,
        request_id=str(request.state.request_id),
        request_context=get_request_context(request),
    )
