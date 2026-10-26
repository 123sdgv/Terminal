"""V42 CAP-01 capability registry and explicit-mount APIs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.capability_result_service import CapabilityResultService
from private_ai_terminal.services.capability_service import CapabilityService
from private_ai_terminal.services.pending_change_service import PendingChangeService

router = APIRouter(prefix="/api/capabilities", tags=["capabilities"])


class CapabilityCreateRequest(BaseModel):
    capability_key: str
    display_name: str
    capability_kind: str
    lifecycle_state: str = "configured"
    enabled: bool = True
    risk_level: str = "green"
    requires_network: bool = False
    requires_confirmation: bool = False
    implementation_ref: str = ""
    description: str = ""
    version: str = "v1"
    metadata: dict[str, Any] = Field(default_factory=dict)


class CapabilityUpdateRequest(BaseModel):
    display_name: str | None = None
    capability_kind: str | None = None
    lifecycle_state: str | None = None
    enabled: bool | None = None
    risk_level: str | None = None
    requires_network: bool | None = None
    requires_confirmation: bool | None = None
    implementation_ref: str | None = None
    description: str | None = None
    version: str | None = None
    metadata: dict[str, Any] | None = None


class CapabilityBindingRequest(BaseModel):
    capability_key: str
    binding_policy: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TurnCapabilitySelectionRequest(BaseModel):
    space_id: str
    capability_keys: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _propose(
    *,
    request: Request,
    idempotency_key: str,
    action_type: str,
    target_type: str,
    target_id: str | None,
    scope_space_id: str,
    before: dict[str, Any] | None,
    proposed_after: dict[str, Any],
    apply_payload: dict[str, Any],
) -> dict[str, Any]:
    context = get_request_context(request)
    return PendingChangeService(get_settings(request)).propose_change(
        change_type=action_type,
        target_type=target_type,
        target_id=target_id,
        operation=action_type,
        scope_space_id=scope_space_id,
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[
            {
                "item_key": "capability-action",
                "action_type": action_type,
                "target_type": target_type,
                "target_id": target_id,
                "is_required": True,
                "before": before or {},
                "proposed_after": proposed_after,
                "apply_payload": apply_payload,
                "metadata": {"source_api": "capabilities"},
            }
        ],
        metadata={
            "formal_write_gateway": "perm01",
            "capability_kernel": "cap01",
            "caller_scope_type": context.scope_type,
            "caller_active_space_id": context.active_space_id,
        },
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/registry")
def list_registry(
    request: Request,
    enabled: bool | None = Query(default=None),
    capability_kind: str | None = Query(default=None),
    lifecycle_state: str | None = Query(default=None),
) -> dict[str, Any]:
    service = CapabilityService(get_settings(request))
    return {
        "capabilities": service.list_registry(
            request_context=get_request_context(request),
            enabled=enabled,
            capability_kind=capability_kind,
            lifecycle_state=lifecycle_state,
        )
    }


@router.get("/registry/{capability_key}")
def get_registry_item(capability_key: str, request: Request) -> dict[str, Any]:
    return {
        "capability": CapabilityService(get_settings(request)).get_registry_item(
            capability_key, request_context=get_request_context(request)
        )
    }


@router.post("/registry")
def create_registry_item(
    payload: CapabilityCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = CapabilityService(get_settings(request))
    proposed = service.preflight_create(payload.model_dump(), request_context=get_request_context(request))
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="capability_registry.create",
        target_type="capability_registry",
        target_id=None,
        scope_space_id="space-root",
        before=None,
        proposed_after=proposed,
        apply_payload=proposed,
    )


@router.patch("/registry/{capability_key}")
def update_registry_item(
    capability_key: str,
    payload: CapabilityUpdateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = CapabilityService(get_settings(request))
    updates = payload.model_dump(exclude_none=True)
    before, proposed = service.preflight_update(
        capability_key, updates, request_context=get_request_context(request)
    )
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="capability_registry.update",
        target_type="capability_registry",
        target_id=str(before["id"]),
        scope_space_id="space-root",
        before=before,
        proposed_after=proposed,
        apply_payload={"capability_key": capability_key, "updates": updates},
    )


@router.get("/spaces/{space_id}/bindings")
def list_space_bindings(
    space_id: str,
    request: Request,
    enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "bindings": CapabilityService(get_settings(request)).list_bindings(
            space_id=space_id,
            request_context=get_request_context(request),
            enabled=enabled,
        )
    }


@router.post("/spaces/{space_id}/bindings")
def mount_capability(
    space_id: str,
    payload: CapabilityBindingRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = CapabilityService(get_settings(request))
    before, proposed = service.preflight_binding(
        space_id=space_id,
        capability_key=payload.capability_key,
        enabled=True,
        binding_policy=payload.binding_policy,
        metadata=payload.metadata,
        request_context=get_request_context(request),
    )
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="capability_binding.mount",
        target_type="space_capability_bindings",
        target_id=str(before["id"]) if before else None,
        scope_space_id=space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={
            "space_id": space_id,
            "capability_key": payload.capability_key,
            "binding_policy": payload.binding_policy,
            "metadata": payload.metadata,
        },
    )


@router.delete("/spaces/{space_id}/bindings/{capability_key}")
def unmount_capability(
    space_id: str,
    capability_key: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = CapabilityService(get_settings(request))
    before, proposed = service.preflight_binding(
        space_id=space_id,
        capability_key=capability_key,
        enabled=False,
        binding_policy={},
        metadata={},
        request_context=get_request_context(request),
    )
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="capability_binding.unmount",
        target_type="space_capability_bindings",
        target_id=str(before["id"]) if before else None,
        scope_space_id=space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={"space_id": space_id, "capability_key": capability_key},
    )


@router.put("/turns/{turn_id}/selection")
def replace_turn_selection(
    turn_id: str,
    payload: TurnCapabilitySelectionRequest,
    request: Request,
) -> dict[str, Any]:
    values = CapabilityService(get_settings(request)).replace_turn_selection(
        turn_id=turn_id,
        space_id=payload.space_id,
        capability_keys=payload.capability_keys,
        metadata=payload.metadata,
        request_context=get_request_context(request),
    )
    return {"turn_id": turn_id, "space_id": payload.space_id, "selection": values}


@router.get("/turns/{turn_id}/selection")
def get_turn_selection(
    turn_id: str,
    request: Request,
    space_id: str = Query(...),
) -> dict[str, Any]:
    values = CapabilityService(get_settings(request)).get_turn_selection(
        turn_id=turn_id,
        space_id=space_id,
        request_context=get_request_context(request),
    )
    return {"turn_id": turn_id, "space_id": space_id, "selection": values}


@router.get("/effective")
def get_effective_capabilities(
    request: Request,
    space_id: str = Query(...),
    turn_id: str | None = Query(default=None),
    model_instance_id: str | None = Query(default=None),
    persist_snapshot: bool = Query(default=False),
) -> dict[str, Any]:
    return {
        "effective_capabilities": CapabilityService(get_settings(request)).calculate_effective(
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            request_context=get_request_context(request),
            persist_snapshot=persist_snapshot,
        )
    }


@router.get("/invocations")
def list_invocations(
    request: Request,
    space_id: str = Query(...),
    turn_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> dict[str, Any]:
    return {
        "invocations": CapabilityService(get_settings(request)).list_invocations(
            space_id=space_id,
            turn_id=turn_id,
            limit=limit,
            request_context=get_request_context(request),
        )
    }


@router.get("/results/{result_id}")
def get_capability_context_result(result_id: str, request: Request) -> dict[str, Any]:
    return {
        "capability_context_result": CapabilityResultService(get_settings(request)).get_result(
            result_id, request_context=get_request_context(request)
        )
    }


@router.post("/results/{result_id}/grant-context")
def grant_capability_context_result(result_id: str, request: Request) -> dict[str, Any]:
    return {
        "capability_context_result": CapabilityResultService(get_settings(request)).grant_context(
            result_id, request_context=get_request_context(request)
        )
    }


@router.post("/results/{result_id}/revoke-context")
def revoke_capability_context_result(result_id: str, request: Request) -> dict[str, Any]:
    return {
        "capability_context_result": CapabilityResultService(get_settings(request)).revoke_context(
            result_id, request_context=get_request_context(request)
        )
    }


@router.post("/context-results/{result_id}/grant")
def grant_capability_context_result_alias(result_id: str, request: Request) -> dict[str, Any]:
    """SKILL-01 compatible explicit context-grant alias."""

    return {
        "capability_context_result": CapabilityResultService(get_settings(request)).grant_context(
            result_id, request_context=get_request_context(request)
        )
    }
