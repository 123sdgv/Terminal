"""SANDBOX01 versioned contract and trusted Python sandbox routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.sandbox.contracts import public_contract
from private_ai_terminal.services.python_sandbox_service import PythonSandboxService

router = APIRouter(tags=["sandbox"])


class SandboxPrepareRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    title: str = "Python sandbox job"
    script_text: str
    input_file_ids: list[str] = Field(default_factory=list)
    timeout_seconds: int = 10
    metadata: dict[str, Any] = Field(default_factory=dict)


class SandboxRunRequest(BaseModel):
    job_id: str
    space_id: str
    turn_id: str
    model_instance_id: str


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/sandbox/contract")
def get_sandbox_contract() -> dict[str, Any]:
    return {"sandbox_contract": public_contract()}


@router.post("/api/sandbox/prepare")
def prepare_sandbox(payload: SandboxPrepareRequest, request: Request) -> dict[str, Any]:
    return PythonSandboxService(_settings(request)).create_job(
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        title=payload.title,
        script_text=payload.script_text,
        input_file_ids=payload.input_file_ids,
        timeout_seconds=payload.timeout_seconds,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/sandbox/run")
def run_sandbox(payload: SandboxRunRequest, request: Request) -> dict[str, Any]:
    return PythonSandboxService(_settings(request)).confirm_and_run(
        job_id=payload.job_id,
        space_id=payload.space_id,
        turn_id=payload.turn_id,
        model_instance_id=payload.model_instance_id,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.get("/api/sandbox/runs/{job_id}")
def get_sandbox_run(job_id: str, request: Request) -> dict[str, Any]:
    return PythonSandboxService(_settings(request)).get_job(job_id)
