"""V42 PERM-01 prompt and immutable prompt version routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import require_root_scope
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.prompt_service import PromptService

router = APIRouter(prefix="/api/prompts", tags=["prompts"])


class PromptCreateRequest(BaseModel):
    prompt_key: str
    title: str
    content: str
    description: str = ""
    created_by: str = "system"
    metadata: dict[str, Any] = Field(default_factory=dict)


class PromptVersionCreateRequest(BaseModel):
    content: str
    change_reason: str
    created_by: str = "system"
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("")
def list_prompts(request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = PromptService(get_settings(request))
    return {"prompts": service.list_prompts()}


@router.post("")
def create_prompt(
    payload: PromptCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    validator = PromptService(settings)
    validator._validate_prompt_input(payload.prompt_key, payload.title, payload.content)
    return PendingChangeService(settings).propose_change(
        change_type="prompt.create",
        target_type="prompts",
        target_id=payload.prompt_key.strip(),
        operation="prompt.update",
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        items=[
            {
                "item_key": "prompt-create",
                "action_type": "prompt.create",
                "target_type": "prompts",
                "target_id": payload.prompt_key.strip(),
                "is_required": True,
                "proposed_after": {
                    "prompt_key": payload.prompt_key.strip(),
                    "title": payload.title.strip(),
                    "description": payload.description,
                    "content": payload.content,
                },
                "apply_payload": {
                    "prompt_key": payload.prompt_key.strip(),
                    "title": payload.title.strip(),
                    "description": payload.description,
                    "content": payload.content,
                    "metadata": payload.metadata,
                },
            }
        ],
        metadata={"formal_write_gateway": "perm01", "caller_created_by_ignored": payload.created_by},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/{prompt_key}")
def get_prompt(prompt_key: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = PromptService(get_settings(request))
    return {"prompt": service.get_prompt(prompt_key)}


@router.get("/{prompt_key}/versions")
def list_prompt_versions(prompt_key: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = PromptService(get_settings(request))
    return {"versions": service.list_versions(prompt_key)}


@router.post("/{prompt_key}/versions")
def add_prompt_version(
    prompt_key: str,
    payload: PromptVersionCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    service = PromptService(settings)
    before = service.get_prompt(prompt_key)
    if not payload.content:
        from private_ai_terminal.domain.errors import AppError
        raise AppError("PTA-PROMPT-1002", "Prompt content cannot be empty.", 400)
    if not payload.change_reason.strip():
        from private_ai_terminal.domain.errors import AppError
        raise AppError("PTA-PROMPT-1003", "Prompt version change_reason is required.", 400)
    return PendingChangeService(settings).propose_change(
        change_type="prompt.version.create",
        target_type="prompts",
        target_id=str(before["id"]),
        operation="prompt.update",
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        items=[
            {
                "item_key": "prompt-version",
                "action_type": "prompt.version.create",
                "target_type": "prompt_versions",
                "target_id": str(before["id"]),
                "is_required": True,
                "before": before,
                "proposed_after": {"prompt_key": prompt_key, "content": payload.content, "change_reason": payload.change_reason},
                "apply_payload": {
                    "prompt_key": prompt_key,
                    "content": payload.content,
                    "change_reason": payload.change_reason,
                    "metadata": payload.metadata,
                },
            }
        ],
        metadata={"formal_write_gateway": "perm01", "caller_created_by_ignored": payload.created_by},
        request_id=str(request.state.request_id),
        request_context=context,
    )
