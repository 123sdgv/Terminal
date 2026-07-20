"""M16 compression worker routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.compression_worker_service import CompressionWorkerService

router = APIRouter(tags=["compression-workers"])


class CompressionConfigCreateRequest(BaseModel):
    model_instance_id: str
    config_key: str
    name: str
    runtime_role: str
    task_type: str
    prompt_template: str = ""
    output_schema: dict[str, Any] = Field(default_factory=dict)
    temperature: float = 0.0
    max_tokens: int = 600
    timeout_seconds: float = 25.0
    fallback_strategy: str = "skip_compression"
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class CompressionConfigPatchRequest(BaseModel):
    name: str | None = None
    prompt_template: str | None = None
    output_schema: dict[str, Any] | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    timeout_seconds: float | None = None
    fallback_strategy: str | None = None
    enabled: bool | None = None
    metadata: dict[str, Any] | None = None


class CompressionRunRequest(BaseModel):
    input_payload: dict[str, Any] = Field(default_factory=dict)
    source_refs: list[str] = Field(default_factory=list)
    raw_output_text: str | None = None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/compression-workers/configs")
def list_compression_configs(
    request: Request,
    include_disabled: bool = Query(default=False),
    runtime_role: str | None = Query(default=None),
    task_type: str | None = Query(default=None),
    model_instance_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return CompressionWorkerService(get_settings(request)).list_configs(
        include_disabled=include_disabled,
        runtime_role=runtime_role,
        task_type=task_type,
        model_instance_id=model_instance_id,
    )


@router.post("/api/compression-workers/configs")
def create_compression_config(payload: CompressionConfigCreateRequest, request: Request) -> dict[str, Any]:
    config = CompressionWorkerService(get_settings(request)).create_config(
        model_instance_id=payload.model_instance_id,
        config_key=payload.config_key,
        name=payload.name,
        runtime_role=payload.runtime_role,
        task_type=payload.task_type,
        prompt_template=payload.prompt_template,
        output_schema=payload.output_schema,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
        timeout_seconds=payload.timeout_seconds,
        fallback_strategy=payload.fallback_strategy,
        enabled=payload.enabled,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )
    return {"compression_config": config}


@router.get("/api/compression-workers/configs/{config_id}")
def get_compression_config(config_id: str, request: Request) -> dict[str, Any]:
    return {"compression_config": CompressionWorkerService(get_settings(request)).get_config(config_id)}


@router.patch("/api/compression-workers/configs/{config_id}")
def update_compression_config(config_id: str, payload: CompressionConfigPatchRequest, request: Request) -> dict[str, Any]:
    config = CompressionWorkerService(get_settings(request)).update_config(
        config_id,
        payload.model_dump(exclude_unset=True),
        request_id=str(request.state.request_id),
    )
    return {"compression_config": config}


@router.patch("/api/compression-workers/configs/{config_id}/enable")
def enable_compression_config(config_id: str, request: Request) -> dict[str, Any]:
    config = CompressionWorkerService(get_settings(request)).update_config(config_id, {"enabled": True}, request_id=str(request.state.request_id))
    return {"compression_config": config}


@router.patch("/api/compression-workers/configs/{config_id}/disable")
def disable_compression_config(config_id: str, request: Request) -> dict[str, Any]:
    config = CompressionWorkerService(get_settings(request)).update_config(config_id, {"enabled": False}, request_id=str(request.state.request_id))
    return {"compression_config": config}


@router.post("/api/compression-workers/configs/{config_id}/run")
def run_compression_task(config_id: str, payload: CompressionRunRequest, request: Request) -> dict[str, Any]:
    return CompressionWorkerService(get_settings(request)).run_task(
        config_id=config_id,
        input_payload=payload.input_payload,
        source_refs=payload.source_refs,
        raw_output_text=payload.raw_output_text,
        request_id=str(request.state.request_id),
    )


@router.post("/api/compression-workers/validate-output")
def validate_compression_output(payload: CompressionRunRequest, request: Request) -> dict[str, Any]:
    # Validation-only endpoint uses an ephemeral in-memory task shape by routing through a disabled-free service call is intentionally omitted.
    # Use /configs/{config_id}/run for persisted validation/audit records.
    return {"message": "Use /api/compression-workers/configs/{config_id}/run to persist validation and audit logs."}
