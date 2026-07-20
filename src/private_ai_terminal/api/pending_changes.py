"""M07 pending change API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.pending_change_service import PendingChangeService

router = APIRouter(tags=["pending-changes"])


class PendingChangeProposeRequest(BaseModel):
    change_type: str
    target_type: str
    operation: str
    target_id: str | None = None
    scope_space_id: str | None = None
    actor_type: str = "system"
    actor_id: str | None = None
    system_identity_type: str | None = None
    core_ai_binding: str | None = None
    runtime_role: str | None = None
    model_instance_id: str | None = None
    idempotency_key: str | None = None
    expires_at: str | None = None
    before: dict[str, Any] = Field(default_factory=dict)
    proposed_after: dict[str, Any] = Field(default_factory=dict)
    apply_payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PendingChangeConfirmRequest(BaseModel):
    actor_type: str = "user"
    actor_id: str | None = None
    confirmation_kind: str = "explicit"
    expires_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class PendingChangeRejectRequest(BaseModel):
    actor_type: str = "user"
    actor_id: str | None = None
    reason: str = ""


class PendingChangeApplyRequest(BaseModel):
    actor_type: str = "system"
    actor_id: str | None = None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/api/pending-changes")
def propose_pending_change(payload: PendingChangeProposeRequest, request: Request) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.propose_change(
        change_type=payload.change_type,
        target_type=payload.target_type,
        operation=payload.operation,
        target_id=payload.target_id,
        scope_space_id=payload.scope_space_id,
        actor_type=payload.actor_type,
        actor_id=payload.actor_id,
        system_identity_type=payload.system_identity_type,
        core_ai_binding=payload.core_ai_binding,
        runtime_role=payload.runtime_role,
        model_instance_id=payload.model_instance_id,
        idempotency_key=payload.idempotency_key,
        expires_at=payload.expires_at,
        before=payload.before,
        proposed_after=payload.proposed_after,
        apply_payload=payload.apply_payload,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.get("/api/pending-changes")
def list_pending_changes(
    request: Request,
    status: str | None = Query(default=None),
    scope_space_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return {"pending_changes": service.list_changes(status=status, scope_space_id=scope_space_id, limit=limit, offset=offset)}


@router.get("/api/pending-changes/{pending_change_id}")
def get_pending_change(pending_change_id: str, request: Request) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return {"pending_change": service.get_change(pending_change_id)}


@router.post("/api/pending-changes/{pending_change_id}/confirm")
def confirm_pending_change(
    pending_change_id: str,
    payload: PendingChangeConfirmRequest,
    request: Request,
) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.confirm_change(
        pending_change_id=pending_change_id,
        actor_type=payload.actor_type,
        actor_id=payload.actor_id,
        confirmation_kind=payload.confirmation_kind,
        expires_at=payload.expires_at,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/pending-changes/{pending_change_id}/reject")
def reject_pending_change(
    pending_change_id: str,
    payload: PendingChangeRejectRequest,
    request: Request,
) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.reject_change(
        pending_change_id=pending_change_id,
        actor_type=payload.actor_type,
        actor_id=payload.actor_id,
        reason=payload.reason,
        request_id=str(request.state.request_id),
    )


@router.post("/api/pending-changes/{pending_change_id}/apply")
def apply_pending_change(
    pending_change_id: str,
    payload: PendingChangeApplyRequest,
    request: Request,
) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.apply_change(
        pending_change_id=pending_change_id,
        actor_type=payload.actor_type,
        actor_id=payload.actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/api/pending-changes/expire")
def expire_pending_changes(request: Request) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.expire_due_changes(request_id=str(request.state.request_id))
