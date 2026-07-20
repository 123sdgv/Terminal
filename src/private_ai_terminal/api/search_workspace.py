"""M27 search configuration and evidence-pack API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.search_service import SearchService

router = APIRouter(tags=["search-workspace"])


class SearchConfigCreateRequest(BaseModel):
    project_id: str | None = None
    name: str
    provider_name: str = "manual"
    api_base_url: str = ""
    api_key_ref: str | None = None
    enabled: bool = True
    auto_allow_in_project: bool = False
    default_result_limit: int = 5
    metadata: dict[str, Any] = Field(default_factory=dict)


class EnabledPatchRequest(BaseModel):
    enabled: bool


class SearchRunCreateRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    provider_config_id: str | None = None
    query_text: str
    raw_results: list[dict[str, Any]] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SearchRunRejectRequest(BaseModel):
    reason: str = "Rejected by user."


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/search-workspace/overview")
def get_search_workspace_overview(request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).overview()


@router.get("/api/search-configs")
def list_search_configs(
    request: Request,
    project_id: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    return {"search_tool_configs": SearchService(get_settings(request)).list_configs(project_id=project_id, enabled=enabled)}


@router.post("/api/search-configs")
def create_search_config(payload: SearchConfigCreateRequest, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).create_config(
        project_id=payload.project_id,
        name=payload.name,
        provider_name=payload.provider_name,
        api_base_url=payload.api_base_url,
        api_key_ref=payload.api_key_ref,
        enabled=payload.enabled,
        auto_allow_in_project=payload.auto_allow_in_project,
        default_result_limit=payload.default_result_limit,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.patch("/api/search-configs/{config_id}/enabled")
def set_search_config_enabled(config_id: str, payload: EnabledPatchRequest, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).set_config_enabled(
        config_id=config_id,
        enabled=payload.enabled,
        request_id=str(request.state.request_id),
    )


@router.get("/api/search-runs")
def list_search_runs(
    request: Request,
    project_id: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "search_runs": SearchService(get_settings(request)).list_runs(
            project_id=project_id,
            conversation_id=conversation_id,
            status=status,
        )
    }


@router.post("/api/search-runs")
def create_search_run(payload: SearchRunCreateRequest, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).create_run(
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        provider_config_id=payload.provider_config_id,
        query_text=payload.query_text,
        raw_results=payload.raw_results,
        conflicts=payload.conflicts,
        missing_info=payload.missing_info,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.get("/api/search-runs/{run_id}")
def get_search_run(run_id: str, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).get_run(run_id=run_id)


@router.post("/api/search-runs/{run_id}/confirm")
def confirm_search_run(run_id: str, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).confirm_run(run_id=run_id, request_id=str(request.state.request_id))


@router.post("/api/search-runs/{run_id}/reject")
def reject_search_run(run_id: str, payload: SearchRunRejectRequest, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).reject_run(
        run_id=run_id,
        reason=payload.reason,
        request_id=str(request.state.request_id),
    )
