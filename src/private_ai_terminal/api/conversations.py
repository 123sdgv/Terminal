"""M06 conversation/message/version/branch routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.chat_shell_service import ChatShellService
from private_ai_terminal.services.conversation_service import ConversationService

router = APIRouter(tags=["conversations"])


class ConversationCreateRequest(BaseModel):
    space_id: str
    title: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConversationUpdateRequest(BaseModel):
    title: str | None = None


class MessageCreateRequest(BaseModel):
    role: str
    content: str
    branch_id: str | None = None
    parent_message_id: str | None = None
    author_type: str | None = None
    author_model_instance_id: str | None = None
    token_count: int | None = None
    token_status: str = "unknown"
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageEditRequest(BaseModel):
    content: str
    edit_reason: str = ""
    expected_active_version_id: str | None = None
    token_count: int | None = None
    token_status: str = "unknown"
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegenerateRequest(BaseModel):
    assistant_content: str
    branch_title: str = "regenerated"
    token_count: int | None = None
    token_status: str = "unknown"


def get_settings(request: Request) -> Settings:
    return request.app.state.settings




@router.get("/api/conversations")
def list_conversations(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    status: str = Query(default="active"),
) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return {"conversations": service.list_conversations(limit=limit, status=status)}

@router.post("/api/conversations")
def create_conversation(payload: ConversationCreateRequest, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return {
        "conversation": service.create_conversation(
            space_id=payload.space_id,
            title=payload.title,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/api/conversations/{conversation_id}")
def update_conversation(conversation_id: str, payload: ConversationUpdateRequest, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return {
        "conversation": service.update_conversation(
            conversation_id,
            title=payload.title,
            request_id=str(request.state.request_id),
        )
    }


@router.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return {"conversation": service.soft_delete_conversation(conversation_id, request_id=str(request.state.request_id))}


@router.post("/api/conversations/{conversation_id}/messages")
def create_message(conversation_id: str, payload: MessageCreateRequest, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return service.add_message(
        conversation_id=conversation_id,
        role=payload.role,
        content=payload.content,
        branch_id=payload.branch_id,
        parent_message_id=payload.parent_message_id,
        author_type=payload.author_type,
        author_model_instance_id=payload.author_model_instance_id,
        token_count=payload.token_count,
        token_status=payload.token_status,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.patch("/api/messages/{message_id}/edit")
def edit_message(message_id: str, payload: MessageEditRequest, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return service.edit_message(
        message_id=message_id,
        content=payload.content,
        edit_reason=payload.edit_reason,
        expected_active_version_id=payload.expected_active_version_id,
        token_count=payload.token_count,
        token_status=payload.token_status,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/messages/{message_id}/regenerate")
def regenerate_from_message(message_id: str, payload: RegenerateRequest, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return service.regenerate_from_message(
        source_message_id=message_id,
        assistant_content=payload.assistant_content,
        branch_title=payload.branch_title,
        token_count=payload.token_count,
        token_status=payload.token_status,
        request_id=str(request.state.request_id),
    )


@router.post("/api/messages/{message_id}/truncate")
def truncate_from_message(message_id: str, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return {"conversation": service.truncate_from_message(message_id=message_id, request_id=str(request.state.request_id))}




@router.get("/api/conversations/{conversation_id}/view")
def get_conversation_view(
    conversation_id: str,
    request: Request,
    branch_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return ChatShellService(get_settings(request)).conversation_view(conversation_id=conversation_id, branch_id=branch_id)


@router.get("/api/conversations/{conversation_id}/current-path")
def get_current_branch_path(
    conversation_id: str,
    request: Request,
    branch_id: str | None = Query(default=None),
) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return service.get_current_branch_path(conversation_id, branch_id=branch_id)


@router.get("/api/conversations/{conversation_id}/history-tree")
def get_history_tree(conversation_id: str, request: Request) -> dict[str, Any]:
    service = ConversationService(get_settings(request))
    return service.get_history_tree(conversation_id)
