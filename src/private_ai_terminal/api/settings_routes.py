"""M03 settings API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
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
    service = SettingsService(get_settings(request))
    return {"settings": service.list_values(scope_type=scope_type, scope_id=scope_id)}


@router.get("/{key}")
def get_setting(
    key: str,
    request: Request,
    scope_type: str = Query(default="global"),
    scope_id: str | None = Query(default=None),
) -> dict[str, Any]:
    service = SettingsService(get_settings(request))
    return {"setting": service.get_value(key=key, scope_type=scope_type, scope_id=scope_id)}


@router.put("/{key}")
def set_setting(key: str, payload: SettingSetRequest, request: Request) -> dict[str, Any]:
    service = SettingsService(get_settings(request))
    return {
        "setting": service.set_value(
            key=key,
            value=payload.value,
            scope_type=payload.scope_type,
            scope_id=payload.scope_id,
            metadata=payload.metadata,
            is_secret=payload.is_secret,
            request_id=str(request.state.request_id),
        )
    }
