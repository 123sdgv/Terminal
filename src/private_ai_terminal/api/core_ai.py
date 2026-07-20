"""M08 Core AI routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.core_ai.invocation_service import CoreAIInvocationService
from private_ai_terminal.core_ai.resolver import CoreAIResolver
from private_ai_terminal.services.model_instance_service import ModelInstanceService

router = APIRouter(tags=["core-ai"])


class CoreAIChatRequest(BaseModel):
    conversation_id: str
    content: str
    branch_id: str | None = None
    parent_message_id: str | None = None
    max_context_messages: int | None = None
    strategy: str = "recent_n"
    token_budget: int | None = None
    requested_sources: list[str] | None = None
    required_sources: list[str] | None = None
    scenario: str | None = None
    timeout_seconds: float = 30.0
    retry_count: int = 0


class CoreAICurrentModelRequest(BaseModel):
    model_instance_id: str


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/core-ai/identities")
def list_core_ai_identities(request: Request) -> dict[str, Any]:
    return {"core_ai_identities": ModelInstanceService(get_settings(request)).list_core_ai_identities()}


@router.get("/api/core-ai/{core_ai_type}/current-model")
def get_current_core_ai_model(core_ai_type: str, request: Request) -> dict[str, Any]:
    return CoreAIResolver(get_settings(request)).resolve(core_ai_type)["model_identity"]


@router.post("/api/core-ai/{core_ai_type}/current-model")
def set_current_core_ai_model(core_ai_type: str, payload: CoreAICurrentModelRequest, request: Request) -> dict[str, Any]:
    service = ModelInstanceService(get_settings(request))
    current = service.make_default_for_binding(
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )
    resolved = CoreAIResolver(get_settings(request)).resolve(core_ai_type)
    return {"model_instance": current, "core_ai_identity": resolved["identity"]}


@router.post("/api/core-ai/{core_ai_type}/chat")
def chat_with_core_ai(core_ai_type: str, payload: CoreAIChatRequest, request: Request) -> dict[str, Any]:
    return CoreAIInvocationService(get_settings(request)).chat(
        core_ai_type=core_ai_type,
        conversation_id=payload.conversation_id,
        content=payload.content,
        branch_id=payload.branch_id,
        parent_message_id=payload.parent_message_id,
        request_id=str(request.state.request_id),
        max_context_messages=payload.max_context_messages,
        strategy=payload.strategy,
        token_budget=payload.token_budget,
        requested_sources=payload.requested_sources,
        required_sources=payload.required_sources,
        scenario=payload.scenario,
        timeout_seconds=payload.timeout_seconds,
        retry_count=payload.retry_count,
    )
