"""V42 MEM-01 hybrid recall, timeline, future-hook and debug APIs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context, require_root_scope
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.memory_recall_service import MemoryRecallService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.project_workspace_service import ProjectWorkspaceService
from private_ai_terminal.services.request_scope_service import RequestScopeService

router = APIRouter(tags=["memory-recall"])


class HybridRecallRequest(BaseModel):
    model_instance_id: str
    query: str = ""
    space_id: str | None = None
    object_id: str | None = None
    memory_mode: int = Field(default=3, ge=0, le=3)
    limit: int = Field(default=8, ge=1, le=100)
    manual_memory_ids: list[str] = Field(default_factory=list)
    include_archived: bool = False
    emotion_tags: list[str] = Field(default_factory=list)


class Top3AssociationRequest(BaseModel):
    model_instance_id: str
    space_id: str | None = None
    object_id: str | None = None


class DecayRecalculateRequest(BaseModel):
    as_of: str | None = None
    decay_rate: float | None = Field(default=None, ge=0)


class TimelineDigestCreateRequest(BaseModel):
    digest_type: str
    owner_type: str
    owner_id: str
    title: str
    content_text: str
    source_snapshot: dict[str, Any] = Field(default_factory=dict)
    generated_by_model_instance_id: str | None = None
    stale_after: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TimelineDigestUpdateRequest(BaseModel):
    title: str | None = None
    content_text: str | None = None
    source_snapshot: dict[str, Any] | None = None
    status: str | None = None
    stale_after: str | None = None
    metadata: dict[str, Any] | None = None


class FutureHookCreateRequest(BaseModel):
    owner_type: str
    owner_id: str
    core_ai_binding: str | None = None
    title: str
    description: str = ""
    trigger_type: str = "manual"
    trigger_at: str | None = None
    recurrence_rule: str = ""
    source_type: str | None = None
    source_id: str | None = None
    source_snapshot: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _assert_scope(request: Request, space_id: str | None, *, mutation: bool) -> None:
    if space_id:
        RequestScopeService(get_settings(request)).assert_space_access(
            get_request_context(request), space_id, mutation=mutation
        )


def _assert_owner_access(request: Request, *, owner_type: str, owner_id: str, mutation: bool) -> None:
    context = get_request_context(request)
    scope_service = RequestScopeService(get_settings(request))
    if owner_type in {"space", "object"}:
        scope_service.assert_space_access(context, owner_id, mutation=mutation)
        return
    if owner_type == "conversation":
        scope_service.assert_conversation_access(context, owner_id, mutation=mutation)
        return
    if owner_type == "project":
        ProjectWorkspaceService(get_settings(request)).get_project_for_scope(
            owner_id,
            request_context=context,
            mutation=mutation,
        )
        return
    if owner_type in {"global", "core_ai"}:
        require_root_scope(request)
        return
    raise AppError("PTA-MEM01-SCOPE-1000", "Unsupported memory owner type.", 400)


def _pending_scope_for_owner(request: Request, *, owner_type: str, owner_id: str) -> str:
    if owner_type in {"space", "object"}:
        return owner_id
    context = get_request_context(request)
    return str(context.active_space_id or "space-root")


def _propose_memory_write(
    *,
    request: Request,
    idempotency_key: str,
    action_type: str,
    target_type: str,
    target_id: str | None,
    scope_space_id: str,
    before: dict[str, Any] | None,
    proposed_after: dict[str, Any],
    apply_payload: dict[str, Any],
) -> dict[str, Any]:
    context = get_request_context(request)
    return PendingChangeService(get_settings(request)).propose_change(
        change_type=action_type,
        target_type=target_type,
        target_id=target_id,
        operation=action_type,
        scope_space_id=scope_space_id,
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": "memory-action",
                "action_type": action_type,
                "target_type": target_type,
                "target_id": target_id,
                "is_required": True,
                "before": before or {},
                "proposed_after": proposed_after,
                "apply_payload": apply_payload,
                "metadata": {"source_api": "memory_recall"},
            }
        ],
        metadata={
            "formal_write_gateway": "perm01",
            "memory_kernel": "mem01",
            "derived_content_not_fact": True,
            "caller_scope_type": context.scope_type,
            "caller_active_space_id": context.active_space_id,
        },
        request_id=str(request.state.request_id),
        request_context=context,
    )


def _assert_memory_card_access(request: Request, memory_card_id: str, *, mutation: bool) -> dict[str, Any]:
    card = MemoryService(get_settings(request)).get_card(memory_card_id)
    owner_scope = str(card.get("owner_scope") or "")
    if owner_scope == "public_core":
        require_root_scope(request)
        return card
    owner_id = card.get("owner_object_id") or card.get("owner_space_id")
    if owner_id is None:
        require_root_scope(request)
        return card
    RequestScopeService(get_settings(request)).assert_space_access(
        get_request_context(request),
        str(owner_id),
        mutation=mutation,
    )
    return card


def _assert_model_access(request: Request, model_instance_id: str, *, space_id: str | None, object_id: str | None) -> None:
    model = ModelInstanceService(get_settings(request)).get_model_instance(model_instance_id)
    if str(model.get("system_identity_type") or "") != "room_external_model":
        return
    context = get_request_context(request)
    owner_space_id = model.get("owner_space_id")
    if owner_space_id is None:
        raise AppError("PTA-MEM01-RECALL-0403", "External model has no persisted owner scope.", 403)
    target_id = object_id or space_id
    if target_id is None:
        raise AppError("PTA-MEM01-RECALL-0403", "External model recall requires an explicit owner scope.", 403)
    with SQLiteUnitOfWork(get_settings(request).database_path) as uow:
        assert uow.spaces is not None
        owner = uow.spaces.get(str(owner_space_id))
        target = uow.spaces.get(str(target_id))
        owner_matches_target = bool(
            owner is not None
            and target is not None
            and (
                str(target_id) == str(owner_space_id)
                or str(target_id) in uow.spaces.descendant_ids(str(owner_space_id))
            )
        )
        uow.commit()
    if not owner_matches_target:
        raise AppError("PTA-MEM01-RECALL-0403", "External model is outside the requested owner scope.", 403)
    if str(model.get("owner_scope_type") or "") == "object_scoped" and str(model.get("owner_object_id") or "") != str(object_id or ""):
        raise AppError("PTA-MEM01-RECALL-0403", "Object-scoped external model is outside the requested object.", 403)
    if not context.is_root_scope:
        visible = RequestScopeService(get_settings(request)).visible_space_ids(context) or set()
        if str(target_id) not in visible:
            raise AppError("PTA-MEM01-RECALL-0404", "Requested memory scope was not found.", 404)


@router.post("/api/memory-recall/hybrid")
def run_hybrid_memory_recall(payload: HybridRecallRequest, request: Request) -> dict[str, Any]:
    _assert_scope(request, payload.space_id or payload.object_id, mutation=False)
    _assert_model_access(
        request,
        payload.model_instance_id,
        space_id=payload.space_id,
        object_id=payload.object_id,
    )
    return MemoryRecallService(get_settings(request)).recall(
        query=payload.query,
        model_instance_id=payload.model_instance_id,
        space_id=payload.space_id,
        object_id=payload.object_id,
        memory_mode=payload.memory_mode,
        limit=payload.limit,
        manual_memory_ids=payload.manual_memory_ids,
        include_archived=payload.include_archived,
        emotion_tags=payload.emotion_tags,
        request_id=str(request.state.request_id),
    )


@router.post("/api/memory-cards/{memory_card_id}/associations/top3")
def build_memory_top3_associations(memory_card_id: str, payload: Top3AssociationRequest, request: Request) -> dict[str, Any]:
    _assert_scope(request, payload.space_id or payload.object_id, mutation=False)
    _assert_memory_card_access(request, memory_card_id, mutation=False)
    _assert_model_access(
        request,
        payload.model_instance_id,
        space_id=payload.space_id,
        object_id=payload.object_id,
    )
    return MemoryRecallService(get_settings(request)).associate_on_write(
        memory_card_id=memory_card_id,
        model_instance_id=payload.model_instance_id,
        space_id=payload.space_id,
        object_id=payload.object_id,
        request_id=str(request.state.request_id),
    )


@router.post("/api/memory-cards/{memory_card_id}/decay/recalculate")
def recalculate_memory_decay(
    memory_card_id: str,
    payload: DecayRecalculateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    card = _assert_memory_card_access(request, memory_card_id, mutation=True)
    before, proposed, apply_payload = MemoryRecallService(get_settings(request)).preflight_decay_recalculation(
        memory_card_id=memory_card_id,
        as_of=payload.as_of,
        decay_rate=payload.decay_rate,
    )
    owner_id = str(card.get("owner_object_id") or card.get("owner_space_id") or "space-root")
    return _propose_memory_write(
        request=request,
        idempotency_key=idempotency_key,
        action_type="memory_card.decay.recalculate",
        target_type="memory_cards",
        target_id=memory_card_id,
        scope_space_id=owner_id,
        before=before,
        proposed_after=proposed,
        apply_payload=apply_payload,
    )


@router.get("/api/memory-debug/recall-runs/{recall_run_id}")
def read_memory_recall_debug(recall_run_id: str, request: Request) -> dict[str, Any]:
    payload = MemoryRecallService(get_settings(request)).get_recall_run(recall_run_id)
    _assert_scope(request, payload["recall_run"].get("space_id"), mutation=False)
    return payload


@router.post("/api/memory-timeline/digests")
def create_memory_timeline_digest(
    payload: TimelineDigestCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    _assert_owner_access(request, owner_type=payload.owner_type, owner_id=payload.owner_id, mutation=True)
    proposed = MemoryRecallService(get_settings(request)).preflight_timeline_digest_create(
        digest_type=payload.digest_type,
        owner_type=payload.owner_type,
        owner_id=payload.owner_id,
        title=payload.title,
        content_text=payload.content_text,
        source_snapshot=payload.source_snapshot,
        generated_by_model_instance_id=payload.generated_by_model_instance_id,
        stale_after=payload.stale_after,
        metadata=payload.metadata,
    )
    return _propose_memory_write(
        request=request,
        idempotency_key=idempotency_key,
        action_type="memory.timeline_digest.create",
        target_type="state_digests",
        target_id=None,
        scope_space_id=_pending_scope_for_owner(request, owner_type=payload.owner_type, owner_id=payload.owner_id),
        before=None,
        proposed_after=proposed,
        apply_payload=proposed,
    )


@router.patch("/api/memory-timeline/digests/{digest_id}")
def update_memory_timeline_digest(
    digest_id: str,
    payload: TimelineDigestUpdateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = MemoryRecallService(get_settings(request))
    digest = service.get_timeline_digest(digest_id)
    _assert_owner_access(
        request,
        owner_type=str(digest["owner_type"]),
        owner_id=str(digest["owner_id"]),
        mutation=True,
    )
    before, proposed, apply_payload = service.preflight_timeline_digest_update(
        digest_id=digest_id,
        title=payload.title,
        content_text=payload.content_text,
        source_snapshot=payload.source_snapshot,
        status=payload.status,
        stale_after=payload.stale_after,
        metadata=payload.metadata,
    )
    return _propose_memory_write(
        request=request,
        idempotency_key=idempotency_key,
        action_type="memory.timeline_digest.update",
        target_type="state_digests",
        target_id=digest_id,
        scope_space_id=_pending_scope_for_owner(
            request, owner_type=str(digest["owner_type"]), owner_id=str(digest["owner_id"])
        ),
        before=before,
        proposed_after=proposed,
        apply_payload=apply_payload,
    )


@router.get("/api/memory-timeline/digests/{digest_id}/source")
def read_memory_timeline_digest_source(digest_id: str, request: Request) -> dict[str, Any]:
    digest = MemoryRecallService(get_settings(request)).get_timeline_digest(digest_id)
    _assert_owner_access(
        request,
        owner_type=str(digest["owner_type"]),
        owner_id=str(digest["owner_id"]),
        mutation=False,
    )
    return MemoryRecallService(get_settings(request)).get_timeline_source(digest_id=digest_id)


@router.post("/api/memory-timeline/digests/{digest_id}/suppress")
def suppress_memory_timeline_digest(
    digest_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = MemoryRecallService(get_settings(request))
    digest = service.get_timeline_digest(digest_id)
    _assert_owner_access(
        request,
        owner_type=str(digest["owner_type"]),
        owner_id=str(digest["owner_id"]),
        mutation=True,
    )
    before, proposed, apply_payload = service.preflight_timeline_digest_update(digest_id=digest_id, status="archived")
    return _propose_memory_write(
        request=request,
        idempotency_key=idempotency_key,
        action_type="memory.timeline_digest.suppress",
        target_type="state_digests",
        target_id=digest_id,
        scope_space_id=_pending_scope_for_owner(
            request, owner_type=str(digest["owner_type"]), owner_id=str(digest["owner_id"])
        ),
        before=before,
        proposed_after=proposed,
        apply_payload=apply_payload,
    )


@router.post("/api/memory-future-hooks")
def create_memory_future_hook(
    payload: FutureHookCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    _assert_owner_access(request, owner_type=payload.owner_type, owner_id=payload.owner_id, mutation=True)
    proposed = MemoryRecallService(get_settings(request)).preflight_future_hook_create(
        owner_type=payload.owner_type,
        owner_id=payload.owner_id,
        core_ai_binding=payload.core_ai_binding,
        title=payload.title,
        description=payload.description,
        trigger_type=payload.trigger_type,
        trigger_at=payload.trigger_at,
        recurrence_rule=payload.recurrence_rule,
        source_type=payload.source_type,
        source_id=payload.source_id,
        source_snapshot=payload.source_snapshot,
        metadata=payload.metadata,
    )
    return _propose_memory_write(
        request=request,
        idempotency_key=idempotency_key,
        action_type="memory.future_hook.create",
        target_type="future_hooks",
        target_id=None,
        scope_space_id=_pending_scope_for_owner(request, owner_type=payload.owner_type, owner_id=payload.owner_id),
        before=None,
        proposed_after=proposed,
        apply_payload=proposed,
    )


@router.get("/api/memory-future-hooks")
def list_memory_future_hooks(
    request: Request,
    owner_type: str | None = Query(default=None),
    owner_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    context = get_request_context(request)
    if owner_type is None or owner_id is None:
        if not context.is_root_scope:
            raise AppError(
                "PTA-MEM01-HOOK-1003",
                "Room/Object callers must provide an explicit future-hook owner scope.",
                400,
            )
    else:
        _assert_owner_access(request, owner_type=owner_type, owner_id=owner_id, mutation=False)
    return MemoryRecallService(get_settings(request)).list_future_hooks(
        owner_type=owner_type, owner_id=owner_id, status=status
    )


@router.post("/api/memory-future-hooks/{hook_id}/trigger-candidate")
def trigger_memory_future_hook_candidate(
    hook_id: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = MemoryRecallService(get_settings(request))
    hook = service.get_future_hook(hook_id)
    _assert_owner_access(
        request,
        owner_type=str(hook["owner_type"]),
        owner_id=str(hook["owner_id"]),
        mutation=True,
    )
    before, proposed = service.preflight_future_hook_trigger(hook_id=hook_id)
    return _propose_memory_write(
        request=request,
        idempotency_key=idempotency_key,
        action_type="memory.future_hook.trigger_candidate",
        target_type="future_hooks",
        target_id=hook_id,
        scope_space_id=_pending_scope_for_owner(
            request, owner_type=str(hook["owner_type"]), owner_id=str(hook["owner_id"])
        ),
        before=before,
        proposed_after=proposed,
        apply_payload={"hook_id": hook_id},
    )
