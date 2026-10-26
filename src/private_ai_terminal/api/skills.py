"""V42 SKILL-01 versioned workflow contract APIs."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.skill_service import SkillService

router = APIRouter(prefix="/api/skills", tags=["skills"])


class SkillInputSchemaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required: list[str] = Field(default_factory=list)
    optional: list[str] = Field(default_factory=list)
    additional_properties: bool = False


class SkillStepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_key: str
    step_kind: Literal["instruction", "capability"]
    capability_key: str | None = None
    instruction_template: str
    required: bool = True


class SkillDefinitionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_key: str
    display_name: str
    description: str = ""
    prompt_template: str
    input_schema: SkillInputSchemaRequest
    steps: list[SkillStepRequest] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SkillVersionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_template: str
    input_schema: SkillInputSchemaRequest
    steps: list[SkillStepRequest] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SkillBindingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_key: str
    version_number: int | None = Field(default=None, ge=1)
    binding_policy: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SkillRunPrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_key: str
    space_id: str
    turn_id: str
    model_instance_id: str
    inputs: dict[str, Any] = Field(default_factory=dict)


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
                "item_key": "skill-action",
                "action_type": action_type,
                "target_type": target_type,
                "target_id": target_id,
                "is_required": True,
                "before": before or {},
                "proposed_after": proposed_after,
                "apply_payload": apply_payload,
                "metadata": {
                    "source_api": "skills",
                    "skill_is_permission_principal": False,
                    "contract_only": True,
                },
            }
        ],
        metadata={
            "formal_write_gateway": "perm01",
            "skill_kernel": "skill01",
            "caller_scope_type": context.scope_type,
            "caller_active_space_id": context.active_space_id,
        },
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.get("/definitions")
def list_definitions(request: Request) -> dict[str, Any]:
    return {
        "skill_definitions": SkillService(get_settings(request)).list_definitions(
            request_context=get_request_context(request)
        )
    }


@router.get("/definitions/{skill_key}")
def get_definition(skill_key: str, request: Request) -> dict[str, Any]:
    return {
        "skill_definition": SkillService(get_settings(request)).get_definition(
            skill_key, request_context=get_request_context(request)
        )
    }


@router.post("/definitions")
def create_definition(
    payload: SkillDefinitionCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = SkillService(get_settings(request))
    proposed = service.preflight_create(
        payload.model_dump(), request_context=get_request_context(request)
    )
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="skill_definition.create",
        target_type="skill_definitions",
        target_id=None,
        scope_space_id="space-root",
        before=None,
        proposed_after=proposed,
        apply_payload=proposed,
    )


@router.post("/definitions/{skill_key}/versions")
def add_definition_version(
    skill_key: str,
    payload: SkillVersionCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = SkillService(get_settings(request))
    before, proposed = service.preflight_add_version(
        skill_key, payload.model_dump(), request_context=get_request_context(request)
    )
    normalized = dict(proposed["active_version"])
    normalized["skill_key"] = skill_key
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="skill_definition.add_version",
        target_type="skill_versions",
        target_id=str(before["id"]),
        scope_space_id="space-root",
        before=before,
        proposed_after=proposed,
        apply_payload=normalized,
    )


@router.get("/spaces/{space_id}/bindings")
def list_bindings(
    space_id: str,
    request: Request,
    enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "skill_bindings": SkillService(get_settings(request)).list_bindings(
            space_id=space_id,
            request_context=get_request_context(request),
            enabled=enabled,
        )
    }


@router.post("/spaces/{space_id}/bindings")
def mount_skill(
    space_id: str,
    payload: SkillBindingRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = SkillService(get_settings(request))
    before, proposed = service.preflight_binding(
        space_id=space_id,
        skill_key=payload.skill_key,
        enabled=True,
        version_number=payload.version_number,
        binding_policy=payload.binding_policy,
        metadata=payload.metadata,
        request_context=get_request_context(request),
    )
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="skill_binding.mount",
        target_type="space_skill_bindings",
        target_id=str(before["id"]) if before else None,
        scope_space_id=space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={
            "space_id": space_id,
            "skill_key": payload.skill_key,
            "version_number": payload.version_number,
            "binding_policy": payload.binding_policy,
            "metadata": payload.metadata,
        },
    )


@router.delete("/spaces/{space_id}/bindings/{skill_key}")
def unmount_skill(
    space_id: str,
    skill_key: str,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    service = SkillService(get_settings(request))
    before, proposed = service.preflight_binding(
        space_id=space_id,
        skill_key=skill_key,
        enabled=False,
        version_number=None,
        binding_policy={},
        metadata={},
        request_context=get_request_context(request),
    )
    return _propose(
        request=request,
        idempotency_key=idempotency_key,
        action_type="skill_binding.unmount",
        target_type="space_skill_bindings",
        target_id=str(before["id"]) if before else None,
        scope_space_id=space_id,
        before=before,
        proposed_after=proposed,
        apply_payload={"space_id": space_id, "skill_key": skill_key},
    )


@router.post("/runs/prepare")
def prepare_run(payload: SkillRunPrepareRequest, request: Request) -> dict[str, Any]:
    return SkillService(get_settings(request)).prepare_run(
        skill_key=payload.skill_key,
        space_id=payload.space_id,
        turn_id=payload.turn_id,
        model_instance_id=payload.model_instance_id,
        inputs=payload.inputs,
        request_context=get_request_context(request),
    )


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    return {
        "skill_run": SkillService(get_settings(request)).get_run(
            run_id, request_context=get_request_context(request)
        )
    }
