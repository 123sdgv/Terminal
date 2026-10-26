"""M26 Python sandbox API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.python_sandbox_service import PythonSandboxService

router = APIRouter(tags=["python-sandbox"])


class PythonSandboxJobCreateRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    title: str = "Python sandbox job"
    script_text: str
    input_file_ids: list[str] = Field(default_factory=list)
    timeout_seconds: int = 10
    metadata: dict[str, Any] = Field(default_factory=dict)


class PythonSandboxRunRequest(BaseModel):
    space_id: str | None = None
    turn_id: str | None = None
    model_instance_id: str | None = None


class PythonSandboxRejectRequest(BaseModel):
    reason: str = "Rejected by user."


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/python-sandbox/overview")
def get_python_sandbox_overview(request: Request) -> dict[str, Any]:
    return PythonSandboxService(get_settings(request)).overview()


@router.get("/api/python-sandbox/jobs")
def list_python_sandbox_jobs(
    request: Request,
    project_id: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "python_sandbox_jobs": PythonSandboxService(get_settings(request)).list_jobs(
            project_id=project_id,
            conversation_id=conversation_id,
            status=status,
        )
    }


@router.post("/api/python-sandbox/jobs")
def create_python_sandbox_job(payload: PythonSandboxJobCreateRequest, request: Request) -> dict[str, Any]:
    return PythonSandboxService(get_settings(request)).create_job(
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        title=payload.title,
        script_text=payload.script_text,
        input_file_ids=payload.input_file_ids,
        timeout_seconds=payload.timeout_seconds,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.get("/api/python-sandbox/jobs/{job_id}")
def get_python_sandbox_job(job_id: str, request: Request) -> dict[str, Any]:
    return PythonSandboxService(get_settings(request)).get_job(job_id)


@router.post("/api/python-sandbox/jobs/{job_id}/confirm-run")
def confirm_run_python_sandbox_job(
    job_id: str,
    request: Request,
    payload: PythonSandboxRunRequest | None = Body(default=None),
) -> dict[str, Any]:
    resolved = payload or PythonSandboxRunRequest()
    return PythonSandboxService(get_settings(request)).confirm_and_run(
        job_id=job_id,
        space_id=resolved.space_id,
        turn_id=resolved.turn_id,
        model_instance_id=resolved.model_instance_id,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/api/python-sandbox/jobs/{job_id}/reject")
def reject_python_sandbox_job(job_id: str, payload: PythonSandboxRejectRequest, request: Request) -> dict[str, Any]:
    return PythonSandboxService(get_settings(request)).reject_job(
        job_id=job_id,
        reason=payload.reason,
        request_id=str(request.state.request_id),
    )
