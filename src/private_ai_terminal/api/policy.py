"""M07 policy decision API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.policy_service import PolicyService

router = APIRouter(tags=["policy"])


class PolicyDecisionRequest(BaseModel):
    resource_type: str
    operation: str
    model_instance_id: str | None = None
    system_identity_type: str | None = None
    core_ai_binding: str | None = None
    runtime_role: str | None = None
    resource_id: str | None = None
    scope_space_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/api/policy/decide")
def decide_policy(payload: PolicyDecisionRequest, request: Request) -> dict[str, Any]:
    service = PolicyService(get_settings(request))
    return {
        "policy_decision": service.decide(
            resource_type=payload.resource_type,
            operation=payload.operation,
            actor_type=get_request_context(request).actor_type,
            actor_id=get_request_context(request).actor_id,
            model_instance_id=payload.model_instance_id,
            system_identity_type=payload.system_identity_type,
            core_ai_binding=payload.core_ai_binding,
            runtime_role=payload.runtime_role,
            resource_id=payload.resource_id,
            scope_space_id=payload.scope_space_id,
            request_id=str(request.state.request_id),
            metadata=payload.metadata,
        )
    }
