"""M35 Chat Orchestrator to controlled CLI task API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.cli_orchestrator_service import CliOrchestratorService

router = APIRouter(prefix="/api/cli-orchestrator", tags=["cli-orchestrator"])


class CliOrchestratorTaskCreateRequest(BaseModel):
    conversation_id: str
    model_instance_id: str
    task_summary: str = Field(min_length=1, max_length=2000)
    action: str
    turn_id: str | None = None
    branch_id: str | None = None
    trigger_message_id: str | None = None
    project_id: str | None = None
    workspace_root: str | None = None
    user_confirmed_workspace: bool = False
    runtime_kind: str | None = None
    relative_path: str | None = None
    unified_diff: str | None = None
    max_entries: int | None = None
    max_bytes: int | None = None
    requested_sources: list[str] = Field(default_factory=lambda: ["system_identity", "messages"])
    required_sources: list[str] = Field(default_factory=lambda: ["system_identity", "messages"])
    context_metadata: dict[str, Any] = Field(default_factory=dict)


class CliOrchestratorDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")


class CliOrchestratorContextGrantRequest(BaseModel):
    confirm: bool = False


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/overview", operation_id="get_cli_orchestrator_overview")
def get_cli_orchestrator_overview(request: Request) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).overview()


@router.get("/tasks", operation_id="list_cli_orchestrator_tasks")
def list_cli_orchestrator_tasks(
    request: Request,
    conversation_id: str | None = Query(default=None),
    caller_space_id: str | None = Query(default=None),
    project_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    result_context_status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "cli_orchestrator_tasks": CliOrchestratorService(get_settings(request)).list_tasks(
            conversation_id=conversation_id,
            caller_space_id=caller_space_id,
            project_id=project_id,
            status=status,
            result_context_status=result_context_status,
        )
    }


@router.post("/tasks", operation_id="create_cli_orchestrator_task")
def create_cli_orchestrator_task(
    payload: CliOrchestratorTaskCreateRequest,
    request: Request,
) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).create_task(
        conversation_id=payload.conversation_id,
        model_instance_id=payload.model_instance_id,
        task_summary=payload.task_summary,
        action=payload.action,
        turn_id=payload.turn_id,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
        branch_id=payload.branch_id,
        trigger_message_id=payload.trigger_message_id,
        project_id=payload.project_id,
        workspace_root=payload.workspace_root,
        user_confirmed_workspace=payload.user_confirmed_workspace,
        runtime_kind=payload.runtime_kind,
        relative_path=payload.relative_path,
        unified_diff=payload.unified_diff,
        max_entries=payload.max_entries,
        max_bytes=payload.max_bytes,
        requested_sources=payload.requested_sources,
        required_sources=payload.required_sources,
        context_metadata=payload.context_metadata,
    )


@router.get("/tasks/{task_id}", operation_id="get_cli_orchestrator_task")
def get_cli_orchestrator_task(task_id: str, request: Request) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).get_task(task_id)


@router.post("/tasks/{task_id}/confirm", operation_id="confirm_cli_orchestrator_task")
def confirm_cli_orchestrator_task(
    task_id: str,
    payload: CliOrchestratorDecisionRequest,
    request: Request,
) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).confirm_task(
        task_id,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/tasks/{task_id}/reject", operation_id="reject_cli_orchestrator_task")
def reject_cli_orchestrator_task(
    task_id: str,
    payload: CliOrchestratorDecisionRequest,
    request: Request,
) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).reject_task(
        task_id,
        actor_id=get_request_context(request).actor_id,
        request_id=str(request.state.request_id),
    )


@router.post("/tasks/{task_id}/cancel", operation_id="cancel_cli_orchestrator_task")
def cancel_cli_orchestrator_task(task_id: str, request: Request) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).cancel_task(
        task_id,
        request_id=str(request.state.request_id),
    )


@router.post("/tasks/{task_id}/result-context/grant", operation_id="grant_cli_orchestrator_result_context")
def grant_cli_orchestrator_result_context(
    task_id: str,
    payload: CliOrchestratorContextGrantRequest,
    request: Request,
) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).grant_result_context(
        task_id,
        actor_id=get_request_context(request).actor_id,
        request_context=get_request_context(request),
        confirm=payload.confirm,
        request_id=str(request.state.request_id),
    )


@router.post("/tasks/{task_id}/result-context/revoke", operation_id="revoke_cli_orchestrator_result_context")
def revoke_cli_orchestrator_result_context(
    task_id: str,
    payload: CliOrchestratorDecisionRequest,
    request: Request,
) -> dict[str, Any]:
    return CliOrchestratorService(get_settings(request)).revoke_result_context(
        task_id,
        actor_id=get_request_context(request).actor_id,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )
