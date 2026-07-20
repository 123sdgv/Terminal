"""M10 unified chat UI operation routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.chat_shell_service import ChatShellService

router = APIRouter(tags=["terminal-shell-chat"])


class MessageEditPayload(BaseModel):
    content: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageOperationPayload(BaseModel):
    message_id: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class NewFromMessagePayload(BaseModel):
    message_id: str
    title: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/messages/{message_id}/versions")
def get_message_versions(message_id: str, request: Request) -> dict[str, Any]:
    return ChatShellService(get_settings(request)).message_versions(message_id)


@router.post("/api/messages/{message_id}/edit")
def edit_message(message_id: str, payload: MessageEditPayload, request: Request) -> dict[str, Any]:
    return ChatShellService(get_settings(request)).edit_message(
        message_id=message_id,
        content=payload.content,
        request_id=str(request.state.request_id),
        metadata=payload.metadata,
    )


@router.post("/api/conversations/{conversation_id}/regenerate")
def regenerate_from_message(conversation_id: str, payload: MessageOperationPayload, request: Request) -> dict[str, Any]:
    return ChatShellService(get_settings(request)).regenerate(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        request_id=str(request.state.request_id),
        metadata=payload.metadata,
    )


@router.post("/api/conversations/{conversation_id}/truncate")
def truncate_from_message(conversation_id: str, payload: MessageOperationPayload, request: Request) -> dict[str, Any]:
    return ChatShellService(get_settings(request)).truncate(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        request_id=str(request.state.request_id),
        metadata=payload.metadata,
    )


@router.post("/api/conversations/{conversation_id}/new-from-message")
def new_conversation_from_message(conversation_id: str, payload: NewFromMessagePayload, request: Request) -> dict[str, Any]:
    return ChatShellService(get_settings(request)).new_from_message(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        title=payload.title,
        request_id=str(request.state.request_id),
        metadata=payload.metadata,
    )
