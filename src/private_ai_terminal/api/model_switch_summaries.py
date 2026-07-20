"""M24 model-switch summary routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.model_switch_summary_service import ModelSwitchSummaryService

router = APIRouter(tags=["model-switch-summaries"])


class ModelSwitchSummaryPrepareRequest(BaseModel):
    conversation_id: str
    source_core_ai_type: str
    target_core_ai_type: str
    branch_id: str | None = None
    limit: int = 20
    mode: str = "since_last_switch"
    requested_message_ids: list[str] = Field(default_factory=list)


class ModelSwitchSummaryTextRequest(BaseModel):
    summary_text: str


class ModelSwitchSummaryConfirmRequest(BaseModel):
    create_system_card: bool = True


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/api/model-switch-summaries/prepare")
def prepare_model_switch_summary(payload: ModelSwitchSummaryPrepareRequest, request: Request) -> dict[str, Any]:
    return ModelSwitchSummaryService(get_settings(request)).prepare_candidate(
        conversation_id=payload.conversation_id,
        source_core_ai_type=payload.source_core_ai_type,
        target_core_ai_type=payload.target_core_ai_type,
        branch_id=payload.branch_id,
        limit=payload.limit,
        mode=payload.mode,
        requested_message_ids=payload.requested_message_ids,
        request_id=str(request.state.request_id),
    )


@router.get("/api/model-switch-summaries")
def list_model_switch_summaries(
    request: Request,
    conversation_id: str | None = Query(default=None),
    target_core_ai_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    include_expired: bool = Query(default=False),
) -> dict[str, Any]:
    return {
        "summary_slots": ModelSwitchSummaryService(get_settings(request)).list_slots(
            conversation_id=conversation_id,
            target_core_ai_type=target_core_ai_type,
            status=status,
            include_expired=include_expired,
        )
    }


@router.get("/api/model-switch-summaries/{slot_id}")
def get_model_switch_summary(slot_id: str, request: Request) -> dict[str, Any]:
    return {"summary_slot": ModelSwitchSummaryService(get_settings(request)).get_candidate(slot_id)}


@router.patch("/api/model-switch-summaries/{slot_id}/summary-text")
def replace_model_switch_summary_text(slot_id: str, payload: ModelSwitchSummaryTextRequest, request: Request) -> dict[str, Any]:
    return {
        "summary_slot": ModelSwitchSummaryService(get_settings(request)).replace_candidate_text(
            slot_id=slot_id,
            summary_text=payload.summary_text,
            request_id=str(request.state.request_id),
        )
    }


@router.post("/api/model-switch-summaries/{slot_id}/confirm")
def confirm_model_switch_summary(slot_id: str, payload: ModelSwitchSummaryConfirmRequest, request: Request) -> dict[str, Any]:
    return ModelSwitchSummaryService(get_settings(request)).confirm(
        slot_id=slot_id,
        create_system_card=payload.create_system_card,
        request_id=str(request.state.request_id),
    )


@router.post("/api/model-switch-summaries/{slot_id}/reject")
def reject_model_switch_summary(slot_id: str, request: Request) -> dict[str, Any]:
    return {"summary_slot": ModelSwitchSummaryService(get_settings(request)).reject(slot_id=slot_id, request_id=str(request.state.request_id))}
