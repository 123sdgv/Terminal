"""M14 Reference Bridge API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.reference_bridge_service import ReferenceBridgeService
from private_ai_terminal.domain.errors import AppError

router = APIRouter(prefix="/api/reference-bridges", tags=["reference-bridges"])


class ReferenceBridgeCreatePayload(BaseModel):
    source_type: str
    source_id: str | None = None
    source_locator: dict[str, Any] = Field(default_factory=dict)
    target_type: str
    target_id: str | None = None
    target_locator: dict[str, Any] = Field(default_factory=dict)
    direction: str = "source_to_target"
    granularity: str = "summary"
    allowed_core_ai_bindings: list[str] = Field(default_factory=list)
    allowed_model_instance_ids: list[str] = Field(default_factory=list)
    lifecycle: str = "session"
    expires_at: str | None = None
    auto_update: bool = False
    writeback_policy: str = "suggest_only"
    model_instance_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReferenceBridgeRevokePayload(BaseModel):
    reason: str = ""


class ReferenceBridgeExpandPayload(BaseModel):
    model_instance_id: str | None = None


class ReferenceBridgeWritebackPayload(BaseModel):
    suggestion: dict[str, Any] = Field(default_factory=dict)
    model_instance_id: str | None = None


class ReferenceBridgeRefreshPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")



def _legacy_public_api_disabled() -> None:
    raise AppError(
        "PTA-BRIDGE_V42_LEGACY-0410",
        "Legacy Reference Bridge HTTP routes are disabled. Use /api/reference-bridge selection sessions.",
        410,
    )

def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("")
def create_reference_bridge(payload: ReferenceBridgeCreatePayload, request: Request) -> dict[str, Any]:
    _legacy_public_api_disabled()
    return ReferenceBridgeService(get_settings(request)).create_bridge(
        source_type=payload.source_type,
        source_id=payload.source_id,
        source_locator=payload.source_locator,
        target_type=payload.target_type,
        target_id=payload.target_id,
        target_locator=payload.target_locator,
        direction=payload.direction,
        granularity=payload.granularity,
        allowed_core_ai_bindings=payload.allowed_core_ai_bindings,
        allowed_model_instance_ids=payload.allowed_model_instance_ids,
        lifecycle=payload.lifecycle,
        expires_at=payload.expires_at,
        auto_update=payload.auto_update,
        writeback_policy=payload.writeback_policy,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        model_instance_id=payload.model_instance_id,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.get("")
def list_reference_bridges(
    request: Request,
    source_type: str | None = Query(default=None),
    source_id: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    target_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    lifecycle: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    _legacy_public_api_disabled()
    return ReferenceBridgeService(get_settings(request)).list_bridges(
        source_type=source_type,
        source_id=source_id,
        target_type=target_type,
        target_id=target_id,
        status=status,
        lifecycle=lifecycle,
        limit=limit,
        offset=offset,
    )


@router.get("/{bridge_id}")
def get_reference_bridge(bridge_id: str, request: Request) -> dict[str, Any]:
    _legacy_public_api_disabled()
    return ReferenceBridgeService(get_settings(request)).get_bridge(bridge_id)


@router.post("/{bridge_id}/revoke")
def revoke_reference_bridge(bridge_id: str, payload: ReferenceBridgeRevokePayload, request: Request) -> dict[str, Any]:
    _legacy_public_api_disabled()
    return ReferenceBridgeService(get_settings(request)).revoke_bridge(
        bridge_id=bridge_id,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        reason=payload.reason,
        request_id=str(request.state.request_id),
    )


@router.post("/{bridge_id}/expand")
def expand_reference_bridge(bridge_id: str, payload: ReferenceBridgeExpandPayload, request: Request) -> dict[str, Any]:
    _legacy_public_api_disabled()
    return ReferenceBridgeService(get_settings(request)).expand_bridge(
        bridge_id=bridge_id,
        model_instance_id=payload.model_instance_id,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/{bridge_id}/writeback-suggest")
def writeback_suggest_reference_bridge(bridge_id: str, payload: ReferenceBridgeWritebackPayload, request: Request) -> dict[str, Any]:
    _legacy_public_api_disabled()
    return ReferenceBridgeService(get_settings(request)).writeback_suggest(
        bridge_id=bridge_id,
        suggestion=payload.suggestion,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.post("/{bridge_id}/refresh-snapshot")
def refresh_reference_bridge_snapshot(bridge_id: str, payload: ReferenceBridgeRefreshPayload, request: Request) -> dict[str, Any]:
    _legacy_public_api_disabled()
    return ReferenceBridgeService(get_settings(request)).refresh_snapshot(
        bridge_id=bridge_id,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )
