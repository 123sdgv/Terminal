"""M31 controlled CLI runtime API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.cli_change_application_service import CliChangeApplicationService
from private_ai_terminal.services.cli_run_service import CliRunService
from private_ai_terminal.services.cli_runtime_readiness_service import CliRuntimeReadinessService
from private_ai_terminal.services.cli_doctor_service import CliDoctorService
from private_ai_terminal.services.grok_build_runtime_service import GrokBuildRuntimeAttestationService

router = APIRouter(prefix="/api/cli", tags=["cli-runtime"])


class CliRuntimeReadinessRequest(BaseModel):
    workspace_root: str
    execute_protocol_probe: bool = True


class CliSessionCreateRequest(BaseModel):
    workspace_root: str
    caller_space_id: str | None = None
    runtime_kind: str | None = None
    capability_manifest: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CliRunCreateRequest(BaseModel):
    task: str
    mode: str = "read_only"
    turn_id: str | None = None
    model_instance_id: str | None = None
    proposed_relative_path: str = "example.txt"
    action: str | None = None
    relative_path: str | None = None
    unified_diff: str | None = None
    max_entries: int | None = Field(default=None, ge=1, le=5000)
    max_bytes: int | None = Field(default=None, ge=1, le=1048576)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CliRunDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")


class CliChangeSetReviewRequest(BaseModel):
    approved_file_ids: list[str] = Field(min_length=1)
    confirm: bool = True


class CliChangeSetRejectRequest(BaseModel):
    reason: str = ""


class CliChangeSetApplyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings




@router.get("/doctor", operation_id="get_cli_doctor")
def get_cli_doctor(request: Request, workspace_root: str | None = None) -> dict[str, Any]:
    return CliDoctorService(get_settings(request)).inspect(workspace_root=workspace_root)


@router.post("/doctor/check", operation_id="check_cli_doctor")
def check_cli_doctor(
    payload: CliRuntimeReadinessRequest, request: Request
) -> dict[str, Any]:
    # The active activation attestation remains the existing readiness endpoint.
    doctor = CliDoctorService(get_settings(request)).inspect(workspace_root=payload.workspace_root)
    readiness = CliRuntimeReadinessService(get_settings(request)).evaluate(
        payload.workspace_root,
        execute_protocol_probe=payload.execute_protocol_probe,
        request_id=str(request.state.request_id),
        persist=False,
    )
    return {
        **doctor,
        **readiness,
        "authority_grant": False,
        "formal_write_performed": False,
    }

@router.get("/overview")
def get_cli_overview(request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).overview()


@router.get("/grok-build/contract", operation_id="get_grok_build_runtime_contract")
def get_grok_build_runtime_contract(request: Request) -> dict[str, Any]:
    return {
        "grok_build_runtime_contract": GrokBuildRuntimeAttestationService(
            get_settings(request)
        ).contract()
    }


@router.post("/grok-build/attest", operation_id="attest_grok_build_runtime")
def attest_grok_build_runtime(
    payload: CliRuntimeReadinessRequest,
    request: Request,
) -> dict[str, Any]:
    return GrokBuildRuntimeAttestationService(get_settings(request)).attest(
        payload.workspace_root
    )


@router.post("/readiness/check")
def check_cli_runtime_readiness(
    payload: CliRuntimeReadinessRequest,
    request: Request,
) -> dict[str, Any]:
    return CliRuntimeReadinessService(get_settings(request)).evaluate(
        payload.workspace_root,
        execute_protocol_probe=payload.execute_protocol_probe,
        request_id=str(request.state.request_id),
    )


@router.get("/readiness")
def list_cli_runtime_readiness(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return {
        "cli_runtime_readiness_reports": CliRuntimeReadinessService(
            get_settings(request)
        ).list(limit=limit, offset=offset)
    }


@router.get("/readiness/{report_id}")
def get_cli_runtime_readiness(report_id: str, request: Request) -> dict[str, Any]:
    return CliRuntimeReadinessService(get_settings(request)).get(report_id)


@router.get("/sessions")
def list_cli_sessions(
    request: Request,
    caller_space_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "cli_sessions": CliRunService(get_settings(request)).list_sessions(
            caller_space_id=caller_space_id,
            status=status,
        )
    }


@router.post("/sessions")
def create_cli_session(payload: CliSessionCreateRequest, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).create_session(
        workspace_root=payload.workspace_root,
        caller_space_id=payload.caller_space_id,
        runtime_kind=payload.runtime_kind,
        capability_manifest=payload.capability_manifest,
        metadata=payload.metadata,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.get("/sessions/{session_id}")
def get_cli_session(session_id: str, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).get_session(session_id)


@router.post("/sessions/{session_id}/end")
def end_cli_session(session_id: str, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).end_session(
        session_id,
        request_id=str(request.state.request_id),
    )


@router.post("/sessions/{session_id}/runs")
def create_cli_run(session_id: str, payload: CliRunCreateRequest, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).start_run(
        session_id=session_id,
        task=payload.task,
        mode=payload.mode,
        proposed_relative_path=payload.proposed_relative_path,
        action=payload.action,
        relative_path=payload.relative_path,
        unified_diff=payload.unified_diff,
        max_entries=payload.max_entries,
        max_bytes=payload.max_bytes,
        turn_id=payload.turn_id,
        model_instance_id=payload.model_instance_id,
        metadata=payload.metadata,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.get("/runs")
def list_cli_runs(
    request: Request,
    session_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "cli_runs": CliRunService(get_settings(request)).list_runs(
            session_id=session_id,
            status=status,
        )
    }


@router.get("/runs/{run_id}")
def get_cli_run(run_id: str, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).get_run(run_id)


@router.get("/runs/{run_id}/events")
def list_cli_events(
    run_id: str,
    request: Request,
    after_sequence: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return {
        "cli_events": CliRunService(get_settings(request)).list_events(
            run_id,
            after_sequence=after_sequence,
        )
    }


@router.post("/runs/{run_id}/confirm")
def confirm_cli_run(run_id: str, payload: CliRunDecisionRequest, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).confirm_run(
        run_id,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/runs/{run_id}/reject")
def reject_cli_run(run_id: str, payload: CliRunDecisionRequest, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).reject_run(
        run_id,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/runs/{run_id}/cancel")
def cancel_cli_run(run_id: str, request: Request) -> dict[str, Any]:
    return CliRunService(get_settings(request)).cancel_run(
        run_id,
        request_id=str(request.state.request_id),
    )

@router.get("/change-sets/{change_set_id}")
def get_cli_change_set(change_set_id: str, request: Request) -> dict[str, Any]:
    return CliChangeApplicationService(get_settings(request)).get_change_set(change_set_id)


@router.post("/change-sets/{change_set_id}/review")
def review_cli_change_set(
    change_set_id: str,
    payload: CliChangeSetReviewRequest,
    request: Request,
) -> dict[str, Any]:
    return CliChangeApplicationService(get_settings(request)).review_change_set(
        change_set_id,
        approved_file_ids=payload.approved_file_ids,
        actor_id=get_request_context(request).actor_id,
        confirm=payload.confirm,
        request_id=str(request.state.request_id),
    )


@router.post("/change-sets/{change_set_id}/reject")
def reject_cli_change_set(
    change_set_id: str,
    payload: CliChangeSetRejectRequest,
    request: Request,
) -> dict[str, Any]:
    return CliChangeApplicationService(get_settings(request)).reject_change_set(
        change_set_id,
        actor_id=get_request_context(request).actor_id,
        reason=payload.reason,
        request_id=str(request.state.request_id),
    )


@router.post("/change-sets/{change_set_id}/apply")
def apply_cli_change_set(
    change_set_id: str,
    payload: CliChangeSetApplyRequest,
    request: Request,
) -> dict[str, Any]:
    return CliChangeApplicationService(get_settings(request)).apply_change_set(
        change_set_id,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )

