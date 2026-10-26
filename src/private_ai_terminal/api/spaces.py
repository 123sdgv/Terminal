"""V42 PERM-01 Space tree API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.space_service import SpaceService

router = APIRouter(prefix="/api/spaces", tags=["spaces"])


class SpaceCreateRequest(BaseModel):
    parent_id: str | None = None
    space_type: str
    name: str
    app_type: str | None = None
    icon: str = ""
    description: str = ""
    default_memory_mode: int = Field(default=0, ge=0, le=3)
    default_context_limit: int = Field(default=40, ge=1, le=500)
    default_core_ai_policy: dict[str, Any] = Field(default_factory=dict)
    default_external_api_policy: dict[str, Any] = Field(default_factory=dict)
    default_local_compression_policy: dict[str, Any] = Field(default_factory=dict)
    sort_order: int | None = Field(default=None, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SpaceMoveRequest(BaseModel):
    new_parent_id: str
    sort_order: int | None = Field(default=None, ge=0)


class SpaceSortRequest(BaseModel):
    sort_order: int = Field(ge=0)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _propose_space_action(
    *,
    request: Request,
    idempotency_key: str,
    action_type: str,
    target_id: str | None,
    before: dict[str, Any] | None,
    proposed_after: dict[str, Any],
    apply_payload: dict[str, Any],
) -> dict[str, Any]:
    context = get_request_context(request)
    return PendingChangeService(get_settings(request)).propose_change(
        change_type=action_type,
        target_type="spaces",
        target_id=target_id,
        operation=action_type,
        scope_space_id=context.active_space_id,
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": "space-action",
                "action_type": action_type,
                "target_type": "spaces",
                "target_id": target_id,
                "is_required": True,
                "before": before or {},
                "proposed_after": proposed_after,
                "apply_payload": apply_payload,
                "metadata": {"source_api": "spaces"},
            }
        ],
        metadata={
            "formal_write_gateway": "perm01",
            "caller_scope_type": context.scope_type,
            "caller_active_space_id": context.active_space_id,
            "caller_owning_room_id": context.owning_room_id,
        },
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/tree")
def get_tree(request: Request, include_archived: bool = Query(default=False)) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {"spaces": service.tree(include_archived=include_archived, request_context=get_request_context(request))}


@router.get("/{space_id}")
def get_space(space_id: str, request: Request) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {"space": service.get_space(space_id, request_context=get_request_context(request))}


@router.post("")
def create_space(
    payload: SpaceCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = get_request_context(request)
    service = SpaceService(get_settings(request))
    proposed = service.preflight_create(
        parent_id=payload.parent_id,
        space_type=payload.space_type,
        name=payload.name,
        app_type=payload.app_type,
        icon=payload.icon,
        description=payload.description,
        default_memory_mode=payload.default_memory_mode,
        default_context_limit=payload.default_context_limit,
        default_core_ai_policy=payload.default_core_ai_policy,
        default_external_api_policy=payload.default_external_api_policy,
        default_local_compression_policy=payload.default_local_compression_policy,
        sort_order=payload.sort_order,
        metadata=payload.metadata,
        request_context=context,
    )
    return _propose_space_action(
        request=request,
        idempotency_key=idempotency_key,
        action_type="space.create",
        target_id=None,
        before=None,
        proposed_after=proposed,
        apply_payload=proposed,
    )


@router.patch("/{space_id}/move")
def move_space(
    space_id: str,
    payload: SpaceMoveRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    before, proposed = service.preflight_existing_mutation(
        action_type="space.move",
        space_id=space_id,
        new_parent_id=payload.new_parent_id,
        sort_order=payload.sort_order,
        request_context=get_request_context(request),
    )
    return _propose_space_action(
        request=request,
        idempotency_key=idempotency_key,
        action_type="space.move",
        target_id=space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={"space_id": space_id, "new_parent_id": payload.new_parent_id, "sort_order": proposed["sort_order"]},
    )


@router.patch("/{space_id}/sort")
def sort_space(
    space_id: str,
    payload: SpaceSortRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    before, proposed = service.preflight_existing_mutation(
        action_type="space.reorder",
        space_id=space_id,
        sort_order=payload.sort_order,
        request_context=get_request_context(request),
    )
    return _propose_space_action(
        request=request,
        idempotency_key=idempotency_key,
        action_type="space.reorder",
        target_id=space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={"space_id": space_id, "sort_order": payload.sort_order},
    )


def _archive_proposal(
    *,
    action_type: str,
    space_id: str,
    request: Request,
    idempotency_key: str,
) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    before, proposed = service.preflight_existing_mutation(
        action_type=action_type,
        space_id=space_id,
        request_context=get_request_context(request),
    )
    return _propose_space_action(
        request=request,
        idempotency_key=idempotency_key,
        action_type=action_type,
        target_id=space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={"space_id": space_id},
    )


@router.patch("/{space_id}/archive")
def archive_space(
    space_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _archive_proposal(
        action_type="space.archive",
        space_id=space_id,
        request=request,
        idempotency_key=idempotency_key,
    )


@router.patch("/{space_id}/restore")
def restore_space(
    space_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    return _archive_proposal(
        action_type="space.restore",
        space_id=space_id,
        request=request,
        idempotency_key=idempotency_key,
    )
