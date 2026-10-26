"""V42 PERM-01 settings API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import require_root_scope
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.redaction_service import RedactionService
from private_ai_terminal.services.settings_service import SettingsService

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingSetRequest(BaseModel):
    value: Any
    scope_type: str = "global"
    scope_id: str | None = None
    is_secret: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("")
def list_settings(
    request: Request,
    scope_type: str | None = Query(default=None),
    scope_id: str | None = Query(default=None),
) -> dict[str, Any]:
    require_root_scope(request)
    service = SettingsService(get_settings(request))
    return {"settings": service.list_values(scope_type=scope_type, scope_id=scope_id)}


@router.get("/{key}")
def get_setting(
    key: str,
    request: Request,
    scope_type: str = Query(default="global"),
    scope_id: str | None = Query(default=None),
) -> dict[str, Any]:
    require_root_scope(request)
    service = SettingsService(get_settings(request))
    return {"setting": service.get_value(key=key, scope_type=scope_type, scope_id=scope_id)}


@router.put("/{key}")
def set_setting(
    key: str,
    payload: SettingSetRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    validator = SettingsService(settings)
    validator._validate_scope(payload.scope_type, payload.scope_id)
    if not key.strip():
        raise AppError("PTA-SETTING-1000", "Setting key cannot be empty.", 400)
    if payload.is_secret:
        raise AppError(
            "PTA-SETTING-SECRET-1004",
            "Secret values must be stored through the credential store, not generic settings.",
            409,
        )
    probe = {"value": payload.value}
    if RedactionService().redact_snapshot(probe, privacy_level="redacted_snapshot") != probe:
        raise AppError(
            "PTA-SETTING-SECRET-1004",
            "Secret-like values must be stored through the credential store, not generic settings.",
            409,
        )
    try:
        before = validator.get_value(key=key, scope_type=payload.scope_type, scope_id=payload.scope_id)
    except AppError as exc:
        if exc.code != "PTA-SETTING-0404":
            raise
        before = {}
    scope_space_id = str(payload.scope_id) if payload.scope_type in {"space", "object"} else "space-root"
    return PendingChangeService(settings).propose_change(
        change_type="settings.set",
        target_type="settings",
        target_id=key.strip(),
        operation="settings.update",
        scope_space_id=scope_space_id,
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": "setting",
                "action_type": "settings.set",
                "target_type": "settings",
                "target_id": key.strip(),
                "is_required": True,
                "before": before,
                "proposed_after": {
                    "key": key.strip(),
                    "scope_type": payload.scope_type,
                    "scope_id": payload.scope_id,
                    "value": payload.value,
                },
                "apply_payload": {
                    "key": key.strip(),
                    "value": payload.value,
                    "scope_type": payload.scope_type,
                    "scope_id": payload.scope_id,
                    "metadata": payload.metadata,
                },
                "metadata": {"source_api": "settings.put"},
            }
        ],
        metadata={"formal_write_gateway": "perm01", "setting_scope_type": payload.scope_type},
        request_id=str(request.state.request_id),
        request_context=context,
    )
