"""M12 Public Core Memory API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.public_memory_service import PublicMemoryService

router = APIRouter(prefix="/api/public-memory", tags=["public-memory"])


class PublicMemoryCandidateCreatePayload(BaseModel):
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


class PublicMemoryRetrievePayload(BaseModel):
    model_instance_id: str
    query: str
    memory_mode: int = Field(default=3, ge=0, le=3)
    limit: int = Field(default=5, ge=1, le=20)


class PublicMemoryProposalPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")


class PublicMemoryUpdateProposalPayload(BaseModel):
    title: str | None = None
    summary: str | None = None
    content: str | None = None
    card_type: str | None = None
    tags: list[str] | None = None


class PublicMemoryArchiveProposalPayload(BaseModel):
    reason: str = ""


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/embedding-models")
def list_embedding_models(request: Request) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).list_embedding_models()


@router.get("/cards")
def list_public_memory_cards(
    request: Request,
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).list_cards(status=status, limit=limit, offset=offset)


@router.post("/cards/candidates")
def create_public_candidate(payload: PublicMemoryCandidateCreatePayload, request: Request) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).create_candidate(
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


@router.post("/cards/{card_id}/propose-activate")
def propose_public_activate(card_id: str, payload: PublicMemoryProposalPayload, request: Request) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).propose_activate(
        card_id=card_id,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/cards/{card_id}/propose-update")
def propose_public_update(card_id: str, payload: PublicMemoryUpdateProposalPayload, request: Request) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).propose_update(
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
def propose_public_archive(card_id: str, payload: PublicMemoryArchiveProposalPayload, request: Request) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).propose_archive(
        card_id=card_id,
        reason=payload.reason,
        actor_type=get_request_context(request).actor_type,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/cards/{card_id}/rebuild-chunks")
def rebuild_public_chunks(card_id: str, request: Request) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).rebuild_chunks(card_id=card_id, request_id=str(request.state.request_id))


@router.post("/retrieve")
def retrieve_public_memory(payload: PublicMemoryRetrievePayload, request: Request) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).retrieve_for_context(
        query=payload.query,
        model_instance_id=payload.model_instance_id,
        memory_mode=payload.memory_mode,
        limit=payload.limit,
        request_id=str(request.state.request_id),
    )


@router.post("/embeddings/rebuild")
def rebuild_public_embeddings(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    return PublicMemoryService(get_settings(request)).rebuild_embeddings(limit=limit, request_id=str(request.state.request_id))
