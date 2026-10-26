"""M28 image and voice entry API routes."""

from __future__ import annotations

from typing import Any
import base64
import binascii

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context, require_root_scope
from private_ai_terminal.services.media_service import MediaService
from private_ai_terminal.services.pending_change_service import PendingChangeService

router = APIRouter(tags=["media-workspace"])


class MediaConfigCreateRequest(BaseModel):
    project_id: str | None = None
    tool_kind: str
    name: str
    provider_name: str = "manual"
    api_base_url: str = ""
    api_key_ref: str | None = None
    enabled: bool = True
    requires_confirmation: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class EnabledPatchRequest(BaseModel):
    enabled: bool


class MediaAssetCreateRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    asset_kind: str
    display_name: str
    original_filename: str = ""
    mime_type: str = ""
    size_bytes: int = 0
    checksum_sha256: str = ""
    storage_ref: str = ""
    storage_status: str = "registered"
    content_summary: str = ""
    text_excerpt: str = ""
    context_enabled: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class MediaAssetUploadRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    asset_kind: str
    display_name: str
    original_filename: str = ""
    mime_type: str = "application/octet-stream"
    content_base64: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AssetContextPatchRequest(BaseModel):
    context_enabled: bool


class MediaTaskCreateRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    task_kind: str
    provider_config_id: str | None = None
    input_asset_id: str | None = None
    prompt_text: str = ""
    result_text: str = ""
    result: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TrustedMediaTaskExecuteRequest(BaseModel):
    space_id: str
    turn_id: str
    model_instance_id: str
    project_id: str | None = None
    conversation_id: str | None = None
    task_kind: str
    provider_config_id: str
    input_asset_id: str | None = None
    prompt_text: str = Field(default="", max_length=20_000)


class MediaTaskConfirmRequest(BaseModel):
    create_output_asset: bool = True


class MediaTaskRejectRequest(BaseModel):
    reason: str = "Rejected by user."


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/media-workspace/overview")
def get_media_workspace_overview(request: Request) -> dict[str, Any]:
    require_root_scope(request)
    return MediaService(get_settings(request)).overview()


@router.get("/api/media-configs")
def list_media_configs(
    request: Request,
    project_id: str | None = Query(default=None),
    tool_kind: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    require_root_scope(request)
    return {
        "media_tool_configs": MediaService(get_settings(request)).list_configs(
            project_id=project_id,
            tool_kind=tool_kind,
            enabled=enabled,
        )
    }


@router.post("/api/media-configs")
def create_media_config(
    payload: MediaConfigCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    apply_payload = MediaService(settings).preflight_config_create(
        project_id=payload.project_id,
        tool_kind=payload.tool_kind,
        name=payload.name,
        provider_name=payload.provider_name,
        api_base_url=payload.api_base_url,
        api_key_ref_id=payload.api_key_ref,
        enabled=payload.enabled,
        requires_confirmation=payload.requires_confirmation,
        metadata=payload.metadata,
    )
    proposed_after = {key: value for key, value in apply_payload.items() if key != "api_key_ref_id"}
    return PendingChangeService(settings).propose_change(
        change_type="media_config.create",
        target_type="media_tool_configs",
        target_id=None,
        operation="media_config.create",
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "media-config",
            "action_type": "media_config.create",
            "target_type": "media_tool_configs",
            "target_id": None,
            "is_required": True,
            "before": {},
            "proposed_after": proposed_after,
            "apply_payload": apply_payload,
            "metadata": {"source_api": "media_workspace"},
        }],
        metadata={"formal_write_gateway": "perm01", "specialized_media_task_workflow_unchanged": True},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.patch("/api/media-configs/{config_id}/enabled")
def set_media_config_enabled(
    config_id: str,
    payload: EnabledPatchRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    from private_ai_terminal.services.pending_change_service import _canonical_hash

    context = require_root_scope(request)
    settings = get_settings(request)
    before = MediaService(settings).preflight_config_mutation(config_id)
    action = "media_config.enable" if payload.enabled else "media_config.disable"
    return PendingChangeService(settings).propose_change(
        change_type=action,
        target_type="media_tool_configs",
        target_id=config_id,
        operation=action,
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "media-config-enabled",
            "action_type": action,
            "target_type": "media_tool_configs",
            "target_id": config_id,
            "is_required": True,
            "before": before,
            "proposed_after": {**before, "enabled": payload.enabled},
            "apply_payload": {"config_id": config_id, "expected_before_hash": _canonical_hash(before)},
            "metadata": {"source_api": "media_workspace"},
        }],
        metadata={"formal_write_gateway": "perm01"},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/api/media-assets")
def list_media_assets(
    request: Request,
    project_id: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    asset_kind: str | None = Query(default=None),
    context_enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "media_assets": MediaService(get_settings(request)).list_assets(
            project_id=project_id,
            conversation_id=conversation_id,
            asset_kind=asset_kind,
            context_enabled=context_enabled,
        )
    }


@router.post("/api/media-assets")
def create_media_asset(payload: MediaAssetCreateRequest, request: Request) -> dict[str, Any]:
    return MediaService(get_settings(request)).register_asset(
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        asset_kind=payload.asset_kind,
        display_name=payload.display_name,
        original_filename=payload.original_filename,
        mime_type=payload.mime_type,
        size_bytes=payload.size_bytes,
        checksum_sha256=payload.checksum_sha256,
        storage_ref=payload.storage_ref,
        storage_status=payload.storage_status,
        content_summary=payload.content_summary,
        text_excerpt=payload.text_excerpt,
        context_enabled=payload.context_enabled,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/media-assets/upload")
def upload_media_asset(payload: MediaAssetUploadRequest, request: Request) -> dict[str, Any]:
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        from private_ai_terminal.domain.errors import AppError

        raise AppError("PTA-MEDIA01-ASSET-1004", "content_base64 is invalid.", 400) from exc
    return MediaService(get_settings(request)).upload_asset_content(
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        asset_kind=payload.asset_kind,
        display_name=payload.display_name,
        original_filename=payload.original_filename,
        mime_type=payload.mime_type,
        content=content,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.patch("/api/media-assets/{asset_id}/context")
def set_media_asset_context(asset_id: str, payload: AssetContextPatchRequest, request: Request) -> dict[str, Any]:
    return MediaService(get_settings(request)).set_asset_context_enabled(
        asset_id=asset_id,
        context_enabled=payload.context_enabled,
        request_id=str(request.state.request_id),
    )


@router.get("/api/media-tasks")
def list_media_tasks(
    request: Request,
    project_id: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    task_kind: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "media_tasks": MediaService(get_settings(request)).list_tasks(
            project_id=project_id,
            conversation_id=conversation_id,
            task_kind=task_kind,
            status=status,
        )
    }


@router.post("/api/media-tasks")
def create_media_task(payload: MediaTaskCreateRequest, request: Request) -> dict[str, Any]:
    return MediaService(get_settings(request)).create_task(
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        task_kind=payload.task_kind,
        provider_config_id=payload.provider_config_id,
        input_asset_id=payload.input_asset_id,
        prompt_text=payload.prompt_text,
        result_text=payload.result_text,
        result=payload.result,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/media-tasks/execute")
def execute_trusted_media_task(payload: TrustedMediaTaskExecuteRequest, request: Request) -> dict[str, Any]:
    return MediaService(get_settings(request)).execute_trusted_task(
        space_id=payload.space_id,
        turn_id=payload.turn_id,
        model_instance_id=payload.model_instance_id,
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        task_kind=payload.task_kind,
        provider_config_id=payload.provider_config_id,
        input_asset_id=payload.input_asset_id,
        prompt_text=payload.prompt_text,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.get("/api/media-tasks/{task_id}")
def get_media_task(task_id: str, request: Request) -> dict[str, Any]:
    return MediaService(get_settings(request)).get_task(task_id=task_id)


@router.post("/api/media-tasks/{task_id}/confirm")
def confirm_media_task(task_id: str, payload: MediaTaskConfirmRequest, request: Request) -> dict[str, Any]:
    return MediaService(get_settings(request)).confirm_task(
        task_id=task_id,
        create_output_asset=payload.create_output_asset,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/api/media-tasks/{task_id}/reject")
def reject_media_task(task_id: str, payload: MediaTaskRejectRequest, request: Request) -> dict[str, Any]:
    return MediaService(get_settings(request)).reject_task(
        task_id=task_id,
        reason=payload.reason,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )
