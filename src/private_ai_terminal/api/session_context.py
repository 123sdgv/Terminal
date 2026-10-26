"""Local trusted-session and active-space API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from private_ai_terminal.api.request_context import get_request_context, set_session_cookie
from private_ai_terminal.services.request_scope_service import RequestScopeService

router = APIRouter(prefix="/api/session", tags=["session-context"])


class ScopeSwitchRequest(BaseModel):
    space_id: str


@router.get("/context", operation_id="get_trusted_request_context")
def get_context(request: Request) -> dict[str, Any]:
    return {"request_context": get_request_context(request).public_dict()}


@router.post("/context/switch", operation_id="switch_trusted_request_context")
def switch_context(payload: ScopeSwitchRequest, request: Request, response: Response) -> dict[str, Any]:
    current = get_request_context(request)
    scope = RequestScopeService(request.app.state.settings).resolve_space_scope(payload.space_id)
    updated = request.app.state.local_session_codec.renew(current, **scope)
    request.state.request_context = updated
    set_session_cookie(response, request, updated)
    return {"request_context": updated.public_dict()}


@router.post("/context/root", operation_id="return_trusted_request_context_to_root")
def return_to_root(request: Request, response: Response) -> dict[str, Any]:
    current = get_request_context(request)
    scope = RequestScopeService(request.app.state.settings).resolve_space_scope("space-root")
    updated = request.app.state.local_session_codec.renew(current, **scope)
    request.state.request_context = updated
    set_session_cookie(response, request, updated)
    return {"request_context": updated.public_dict()}
