"""M27 search configuration and evidence-pack API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context, require_root_scope
from private_ai_terminal.services.pending_change_service import PendingChangeService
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
    query_text: str = Field(min_length=1, max_length=2_000)
    raw_results: list[dict[str, Any]] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)




class TrustedSearchRunExecuteRequest(BaseModel):
    space_id: str
    turn_id: str
    model_instance_id: str
    project_id: str | None = None
    conversation_id: str | None = None
    provider_config_id: str
    query_text: str = Field(min_length=1, max_length=2_000)
    result_limit: int | None = Field(default=None, ge=1, le=20)
    country: str | None = None
    search_lang: str | None = None
    ui_lang: str | None = None
    freshness: str | None = None
    safesearch: str = Field(default="moderate", pattern="^(off|moderate|strict)$")
    extra_snippets: bool = False


class SearchRunRejectRequest(BaseModel):
    reason: str = "Rejected by user."


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/search-workspace/overview")
def get_search_workspace_overview(request: Request) -> dict[str, Any]:
    require_root_scope(request)
    return SearchService(get_settings(request)).overview()


@router.get("/api/search-configs")
def list_search_configs(
    request: Request,
    project_id: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
) -> dict[str, Any]:
    require_root_scope(request)
    return {"search_tool_configs": SearchService(get_settings(request)).list_configs(project_id=project_id, enabled=enabled)}


@router.post("/api/search-configs")
def create_search_config(
    payload: SearchConfigCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    service = SearchService(get_settings(request))
    apply_payload = service.preflight_config_create(
        project_id=payload.project_id,
        name=payload.name,
        provider_name=payload.provider_name,
        api_base_url=payload.api_base_url,
        api_key_ref_id=payload.api_key_ref,
        enabled=payload.enabled,
        auto_allow_in_project=payload.auto_allow_in_project,
        default_result_limit=payload.default_result_limit,
        metadata=payload.metadata,
    )
    proposed_after = {key: value for key, value in apply_payload.items() if key != "api_key_ref_id"}
    return PendingChangeService(get_settings(request)).propose_change(
        change_type="search_config.create",
        target_type="search_tool_configs",
        target_id=None,
        operation="search_config.create",
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "search-config",
            "action_type": "search_config.create",
            "target_type": "search_tool_configs",
            "target_id": None,
            "is_required": True,
            "before": {},
            "proposed_after": proposed_after,
            "apply_payload": apply_payload,
            "metadata": {"source_api": "search_workspace"},
        }],
        metadata={"formal_write_gateway": "perm01", "specialized_search_run_workflow_unchanged": True},
        request_id=str(request.state.request_id),
        request_context=context,
    )


@router.patch("/api/search-configs/{config_id}/enabled")
def set_search_config_enabled(
    config_id: str,
    payload: EnabledPatchRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    service = SearchService(get_settings(request))
    before = service.preflight_config_mutation(config_id)
    action = "search_config.enable" if payload.enabled else "search_config.disable"
    return PendingChangeService(get_settings(request)).propose_change(
        change_type=action,
        target_type="search_tool_configs",
        target_id=config_id,
        operation=action,
        scope_space_id="space-root",
        idempotency_key=idempotency_key,
        item_mode="single",
        items=[{
            "item_key": "search-config-enabled",
            "action_type": action,
            "target_type": "search_tool_configs",
            "target_id": config_id,
            "is_required": True,
            "before": before,
            "proposed_after": {**before, "enabled": payload.enabled},
            "apply_payload": {"config_id": config_id},
            "metadata": {"source_api": "search_workspace"},
        }],
        metadata={"formal_write_gateway": "perm01"},
        request_id=str(request.state.request_id),
        request_context=context,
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


@router.post("/api/search-runs/execute")
def execute_trusted_search_run(payload: TrustedSearchRunExecuteRequest, request: Request) -> dict[str, Any]:
    context = get_request_context(request)
    return SearchService(get_settings(request)).execute_trusted_run(
        space_id=payload.space_id,
        turn_id=payload.turn_id,
        model_instance_id=payload.model_instance_id,
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        provider_config_id=payload.provider_config_id,
        query_text=payload.query_text,
        result_limit=payload.result_limit,
        country=payload.country,
        search_lang=payload.search_lang,
        ui_lang=payload.ui_lang,
        freshness=payload.freshness,
        safesearch=payload.safesearch,
        extra_snippets=payload.extra_snippets,
        request_context=context,
        request_id=str(request.state.request_id),
    )


@router.get("/api/search-runs/{run_id}")
def get_search_run(run_id: str, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).get_run(run_id=run_id)


@router.post("/api/search-runs/{run_id}/confirm")
def confirm_search_run(run_id: str, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).confirm_run(run_id=run_id, request_context=get_request_context(request), request_id=str(request.state.request_id))


@router.post("/api/search-runs/{run_id}/reject")
def reject_search_run(run_id: str, payload: SearchRunRejectRequest, request: Request) -> dict[str, Any]:
    return SearchService(get_settings(request)).reject_run(
        run_id=run_id,
        reason=payload.reason,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )
