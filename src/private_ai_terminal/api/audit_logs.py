"""M07 audit log query API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.audit_log_service import AuditLogService

router = APIRouter(tags=["audit"])


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/audit-logs")
def list_audit_logs(
    request: Request,
    scope_space_id: str | None = Query(default=None),
    log_type: str | None = Query(default=None),
    action_type: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    target_id: str | None = Query(default=None),
    request_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    privacy_level: str | None = Query(default=None),
    created_from: str | None = Query(default=None),
    created_to: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    service = AuditLogService(get_settings(request))
    return {
        "audit_logs": service.list_events(
            scope_space_id=scope_space_id,
            log_type=log_type,
            action_type=action_type,
            target_type=target_type,
            target_id=target_id,
            request_id=request_id,
            status=status,
            risk_level=risk_level,
            privacy_level=privacy_level,
            created_from=created_from,
            created_to=created_to,
            limit=limit,
            offset=offset,
        )
    }


@router.get("/api/spaces/{space_id}/audit-logs")
def list_space_audit_logs(
    space_id: str,
    request: Request,
    log_type: str | None = Query(default=None),
    action_type: str | None = Query(default=None),
    request_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    service = AuditLogService(get_settings(request))
    return {
        "audit_logs": service.list_events(
            scope_space_id=space_id,
            log_type=log_type,
            action_type=action_type,
            request_id=request_id,
            status=status,
            risk_level=risk_level,
            limit=limit,
            offset=offset,
        )
    }


@router.get("/api/audit-logs/{log_id}")
def get_audit_log(log_id: str, request: Request) -> dict[str, Any]:
    service = AuditLogService(get_settings(request))
    return {"audit_log": service.get_event(log_id)}
