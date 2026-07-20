"""M03 prompt and prompt version API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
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
    service = PromptService(get_settings(request))
    return {"prompts": service.list_prompts()}


@router.post("")
def create_prompt(payload: PromptCreateRequest, request: Request) -> dict[str, Any]:
    service = PromptService(get_settings(request))
    return {
        "prompt": service.create_prompt(
            prompt_key=payload.prompt_key,
            title=payload.title,
            content=payload.content,
            description=payload.description,
            created_by=payload.created_by,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.get("/{prompt_key}")
def get_prompt(prompt_key: str, request: Request) -> dict[str, Any]:
    service = PromptService(get_settings(request))
    return {"prompt": service.get_prompt(prompt_key)}


@router.get("/{prompt_key}/versions")
def list_prompt_versions(prompt_key: str, request: Request) -> dict[str, Any]:
    service = PromptService(get_settings(request))
    return {"versions": service.list_versions(prompt_key)}


@router.post("/{prompt_key}/versions")
def add_prompt_version(prompt_key: str, payload: PromptVersionCreateRequest, request: Request) -> dict[str, Any]:
    service = PromptService(get_settings(request))
    return {
        "prompt": service.add_version(
            prompt_key=prompt_key,
            content=payload.content,
            change_reason=payload.change_reason,
            created_by=payload.created_by,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }
