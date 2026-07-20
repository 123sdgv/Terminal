"""M30 minimal alive memory API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.alive_memory_service import AliveMemoryService

router = APIRouter(tags=["alive-memory"])


class MemorySignalPatchRequest(BaseModel):
    signal_importance: int | None = None
    signal_valence: float | None = None
    signal_arousal: float | None = None
    signal_emotion_tags: list[str] | None = None
    decay_score: float | None = None
    memory_life_state: str | None = None
    protected_flag: bool | None = None
    dont_surface: bool | None = None
    anchor_flag: bool | None = None
    why_remembered: str | None = None
    derived_from: list[dict[str, Any]] | None = None


class MemoryEdgeCreateRequest(BaseModel):
    source_memory_id: str
    target_memory_id: str
    edge_type: str
    weight: float = 1.0
    source_layer: str = "space_memory"
    target_layer: str = "space_memory"
    created_by: str = "user"
    created_reason: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryActivationCreateRequest(BaseModel):
    memory_id: str
    activation_type: str
    sent_granularity: str = "summary"
    recall_reason: dict[str, Any] = Field(default_factory=dict)
    conversation_id: str | None = None
    message_id: str | None = None
    context_build_record_id: str | None = None
    model_instance_id: str | None = None
    core_ai_binding: str | None = None
    space_id: str | None = None
    object_id: str | None = None


class StateDigestCreateRequest(BaseModel):
    digest_type: str
    owner_type: str
    owner_id: str
    title: str
    content_text: str
    core_ai_binding: str | None = None
    source_snapshot: dict[str, Any] = Field(default_factory=dict)
    generated_by_model_instance_id: str | None = None
    status: str = "active"
    stale_after: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CorridorNoteCreateRequest(BaseModel):
    core_ai_binding: str
    note_text: str
    note_type: str = "handoff"
    importance: int = 3
    source_conversation_id: str | None = None
    source_message_id: str | None = None
    valence: float | None = None
    arousal: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/alive-memory/overview")
def get_alive_memory_overview(request: Request) -> dict[str, Any]:
    return AliveMemoryService(get_settings(request)).overview()


@router.patch("/api/memory-cards/{memory_card_id}/signal")
def update_memory_signal(memory_card_id: str, payload: MemorySignalPatchRequest, request: Request) -> dict[str, Any]:
    return AliveMemoryService(get_settings(request)).update_memory_signal(
        memory_card_id=memory_card_id,
        signal_importance=payload.signal_importance,
        signal_valence=payload.signal_valence,
        signal_arousal=payload.signal_arousal,
        signal_emotion_tags=payload.signal_emotion_tags,
        decay_score=payload.decay_score,
        memory_life_state=payload.memory_life_state,
        protected_flag=payload.protected_flag,
        dont_surface=payload.dont_surface,
        anchor_flag=payload.anchor_flag,
        why_remembered=payload.why_remembered,
        derived_from=payload.derived_from,
        request_id=str(request.state.request_id),
    )


@router.get("/api/memory-edges")
def list_memory_edges(request: Request, memory_id: str | None = Query(default=None)) -> dict[str, Any]:
    return {"memory_edges": AliveMemoryService(get_settings(request)).list_memory_edges(memory_id=memory_id)}


@router.post("/api/memory-edges")
def create_memory_edge(payload: MemoryEdgeCreateRequest, request: Request) -> dict[str, Any]:
    return AliveMemoryService(get_settings(request)).create_memory_edge(
        source_memory_id=payload.source_memory_id,
        target_memory_id=payload.target_memory_id,
        edge_type=payload.edge_type,
        weight=payload.weight,
        source_layer=payload.source_layer,
        target_layer=payload.target_layer,
        created_by=payload.created_by,
        created_reason=payload.created_reason,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/memory-edges/{edge_id}/reinforce")
def reinforce_memory_edge(edge_id: str, request: Request) -> dict[str, Any]:
    return AliveMemoryService(get_settings(request)).reinforce_memory_edge(
        edge_id=edge_id,
        request_id=str(request.state.request_id),
    )


@router.post("/api/memory-activation-logs")
def create_memory_activation_log(payload: MemoryActivationCreateRequest, request: Request) -> dict[str, Any]:
    return AliveMemoryService(get_settings(request)).log_memory_activation(
        memory_id=payload.memory_id,
        activation_type=payload.activation_type,
        sent_granularity=payload.sent_granularity,
        recall_reason=payload.recall_reason,
        conversation_id=payload.conversation_id,
        message_id=payload.message_id,
        context_build_record_id=payload.context_build_record_id,
        model_instance_id=payload.model_instance_id,
        core_ai_binding=payload.core_ai_binding,
        space_id=payload.space_id,
        object_id=payload.object_id,
        request_id=str(request.state.request_id),
    )


@router.get("/api/state-digests")
def list_state_digests(
    request: Request,
    digest_type: str | None = Query(default=None),
    owner_type: str | None = Query(default=None),
    owner_id: str | None = Query(default=None),
    core_ai_binding: str | None = Query(default=None),
    status: str | None = Query(default="active"),
) -> dict[str, Any]:
    return {
        "state_digests": AliveMemoryService(get_settings(request)).list_state_digests(
            digest_type=digest_type,
            owner_type=owner_type,
            owner_id=owner_id,
            core_ai_binding=core_ai_binding,
            status=status,
        )
    }


@router.post("/api/state-digests")
def create_state_digest(payload: StateDigestCreateRequest, request: Request) -> dict[str, Any]:
    return AliveMemoryService(get_settings(request)).create_state_digest(
        digest_type=payload.digest_type,
        owner_type=payload.owner_type,
        owner_id=payload.owner_id,
        title=payload.title,
        content_text=payload.content_text,
        core_ai_binding=payload.core_ai_binding,
        source_snapshot=payload.source_snapshot,
        generated_by_model_instance_id=payload.generated_by_model_instance_id,
        status=payload.status,
        stale_after=payload.stale_after,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.get("/api/corridor-notes")
def list_corridor_notes(
    request: Request,
    core_ai_binding: str | None = Query(default=None),
    status: str | None = Query(default="active"),
) -> dict[str, Any]:
    return {
        "corridor_notes": AliveMemoryService(get_settings(request)).list_corridor_notes(
            core_ai_binding=core_ai_binding,
            status=status,
        )
    }


@router.post("/api/corridor-notes")
def create_corridor_note(payload: CorridorNoteCreateRequest, request: Request) -> dict[str, Any]:
    return AliveMemoryService(get_settings(request)).create_corridor_note(
        core_ai_binding=payload.core_ai_binding,
        note_text=payload.note_text,
        note_type=payload.note_type,
        importance=payload.importance,
        source_conversation_id=payload.source_conversation_id,
        source_message_id=payload.source_message_id,
        valence=payload.valence,
        arousal=payload.arousal,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )
