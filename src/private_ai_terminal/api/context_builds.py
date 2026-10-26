"""M09 Context Builder routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService

router = APIRouter(tags=["context-builder"])


class ContextBuildPayload(BaseModel):
    conversation_id: str
    model_instance_id: str
    branch_id: str | None = None
    trigger_message_id: str | None = None
    space_id: str | None = None
    object_id: str | None = None
    turn_id: str | None = None
    strategy: str = "recent_n"
    max_context_messages: int = 40
    token_budget: int | None = None
    requested_sources: list[str] = Field(default_factory=lambda: ["system_identity", "messages"])
    required_sources: list[str] = Field(default_factory=lambda: ["system_identity", "messages"])
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/api/context-builds")
def build_context(payload: ContextBuildPayload, request: Request) -> dict[str, Any]:
    result = ContextBuilderService(get_settings(request)).build(
        ContextBuildRequest(
            request_id=str(request.state.request_id),
            conversation_id=payload.conversation_id,
            branch_id=payload.branch_id,
            trigger_message_id=payload.trigger_message_id,
            model_instance_id=payload.model_instance_id,
            space_id=payload.space_id,
            object_id=payload.object_id,
            turn_id=payload.turn_id,
            strategy=payload.strategy,
            max_context_messages=payload.max_context_messages,
            token_budget=payload.token_budget,
            requested_sources=tuple(payload.requested_sources),
            required_sources=tuple(payload.required_sources),
            metadata=payload.metadata,
        )
    )
    return {
        "context_build_record_id": result.record_id,
        "messages_for_provider": result.messages_for_provider,
        "items_included": result.items_included,
        "items_excluded": result.items_excluded,
        "source_statuses": result.source_statuses,
        "plan_hash": result.plan_hash,
        "snapshot_hash": result.snapshot_hash,
        "resolved_context_hash": result.resolved_context_hash,
        "context_badge_summary": result.context_badge_summary,
    }


@router.get("/api/context-build-records/{record_id}")
def get_context_build_record(record_id: str, request: Request) -> dict[str, Any]:
    return {"context_build_record": ContextBuilderService(get_settings(request)).get_record(record_id)}
