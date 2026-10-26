"""V42 PERM-01 scoped pending action and permission APIs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.pending_change_service import PendingChangeService

router = APIRouter(tags=["pending-changes"])


class PendingActionItemRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_key: str | None = None
    action_type: str
    target_type: str | None = None
    target_id: str | None = None
    is_required: bool = False
    before: dict[str, Any] = Field(default_factory=dict)
    proposed_after: dict[str, Any] = Field(default_factory=dict)
    apply_payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PendingChangeProposeRequest(BaseModel):
    """Public proposal body.

    Identity fields deliberately are not part of this contract. Unknown fields are
    ignored and trusted identity is always obtained from RequestContext.
    """

    model_config = ConfigDict(extra="ignore")

    change_type: str
    target_type: str
    operation: str
    target_id: str | None = None
    scope_space_id: str | None = None
    idempotency_key: str | None = None
    item_mode: str | None = None
    items: list[PendingActionItemRequest] = Field(default_factory=list)
    expires_at: str | None = None
    before: dict[str, Any] = Field(default_factory=dict)
    proposed_after: dict[str, Any] = Field(default_factory=dict)
    apply_payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class PendingChangeConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    confirmation_kind: str = "explicit"
    expires_at: str | None = None
    approved_item_keys: list[str] | None = None
    rejected_item_keys: list[str] | None = None
    reason: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class PendingChangeRejectRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    reason: str = ""


class PendingChangeApplyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _resolve_idempotency_key(body_value: str | None, header_value: str | None) -> str:
    body = (body_value or "").strip()
    header = (header_value or "").strip()
    if body and header and body != header:
        raise AppError(
            "PTA-IDEMPOTENCY-1000",
            "Body and X-Idempotency-Key values must match.",
            400,
        )
    resolved = header or body
    if not resolved:
        raise AppError(
            "PTA-IDEMPOTENCY-1001",
            "X-Idempotency-Key is required for formal write proposals.",
            400,
        )
    if len(resolved) > 200:
        raise AppError("PTA-IDEMPOTENCY-1002", "Idempotency key is too long.", 400)
    return resolved


@router.post("/api/pending-changes")
def propose_pending_change(
    payload: PendingChangeProposeRequest,
    request: Request,
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
) -> dict[str, Any]:
    context = get_request_context(request)
    service = PendingChangeService(get_settings(request))
    return service.propose_change(
        change_type=payload.change_type,
        target_type=payload.target_type,
        operation=payload.operation,
        target_id=payload.target_id,
        scope_space_id=payload.scope_space_id,
        idempotency_key=_resolve_idempotency_key(payload.idempotency_key, x_idempotency_key),
        item_mode=payload.item_mode,
        items=[item.model_dump() for item in payload.items] or None,
        expires_at=payload.expires_at,
        before=payload.before,
        proposed_after=payload.proposed_after,
        apply_payload=payload.apply_payload,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
        request_context=context,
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
    return {
        "pending_changes": service.list_changes(
            status=status,
            scope_space_id=scope_space_id,
            limit=limit,
            offset=offset,
            request_context=get_request_context(request),
        )
    }


@router.post("/api/pending-changes/expire")
def expire_pending_changes(request: Request) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.expire_due_changes(
        request_id=str(request.state.request_id),
        request_context=get_request_context(request),
    )


@router.get("/api/pending-changes/{pending_change_id}")
def get_pending_change(pending_change_id: str, request: Request) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.get_change_details(pending_change_id, request_context=get_request_context(request))


@router.get("/api/pending-changes/{pending_change_id}/review")
def get_pending_change_review(pending_change_id: str, request: Request) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return {
        "execution_review": service.get_review(
            pending_change_id,
            request_context=get_request_context(request),
        )
    }


@router.post("/api/pending-changes/{pending_change_id}/confirm")
def confirm_pending_change(
    pending_change_id: str,
    payload: PendingChangeConfirmRequest,
    request: Request,
) -> dict[str, Any]:
    service = PendingChangeService(get_settings(request))
    return service.confirm_change(
        pending_change_id=pending_change_id,
        confirmation_kind=payload.confirmation_kind,
        expires_at=payload.expires_at,
        approved_item_keys=payload.approved_item_keys,
        rejected_item_keys=payload.rejected_item_keys,
        reason=payload.reason,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
        request_context=get_request_context(request),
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
        reason=payload.reason,
        request_id=str(request.state.request_id),
        request_context=get_request_context(request),
    )


@router.post("/api/pending-changes/{pending_change_id}/apply")
def apply_pending_change(
    pending_change_id: str,
    payload: PendingChangeApplyRequest,
    request: Request,
) -> dict[str, Any]:
    del payload
    service = PendingChangeService(get_settings(request))
    return service.apply_change(
        pending_change_id=pending_change_id,
        request_id=str(request.state.request_id),
        request_context=get_request_context(request),
    )
