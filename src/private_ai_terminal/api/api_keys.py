"""V42 PERM-01 API key reference routes with volatile secret staging."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import require_root_scope
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.pending_change_service import PendingChangeService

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


def _request_fingerprint(value: dict[str, Any]) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@router.post("/api/api-key-refs")
def create_api_key_ref(
    payload: ApiKeyRefCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    provider_name = payload.provider_name.strip()
    key_alias = payload.key_alias.strip()
    if not provider_name:
        from private_ai_terminal.domain.errors import AppError
        raise AppError("PTA-KEY-1001", "Provider name cannot be empty.", 400)
    if not key_alias:
        from private_ai_terminal.domain.errors import AppError
        raise AppError("PTA-KEY-1002", "API key alias cannot be empty.", 400)
    settings = get_settings(request)
    pending_service = PendingChangeService(settings)
    key_service = ApiKeyService(settings)
    idempotency_scope = pending_service.idempotency_scope_for_context(context)
    staged = key_service.stage_pending_secret(
        idempotency_scope=idempotency_scope,
        idempotency_key=idempotency_key,
        secret_value=payload.secret_value,
    )
    fingerprint = _request_fingerprint(
        {
            "action": "api_key_ref.create",
            "provider_name": provider_name,
            "key_alias": key_alias,
            "secret_fingerprint": staged["fingerprint"],
            "metadata": payload.metadata,
        }
    )
    try:
        result = pending_service.propose_change(
            change_type="api_key_ref.create",
            target_type="api_key_refs",
            target_id=None,
            operation="api_key_ref.create",
            scope_space_id="space-root",
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            item_mode="single",
            items=[
                {
                    "item_key": "api-key-ref",
                    "action_type": "api_key_ref.create",
                    "target_type": "api_key_refs",
                    "is_required": True,
                    "proposed_after": {
                        "provider_name": provider_name,
                        "key_alias": key_alias,
                        "storage_backend": "secure_credential_store",
                        "secret_fingerprint": staged["fingerprint"],
                    },
                    "apply_payload": {
                        "provider_name": provider_name,
                        "key_alias": key_alias,
                        "stage_handle": staged["stage_handle"],
                        "metadata": payload.metadata,
                    },
                    "metadata": {"secret_persisted_in_pending": False},
                }
            ],
            metadata={
                "formal_write_gateway": "perm01",
                "volatile_secret_stage": True,
                "secret_persisted_in_pending": False,
            },
            request_id=str(request.state.request_id),
            request_context=context,
        )
    except Exception:
        if staged["new"]:
            key_service.discard_pending_stage(str(staged["stage_handle"]))
        raise
    if staged["new"] and result.get("idempotent_replay"):
        key_service.discard_pending_stage(str(staged["stage_handle"]))
    return result


@router.get("/api/api-key-refs")
def list_api_key_refs(
    request: Request,
    include_inactive: bool = Query(default=False),
    provider_name: str | None = Query(default=None),
) -> dict[str, Any]:
    require_root_scope(request)
    service = ApiKeyService(get_settings(request))
    return {"api_key_refs": service.list_api_key_refs(include_inactive=include_inactive, provider_name=provider_name)}


@router.get("/api/api-key-refs/{key_ref_id}")
def get_api_key_ref(key_ref_id: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    service = ApiKeyService(get_settings(request))
    return {"api_key_ref": service.get_api_key_ref(key_ref_id)}


@router.patch("/api/api-key-refs/{key_ref_id}/active")
def set_api_key_ref_active(
    key_ref_id: str,
    payload: ApiKeyRefActiveRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    service = ApiKeyService(settings)
    before = service.get_api_key_ref(key_ref_id)
    action_type = "api_key_ref.activate" if payload.is_active else "api_key_ref.deactivate"
    operation = "api_key_ref.update" if payload.is_active else "api_key_ref.deactivate"
    return PendingChangeService(settings).propose_change(
        change_type=action_type,
        target_type="api_key_refs",
        target_id=key_ref_id,
        operation=operation,
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": "api-key-ref-active",
                "action_type": action_type,
                "target_type": "api_key_refs",
                "target_id": key_ref_id,
                "is_required": True,
                "before": before,
                "proposed_after": {**before, "is_active": payload.is_active},
                "apply_payload": {"key_ref_id": key_ref_id},
                "metadata": {"secret_persisted_in_pending": False},
            }
        ],
        metadata={"formal_write_gateway": "perm01", "secret_persisted_in_pending": False},
        request_id=str(request.state.request_id),
        request_context=context,
    )
