"""M08 Core AI routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context, require_root_scope
from private_ai_terminal.core_ai.invocation_service import CoreAIInvocationService
from private_ai_terminal.core_ai.resolver import CoreAIResolver
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.request_scope_service import RequestScopeService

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
    require_root_scope(request)
    return {"core_ai_identities": ModelInstanceService(get_settings(request)).list_core_ai_identities()}


@router.get("/api/core-ai/{core_ai_type}/current-model")
def get_current_core_ai_model(core_ai_type: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    return CoreAIResolver(get_settings(request)).resolve(core_ai_type)["model_identity"]


@router.post("/api/core-ai/{core_ai_type}/current-model")
def set_current_core_ai_model(
    core_ai_type: str,
    payload: CoreAICurrentModelRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    service = ModelInstanceService(settings)
    before = service.get_model_instance(payload.model_instance_id)
    if before.get("system_identity_type") != "core_ai" or before.get("core_ai_binding") != core_ai_type:
        from private_ai_terminal.domain.errors import AppError

        raise AppError("PTA-MODEL-1007", "The selected model is not bound to this Core AI identity.", 400)
    return PendingChangeService(settings).propose_change(
        change_type="model_instance.make_default",
        target_type="model_instances",
        target_id=payload.model_instance_id,
        operation="model_instance.default_switch",
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "core-ai-current-model",
            "action_type": "model_instance.make_default",
            "target_type": "model_instances",
            "target_id": payload.model_instance_id,
            "is_required": True,
            "before": before,
            "proposed_after": {**before, "is_default_for_binding": True},
            "apply_payload": {"model_instance_id": payload.model_instance_id},
            "metadata": {"source_api": "core_ai", "core_ai_type": core_ai_type},
        }],
        metadata={"formal_write_gateway": "perm01"},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.post("/api/core-ai/{core_ai_type}/chat")
def chat_with_core_ai(core_ai_type: str, payload: CoreAIChatRequest, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    RequestScopeService(settings).assert_conversation_access(get_request_context(request), payload.conversation_id, mutation=True)
    return CoreAIInvocationService(settings).chat(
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
