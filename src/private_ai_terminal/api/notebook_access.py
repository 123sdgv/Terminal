"""V42 NB-01 public API for consent-gated Notebook reading."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.notebook_access_service import NotebookAccessService

router = APIRouter(prefix="/api/notebook", tags=["notebook-access"])
CoreBinding = Literal["gemini", "gpt", "claude", "grok"]


class NotebookAccessRequestPayload(BaseModel):
    core_ai_binding: CoreBinding
    conversation_id: str = Field(min_length=1)
    message_id: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1, max_length=200)


class NotebookCodeVerifyPayload(BaseModel):
    request_id: str = Field(min_length=1)
    code: str = Field(pattern=r"^\d{4}$")


class NotebookReadSessionRevokePayload(BaseModel):
    read_token: str = Field(min_length=16)


def _public_request(row: dict[str, Any]) -> dict[str, Any]:
    allowed = (
        "id",
        "request_space_id",
        "request_conversation_id",
        "request_message_id",
        "target_core_ai_binding",
        "status",
        "policy_version",
        "requested_at",
        "decided_at",
        "expires_at",
        "cancelled_at",
    )
    return {key: row.get(key) for key in allowed}


@router.post("/request-access", operation_id="request_private_notebook_access")
def request_notebook_access(payload: NotebookAccessRequestPayload, request: Request) -> dict[str, Any]:
    result = NotebookAccessService(request.app.state.settings).request_access(
        request_context=get_request_context(request),
        core_ai_binding=payload.core_ai_binding,
        conversation_id=payload.conversation_id,
        message_id=payload.message_id,
        idempotency_key=payload.idempotency_key,
        request_id=str(request.state.request_id),
    )
    return {"access_request": _public_request(result["access_request"])}


@router.post("/verify-code", operation_id="verify_private_notebook_access_code")
def verify_notebook_access_code(payload: NotebookCodeVerifyPayload, request: Request) -> dict[str, Any]:
    result = NotebookAccessService(request.app.state.settings).verify_code(
        request_context=get_request_context(request),
        request_id=payload.request_id,
        code=payload.code,
        http_request_id=str(request.state.request_id),
    )
    return {
        "access_request": _public_request(result["access_request"]),
        "read_token": result["read_token"],
        "read_session": result["read_session"],
    }


@router.get("/{core_ai_binding}/read-view", operation_id="read_authorized_private_notebook_view")
def read_notebook_view(
    core_ai_binding: CoreBinding,
    request: Request,
    read_token: str = Header(alias="X-PTA-Notebook-Read-Token", min_length=16),
) -> dict[str, Any]:
    return NotebookAccessService(request.app.state.settings).read_view(
        request_context=get_request_context(request),
        core_ai_binding=core_ai_binding,
        read_token=read_token,
        request_id=str(request.state.request_id),
    )


@router.post("/read-session/revoke", operation_id="revoke_private_notebook_read_session")
def revoke_notebook_read_session(payload: NotebookReadSessionRevokePayload, request: Request) -> dict[str, Any]:
    return NotebookAccessService(request.app.state.settings).revoke_read_session(
        request_context=get_request_context(request),
        read_token=payload.read_token,
    )
