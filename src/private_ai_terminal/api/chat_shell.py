"""M10 unified chat UI operation routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.chat_shell_service import ChatShellService
from private_ai_terminal.services.request_scope_service import RequestScopeService

router = APIRouter(tags=["terminal-shell-chat"])


class MessageEditPayload(BaseModel):
    content: str = Field(min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageOperationPayload(BaseModel):
    message_id: str
    core_ai_type: str | None = None
    scenario: str | None = None
    timeout_seconds: float = Field(default=30.0, gt=0)
    retry_count: int = Field(default=0, ge=0, le=2)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SaveAndSendPayload(BaseModel):
    message_id: str
    content: str = Field(min_length=1)
    core_ai_type: str
    expected_active_version_id: str | None = None
    scenario: str | None = None
    timeout_seconds: float = Field(default=30.0, gt=0)
    retry_count: int = Field(default=0, ge=0, le=2)
    metadata: dict[str, Any] = Field(default_factory=dict)


class NewFromMessagePayload(BaseModel):
    message_id: str
    title: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/messages/{message_id}/versions")
def get_message_versions(message_id: str, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    RequestScopeService(settings).assert_message_access(get_request_context(request), message_id, mutation=False)
    return ChatShellService(settings).message_versions(message_id)


@router.post("/api/messages/{message_id}/edit")
def edit_message(message_id: str, payload: MessageEditPayload, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    RequestScopeService(settings).assert_message_access(get_request_context(request), message_id, mutation=True)
    return ChatShellService(settings).edit_message(
        message_id=message_id,
        content=payload.content,
        request_id=str(request.state.request_id),
        metadata=payload.metadata,
    )


@router.post("/api/conversations/{conversation_id}/regenerate")
def regenerate_from_message(conversation_id: str, payload: MessageOperationPayload, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    RequestScopeService(settings).assert_conversation_access(get_request_context(request), conversation_id, mutation=True)
    RequestScopeService(settings).assert_message_access(get_request_context(request), payload.message_id, mutation=True)
    return ChatShellService(settings).regenerate(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        request_id=str(request.state.request_id),
        core_ai_type=payload.core_ai_type,
        scenario=payload.scenario,
        timeout_seconds=payload.timeout_seconds,
        retry_count=payload.retry_count,
        metadata=payload.metadata,
    )


@router.post("/api/conversations/{conversation_id}/save-and-send")
def save_and_send(conversation_id: str, payload: SaveAndSendPayload, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    RequestScopeService(settings).assert_conversation_access(get_request_context(request), conversation_id, mutation=True)
    RequestScopeService(settings).assert_message_access(get_request_context(request), payload.message_id, mutation=True)
    return ChatShellService(settings).save_and_send(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        content=payload.content,
        core_ai_type=payload.core_ai_type,
        expected_active_version_id=payload.expected_active_version_id,
        request_id=str(request.state.request_id),
        scenario=payload.scenario,
        timeout_seconds=payload.timeout_seconds,
        retry_count=payload.retry_count,
        metadata=payload.metadata,
    )


@router.post("/api/conversations/{conversation_id}/truncate")
def truncate_from_message(conversation_id: str, payload: MessageOperationPayload, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    RequestScopeService(settings).assert_conversation_access(get_request_context(request), conversation_id, mutation=True)
    RequestScopeService(settings).assert_message_access(get_request_context(request), payload.message_id, mutation=True)
    return ChatShellService(settings).truncate(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        request_id=str(request.state.request_id),
        metadata=payload.metadata,
    )


@router.post("/api/conversations/{conversation_id}/new-from-message")
def new_conversation_from_message(conversation_id: str, payload: NewFromMessagePayload, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    RequestScopeService(settings).assert_conversation_access(get_request_context(request), conversation_id, mutation=False)
    RequestScopeService(settings).assert_message_access(get_request_context(request), payload.message_id, mutation=False)
    return ChatShellService(settings).new_from_message(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        title=payload.title,
        request_id=str(request.state.request_id),
        metadata=payload.metadata,
    )
