"""V42 Reference Bridge selection-session and frozen TXT package routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.reference_bridge_package_service import ReferenceBridgePackageService
from private_ai_terminal.services.request_scope_service import RequestScopeService

router = APIRouter(prefix="/api/reference-bridge", tags=["reference-bridge-v42"])


class SessionCreatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_conversation_id: str
    source_conversation_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SelectionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selection_type: str
    source_id: str
    source_version_id: str | None = None


class EmptyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _idempotency(value: str | None) -> str:
    return value or ""


def _assert_session_scope(settings: Settings, request: Request, session_id: str, *, mutation: bool) -> dict[str, Any]:
    service = ReferenceBridgePackageService(settings)
    result = service.get_session(session_id)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        str(result["session"]["target_conversation_id"]),
        mutation=mutation,
    )
    return result


@router.get("/overview")
def reference_bridge_overview(request: Request) -> dict[str, Any]:
    return ReferenceBridgePackageService(get_settings(request)).overview()


@router.post("/sessions")
def create_reference_bridge_session(
    payload: SessionCreatePayload,
    request: Request,
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
) -> dict[str, Any]:
    settings = get_settings(request)
    scope = RequestScopeService(settings)
    context = get_request_context(request)
    scope.assert_conversation_access(context, payload.target_conversation_id, mutation=True)
    if payload.source_conversation_id:
        scope.assert_conversation_access(context, payload.source_conversation_id, mutation=False)
    return ReferenceBridgePackageService(settings).create_session(
        request_id=str(request.state.request_id),
        idempotency_key=_idempotency(x_idempotency_key),
        target_conversation_id=payload.target_conversation_id,
        source_conversation_id=payload.source_conversation_id,
        actor_type=context.actor_type,
        actor_id=context.actor_id,
        metadata=payload.metadata,
    )


@router.post("/sessions/{session_id}/select")
def select_reference_bridge_item(
    session_id: str,
    payload: SelectionPayload,
    request: Request,
) -> dict[str, Any]:
    settings = get_settings(request)
    _assert_session_scope(settings, request, session_id, mutation=True)
    context = get_request_context(request)
    if payload.selection_type.strip().lower() == "message_body":
        RequestScopeService(settings).assert_message_access(context, payload.source_id, mutation=False)
    return ReferenceBridgePackageService(settings).add_selection(
        session_id=session_id,
        selection_type=payload.selection_type,
        source_id=payload.source_id,
        source_version_id=payload.source_version_id,
        request_id=str(request.state.request_id),
        actor_type=context.actor_type,
        actor_id=context.actor_id,
    )


@router.delete("/sessions/{session_id}/select/{selection_id}")
def remove_reference_bridge_selection(session_id: str, selection_id: str, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    _assert_session_scope(settings, request, session_id, mutation=True)
    context = get_request_context(request)
    return ReferenceBridgePackageService(settings).remove_selection(
        session_id=session_id,
        selection_id=selection_id,
        request_id=str(request.state.request_id),
        actor_type=context.actor_type,
        actor_id=context.actor_id,
    )


@router.get("/sessions/{session_id}/preview")
def preview_reference_bridge_session(session_id: str, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    _assert_session_scope(settings, request, session_id, mutation=False)
    return ReferenceBridgePackageService(settings).preview(session_id)


@router.post("/sessions/{session_id}/confirm")
def confirm_reference_bridge_session(
    session_id: str,
    payload: EmptyPayload,
    request: Request,
    x_idempotency_key: str | None = Header(default=None, alias="X-Idempotency-Key"),
) -> dict[str, Any]:
    del payload
    settings = get_settings(request)
    _assert_session_scope(settings, request, session_id, mutation=True)
    context = get_request_context(request)
    return ReferenceBridgePackageService(settings).confirm(
        session_id=session_id,
        request_id=str(request.state.request_id),
        idempotency_key=_idempotency(x_idempotency_key),
        actor_type=context.actor_type,
        actor_id=context.actor_id,
    )


@router.get("/packages/{package_id}")
def get_reference_bridge_package(package_id: str, request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    service = ReferenceBridgePackageService(settings)
    result = service.get_package(package_id, include_text=False)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        str(result["package"]["target_conversation_id"]),
        mutation=False,
    )
    return result


@router.post("/packages/{package_id}/attach")
def attach_reference_bridge_package(package_id: str, payload: EmptyPayload, request: Request) -> dict[str, Any]:
    del payload
    settings = get_settings(request)
    service = ReferenceBridgePackageService(settings)
    existing = service.get_package(package_id, include_text=False)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        str(existing["package"]["target_conversation_id"]),
        mutation=True,
    )
    context = get_request_context(request)
    return service.attach(
        package_id=package_id,
        request_id=str(request.state.request_id),
        actor_type=context.actor_type,
        actor_id=context.actor_id,
    )


@router.post("/sessions/{session_id}/cancel")
def cancel_reference_bridge_session(session_id: str, payload: EmptyPayload, request: Request) -> dict[str, Any]:
    del payload
    settings = get_settings(request)
    _assert_session_scope(settings, request, session_id, mutation=True)
    context = get_request_context(request)
    return ReferenceBridgePackageService(settings).cancel(
        session_id=session_id,
        request_id=str(request.state.request_id),
        actor_type=context.actor_type,
        actor_id=context.actor_id,
    )
