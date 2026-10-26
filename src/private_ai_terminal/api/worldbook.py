"""WORLD-01 versioned worldbook APIs."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.worldbook_service import WorldbookService

router = APIRouter(prefix="/api/worldbook", tags=["worldbook"])


class WorldbookCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_type: Literal["room", "project", "object"]
    owner_id: str
    title: str
    trigger_keywords: list[str] = Field(min_length=1, max_length=50)
    content_text: str
    priority: int = Field(default=100, ge=0, le=1000)
    token_budget: int = Field(default=512, ge=1, le=8192)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorldbookVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    trigger_keywords: list[str] | None = Field(default=None, min_length=1, max_length=50)
    content_text: str
    priority: int | None = Field(default=None, ge=0, le=1000)
    token_budget: int | None = Field(default=None, ge=1, le=8192)
    metadata: dict[str, Any] | None = None


class WorldbookEnabledRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class WorldbookPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_type: Literal["room", "project", "object"]
    owner_id: str
    query: str


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _propose(
    *,
    request: Request,
    idempotency_key: str,
    action_type: str,
    target_id: str | None,
    scope_space_id: str,
    before: dict[str, Any] | None,
    proposed_after: dict[str, Any],
    apply_payload: dict[str, Any],
) -> dict[str, Any]:
    context = get_request_context(request)
    return PendingChangeService(get_settings(request)).propose_change(
        change_type=action_type,
        target_type="worldbook_entries",
        target_id=target_id,
        operation=action_type,
        scope_space_id=scope_space_id,
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": "worldbook-action",
                "action_type": action_type,
                "target_type": "worldbook_entries",
                "target_id": target_id,
                "is_required": True,
                "before": before or {},
                "proposed_after": proposed_after,
                "apply_payload": apply_payload,
                "metadata": {
                    "source_api": "worldbook",
                    "versioned_content": True,
                    "context_builder_only": True,
                },
            }
        ],
        metadata={
            "formal_write_gateway": "perm01",
            "worldbook_kernel": "world01",
            "caller_scope_type": context.scope_type,
            "caller_active_space_id": context.active_space_id,
        },
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/entries")
def list_entries(
    request: Request,
    owner_type: Literal["room", "project", "object"] = Query(),
    owner_id: str = Query(min_length=1),
    enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "worldbook_entries": WorldbookService(get_settings(request)).list_entries(
            owner_type=owner_type,
            owner_id=owner_id,
            enabled=enabled,
            request_context=get_request_context(request),
        )
    }


@router.get("/entries/{entry_id}")
def get_entry(entry_id: str, request: Request) -> dict[str, Any]:
    return {
        "worldbook_entry": WorldbookService(get_settings(request)).get_entry(
            entry_id, request_context=get_request_context(request)
        )
    }


@router.get("/entries/{entry_id}/versions")
def list_versions(entry_id: str, request: Request) -> dict[str, Any]:
    return {
        "worldbook_versions": WorldbookService(get_settings(request)).list_versions(
            entry_id, request_context=get_request_context(request)
        )
    }


@router.post("/entries")
def create_entry(
    payload: WorldbookCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    normalized = WorldbookService(get_settings(request)).preflight_create(
        payload.model_dump(), request_context=get_request_context(request)
    )
    scope_space_id = str(normalized.pop("scope_space_id"))
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="worldbook_entry.create",
        target_id=None,
        scope_space_id=scope_space_id,
        before=None,
        proposed_after=normalized,
        apply_payload=normalized,
    )


@router.post("/entries/{entry_id}/versions")
def add_version(
    entry_id: str,
    payload: WorldbookVersionRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    before, proposed = WorldbookService(get_settings(request)).preflight_add_version(
        entry_id, payload.model_dump(exclude_unset=True), request_context=get_request_context(request)
    )
    scope_space_id = str(proposed.pop("scope_space_id"))
    version = dict(proposed["active_version"])
    apply_payload = {
        "entry_id": entry_id,
        "title": proposed["title"],
        "trigger_keywords": version["trigger_keywords"],
        "content_text": version["content_text"],
        "content_hash": version["content_hash"],
        "priority": proposed["priority"],
        "token_budget": proposed["token_budget"],
        "metadata": proposed.get("metadata") or {},
    }
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="worldbook_entry.add_version",
        target_id=entry_id,
        scope_space_id=scope_space_id,
        before=before,
        proposed_after=proposed,
        apply_payload=apply_payload,
    )


@router.post("/entries/{entry_id}/enabled")
def set_enabled(
    entry_id: str,
    payload: WorldbookEnabledRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    before, proposed = WorldbookService(get_settings(request)).preflight_set_enabled(
        entry_id, payload.enabled, request_context=get_request_context(request)
    )
    scope_space_id = str(proposed.pop("scope_space_id"))
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="worldbook_entry.set_enabled",
        target_id=entry_id,
        scope_space_id=scope_space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={"entry_id": entry_id, "enabled": payload.enabled},
    )


@router.post("/preview")
def preview(payload: WorldbookPreviewRequest, request: Request) -> dict[str, Any]:
    return WorldbookService(get_settings(request)).preview(
        owner_type=payload.owner_type,
        owner_id=payload.owner_id,
        query=payload.query,
        request_context=get_request_context(request),
    )
