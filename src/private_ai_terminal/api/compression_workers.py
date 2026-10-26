"""M16 compression worker routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import require_root_scope
from private_ai_terminal.services.compression_worker_service import CompressionWorkerService
from private_ai_terminal.services.pending_change_service import PendingChangeService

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
    require_root_scope(request)
    return CompressionWorkerService(get_settings(request)).list_configs(
        include_disabled=include_disabled,
        runtime_role=runtime_role,
        task_type=task_type,
        model_instance_id=model_instance_id,
    )


@router.post("/api/compression-workers/configs")
def create_compression_config(
    payload: CompressionConfigCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    apply_payload = CompressionWorkerService(settings).preflight_config_create(**payload.model_dump())
    return PendingChangeService(settings).propose_change(
        change_type="compression_config.create",
        target_type="local_compression_configs",
        target_id=None,
        operation="compression_config.create",
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "compression-config",
            "action_type": "compression_config.create",
            "target_type": "local_compression_configs",
            "target_id": None,
            "is_required": True,
            "before": {},
            "proposed_after": apply_payload,
            "apply_payload": apply_payload,
            "metadata": {"source_api": "compression_workers"},
        }],
        metadata={"formal_write_gateway": "perm01", "compression_run_workflow_unchanged": True},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/api/compression-workers/configs/{config_id}")
def get_compression_config(config_id: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    return {"compression_config": CompressionWorkerService(get_settings(request)).get_config(config_id)}


def _propose_compression_update(
    *,
    config_id: str,
    patch: dict[str, Any],
    request: Request,
    idempotency_key: str,
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    before, safe_patch = CompressionWorkerService(settings).preflight_config_update(config_id, patch)
    return PendingChangeService(settings).propose_change(
        change_type="compression_config.update",
        target_type="local_compression_configs",
        target_id=config_id,
        operation="compression_config.update",
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "compression-config-update",
            "action_type": "compression_config.update",
            "target_type": "local_compression_configs",
            "target_id": config_id,
            "is_required": True,
            "before": before,
            "proposed_after": {**before, **safe_patch},
            "apply_payload": {"config_id": config_id, "patch": safe_patch},
            "metadata": {"source_api": "compression_workers"},
        }],
        metadata={"formal_write_gateway": "perm01"},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.patch("/api/compression-workers/configs/{config_id}")
def update_compression_config(
    config_id: str,
    payload: CompressionConfigPatchRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_compression_update(
        config_id=config_id,
        patch=payload.model_dump(exclude_unset=True),
        request=request,
        idempotency_key=idempotency_key,
    )


@router.patch("/api/compression-workers/configs/{config_id}/enable")
def enable_compression_config(
    config_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_compression_update(config_id=config_id, patch={"enabled": True}, request=request, idempotency_key=idempotency_key)


@router.patch("/api/compression-workers/configs/{config_id}/disable")
def disable_compression_config(
    config_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _propose_compression_update(config_id=config_id, patch={"enabled": False}, request=request, idempotency_key=idempotency_key)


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
