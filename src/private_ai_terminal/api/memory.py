"""M11 Memory Card API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.memory_service import MemoryService

router = APIRouter(prefix="/api/memory", tags=["memory"])


class MemoryCandidateCreatePayload(BaseModel):
    owner_scope: str
    owner_space_id: str | None = None
    owner_object_id: str | None = None
    title: str
    summary: str
    content: str = ""
    card_type: str = "note"
    tags: list[str] = Field(default_factory=list)
    priority: int = 0
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_space_id: str | None = None
    source_conversation_id: str | None = None
    source_message_id: str | None = None
    created_by_model_instance_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryUpdateProposalPayload(BaseModel):
    title: str | None = None
    summary: str | None = None
    content: str | None = None
    card_type: str | None = None
    tags: list[str] | None = None


class MemoryArchiveProposalPayload(BaseModel):
    reason: str = ""


class MemoryProposalPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/cards")
def list_memory_cards(
    request: Request,
    space_id: str | None = Query(default=None),
    object_id: str | None = Query(default=None),
    owner_scope: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return MemoryService(get_settings(request)).list_cards(
        space_id=space_id,
        object_id=object_id,
        owner_scope=owner_scope,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get("/search")
def search_memory_cards(
    request: Request,
    q: str,
    space_id: str | None = Query(default=None),
    object_id: str | None = Query(default=None),
    status: str | None = Query(default="active"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return MemoryService(get_settings(request)).search_cards(
        query=q,
        space_id=space_id,
        object_id=object_id,
        status=status,
        limit=limit,
        request_id=str(request.state.request_id),
    )


@router.post("/cards/candidates")
def create_candidate(payload: MemoryCandidateCreatePayload, request: Request) -> dict[str, Any]:
    card = MemoryService(get_settings(request)).create_candidate(
        owner_scope=payload.owner_scope,
        owner_space_id=payload.owner_space_id,
        owner_object_id=payload.owner_object_id,
        title=payload.title,
        summary=payload.summary,
        content=payload.content,
        card_type=payload.card_type,
        tags=payload.tags,
        priority=payload.priority,
        confidence=payload.confidence,
        source_space_id=payload.source_space_id,
        source_conversation_id=payload.source_conversation_id,
        source_message_id=payload.source_message_id,
        created_by_actor_type=get_request_context(request).actor_type,
        created_by_actor_id=get_request_context(request).actor_id,
        created_by_model_instance_id=payload.created_by_model_instance_id,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )
    return {"memory_card": card}


@router.get("/cards/{card_id}")
def get_memory_card(card_id: str, request: Request) -> dict[str, Any]:
    return {"memory_card": MemoryService(get_settings(request)).get_card(card_id, include_links=True)}


@router.get("/cards/{card_id}/full")
def get_memory_card_full(card_id: str, request: Request) -> dict[str, Any]:
    return MemoryService(get_settings(request)).get_full_content(card_id, request_id=str(request.state.request_id))


@router.post("/cards/{card_id}/propose-activate")
def propose_activate(card_id: str, payload: MemoryProposalPayload, request: Request) -> dict[str, Any]:
    return MemoryService(get_settings(request)).propose_activate(
        card_id=card_id,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/cards/{card_id}/propose-update")
def propose_update(card_id: str, payload: MemoryUpdateProposalPayload, request: Request) -> dict[str, Any]:
    return MemoryService(get_settings(request)).propose_update(
        card_id=card_id,
        title=payload.title,
        summary=payload.summary,
        content=payload.content,
        card_type=payload.card_type,
        tags=payload.tags,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/cards/{card_id}/propose-archive")
def propose_archive(card_id: str, payload: MemoryArchiveProposalPayload, request: Request) -> dict[str, Any]:
    return MemoryService(get_settings(request)).propose_archive(
        card_id=card_id,
        reason=payload.reason,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/cards/{card_id}/propose-promote")
def propose_promote(card_id: str, payload: MemoryProposalPayload, request: Request) -> dict[str, Any]:
    return MemoryService(get_settings(request)).propose_promote(
        card_id=card_id,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )
