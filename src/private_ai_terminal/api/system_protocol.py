"""V42 PROMPT-01 read-only system protocol contract and preview routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.system_protocol_service import SystemProtocolService

router = APIRouter(prefix="/api/system-protocol", tags=["system-protocol"])


class SystemProtocolPreviewRequest(BaseModel):
    model_instance_id: str
    space_id: str | None = None
    object_id: str | None = None
    turn_id: str | None = None
    prompt_key: str | None = None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/contract")
def get_system_protocol_contract(request: Request) -> dict[str, Any]:
    get_request_context(request)
    return {"system_protocol_contract": SystemProtocolService.contract()}


@router.post("/preview")
def preview_system_protocol(payload: SystemProtocolPreviewRequest, request: Request) -> dict[str, Any]:
    context = get_request_context(request)
    active_space_id = payload.space_id or context.active_space_id
    resolved = SystemProtocolService(get_settings(request)).resolve_by_id(
        model_instance_id=payload.model_instance_id,
        space_id=active_space_id,
        object_id=payload.object_id,
        turn_id=payload.turn_id,
        prompt_key=payload.prompt_key,
        request_context=context,
    )
    return {"system_protocol": resolved}
