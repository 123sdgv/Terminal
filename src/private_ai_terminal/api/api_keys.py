"""M05 API key reference routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.api_key_service import ApiKeyService

router = APIRouter(tags=["api-keys"])


class ApiKeyRefCreateRequest(BaseModel):
    provider_name: str
    key_alias: str
    secret_value: str = Field(repr=False)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApiKeyRefActiveRequest(BaseModel):
    is_active: bool


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/api/api-key-refs")
def create_api_key_ref(payload: ApiKeyRefCreateRequest, request: Request) -> dict[str, Any]:
    service = ApiKeyService(get_settings(request))
    return {
        "api_key_ref": service.create_api_key_ref(
            provider_name=payload.provider_name,
            key_alias=payload.key_alias,
            secret_value=payload.secret_value,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.get("/api/api-key-refs")
def list_api_key_refs(
    request: Request,
    include_inactive: bool = Query(default=False),
    provider_name: str | None = Query(default=None),
) -> dict[str, Any]:
    service = ApiKeyService(get_settings(request))
    return {"api_key_refs": service.list_api_key_refs(include_inactive=include_inactive, provider_name=provider_name)}


@router.get("/api/api-key-refs/{key_ref_id}")
def get_api_key_ref(key_ref_id: str, request: Request) -> dict[str, Any]:
    service = ApiKeyService(get_settings(request))
    return {"api_key_ref": service.get_api_key_ref(key_ref_id)}


@router.patch("/api/api-key-refs/{key_ref_id}/active")
def set_api_key_ref_active(key_ref_id: str, payload: ApiKeyRefActiveRequest, request: Request) -> dict[str, Any]:
    service = ApiKeyService(get_settings(request))
    return {
        "api_key_ref": service.set_active(
            key_ref_id=key_ref_id,
            is_active=payload.is_active,
            request_id=str(request.state.request_id),
        )
    }
