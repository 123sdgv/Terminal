"""M29 MCP compatibility API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.api.request_context import get_request_context, require_root_scope
from private_ai_terminal.services.mcp_service import MCPService
from private_ai_terminal.services.pending_change_service import PendingChangeService

router = APIRouter(tags=["mcp-workspace"])


class MCPServerCreateRequest(BaseModel):
    project_id: str | None = None
    name: str
    transport_type: str
    command: str = ""
    args: list[str] = Field(default_factory=list)
    cwd: str = ""
    env: dict[str, str] = Field(default_factory=dict)
    env_key_refs: dict[str, str] = Field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
    header_key_refs: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = 30
    auto_start: bool = False
    enabled: bool = True
    tool_allowlist: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MCPConfigImportRequest(BaseModel):
    project_id: str | None = None
    source_format: str = "mcpServers_json"
    raw_config: dict[str, Any]


class MCPDiagnosticRequest(BaseModel):
    stdout_excerpt: str = ""
    stderr_excerpt: str = ""
    response_excerpt: str = ""


class MCPToolsCacheRequest(BaseModel):
    tools: list[dict[str, Any]] = Field(default_factory=list)


class MCPInvocationCreateRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result_text: str = ""
    result_json: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MCPTrustedInvocationCreateRequest(BaseModel):
    space_id: str
    turn_id: str
    model_instance_id: str
    project_id: str | None = None
    conversation_id: str | None = None
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MCPInvocationFinishRequest(BaseModel):
    status: str = "succeeded"
    result_text: str = ""
    result_json: dict[str, Any] = Field(default_factory=dict)
    error_message: str = ""


class MCPInvocationRejectRequest(BaseModel):
    reason: str = "Rejected by user."


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/mcp-workspace/overview")
def get_mcp_workspace_overview(request: Request) -> dict[str, Any]:
    require_root_scope(request)
    return MCPService(get_settings(request)).overview()


@router.get("/api/mcp-servers")
def list_mcp_servers(request: Request, project_id: str | None = Query(default=None), enabled: bool | None = Query(default=None)) -> dict[str, Any]:
    require_root_scope(request)
    return {"mcp_servers": MCPService(get_settings(request)).list_servers(project_id=project_id, enabled=enabled)}


@router.post("/api/mcp-servers")
def create_mcp_server(
    payload: MCPServerCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    apply_payload = MCPService(settings).preflight_server_create(**payload.model_dump())
    return PendingChangeService(settings).propose_change(
        change_type="mcp_server.create", target_type="mcp_servers", target_id=None, operation="mcp_server.create",
        scope_space_id="space-root", idempotency_key=idempotency_key, item_mode="single",
        items=[{
            "item_key": "mcp-server", "action_type": "mcp_server.create", "target_type": "mcp_servers",
            "target_id": None, "is_required": True, "before": {}, "proposed_after": apply_payload,
            "apply_payload": apply_payload, "metadata": {"source_api": "mcp_workspace"},
        }],
        metadata={"formal_write_gateway": "perm01", "secret_values_stored": False},
        request_id=str(request.state.request_id), request_context=context,
    )


@router.post("/api/mcp-config-imports")
def import_mcp_config(
    payload: MCPConfigImportRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    apply_payload = MCPService(settings).preflight_import_config(
        project_id=payload.project_id, raw_config=payload.raw_config, source_format=payload.source_format,
    )
    return PendingChangeService(settings).propose_change(
        change_type="mcp_config.import", target_type="mcp_config_imports", target_id=None, operation="mcp_config.import",
        scope_space_id="space-root", idempotency_key=idempotency_key, item_mode="single",
        items=[{
            "item_key": "mcp-config-import", "action_type": "mcp_config.import", "target_type": "mcp_config_imports",
            "target_id": None, "is_required": True, "before": {},
            "proposed_after": {"project_id": payload.project_id, "source_format": payload.source_format, "server_count": len(apply_payload["raw_config"]["mcpServers"])},
            "apply_payload": apply_payload, "metadata": {"source_api": "mcp_workspace", "secrets_redacted_before_pending": True},
        }],
        metadata={"formal_write_gateway": "perm01", "secret_values_stored": False},
        request_id=str(request.state.request_id), request_context=context,
    )


@router.post("/api/mcp-servers/{server_id}/diagnose")
def diagnose_mcp_server(server_id: str, payload: MCPDiagnosticRequest, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).diagnose(
        server_id=server_id,
        stdout_excerpt=payload.stdout_excerpt,
        stderr_excerpt=payload.stderr_excerpt,
        response_excerpt=payload.response_excerpt,
        request_id=str(request.state.request_id),
    )


@router.post("/api/mcp-servers/{server_id}/discover-tools")
def discover_mcp_server_tools(server_id: str, request: Request) -> dict[str, Any]:
    context = require_root_scope(request)
    return MCPService(get_settings(request)).discover_tools_trusted(
        server_id=server_id,
        request_context=context,
        request_id=str(request.state.request_id),
    )


@router.get("/api/mcp-servers/{server_id}/tools")
def list_mcp_server_tools(server_id: str, request: Request) -> dict[str, Any]:
    require_root_scope(request)
    return {"mcp_server_tools": MCPService(get_settings(request)).list_tools(server_id=server_id)}


@router.patch("/api/mcp-servers/{server_id}/tools-cache")
def cache_mcp_server_tools(
    server_id: str,
    payload: MCPToolsCacheRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    context = require_root_scope(request)
    settings = get_settings(request)
    before, tools = MCPService(settings).preflight_tools_cache(server_id, payload.tools)
    return PendingChangeService(settings).propose_change(
        change_type="mcp_server.cache_tools", target_type="mcp_servers", target_id=server_id, operation="mcp_server.cache_tools",
        scope_space_id="space-root", idempotency_key=idempotency_key, item_mode="single",
        items=[{
            "item_key": "mcp-tools-cache", "action_type": "mcp_server.cache_tools", "target_type": "mcp_servers",
            "target_id": server_id, "is_required": True, "before": before,
            "proposed_after": {"server_id": server_id, "tool_count": len(tools)},
            "apply_payload": {"server_id": server_id, "tools": tools}, "metadata": {"source_api": "mcp_workspace"},
        }],
        metadata={"formal_write_gateway": "perm01"}, request_id=str(request.state.request_id), request_context=context,
    )


@router.get("/api/mcp-tool-invocations")
def list_mcp_tool_invocations(
    request: Request,
    project_id: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return {
        "mcp_tool_invocations": MCPService(get_settings(request)).list_invocations(
            project_id=project_id,
            conversation_id=conversation_id,
            status=status,
        )
    }


@router.post("/api/mcp-servers/{server_id}/tool-invocations")
def create_mcp_tool_invocation(server_id: str, payload: MCPInvocationCreateRequest, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).create_invocation(
        server_id=server_id,
        tool_name=payload.tool_name,
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        arguments=payload.arguments,
        result_text=payload.result_text,
        result_json=payload.result_json,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/mcp-servers/{server_id}/trusted-invocations")
def create_trusted_mcp_tool_invocation(
    server_id: str,
    payload: MCPTrustedInvocationCreateRequest,
    request: Request,
) -> dict[str, Any]:
    return MCPService(get_settings(request)).create_trusted_invocation(
        server_id=server_id,
        space_id=payload.space_id,
        turn_id=payload.turn_id,
        model_instance_id=payload.model_instance_id,
        tool_name=payload.tool_name,
        project_id=payload.project_id,
        conversation_id=payload.conversation_id,
        arguments=payload.arguments,
        metadata=payload.metadata,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/api/mcp-tool-invocations/{invocation_id}/approve")
def approve_mcp_tool_invocation(invocation_id: str, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).approve_invocation(
        invocation_id=invocation_id,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/api/mcp-tool-invocations/{invocation_id}/execute")
def execute_trusted_mcp_tool_invocation(invocation_id: str, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).execute_trusted_invocation(
        invocation_id=invocation_id,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )


@router.post("/api/mcp-tool-invocations/{invocation_id}/grant-context")
def grant_trusted_mcp_tool_context(invocation_id: str, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).grant_invocation_context(
        invocation_id=invocation_id,
        request_context=get_request_context(request),
    )


@router.post("/api/mcp-tool-invocations/{invocation_id}/revoke-context")
def revoke_trusted_mcp_tool_context(invocation_id: str, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).revoke_invocation_context(
        invocation_id=invocation_id,
        request_context=get_request_context(request),
    )


@router.post("/api/mcp-tool-invocations/{invocation_id}/finish")
def finish_mcp_tool_invocation(invocation_id: str, payload: MCPInvocationFinishRequest, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).finish_invocation(
        invocation_id=invocation_id,
        status=payload.status,
        result_text=payload.result_text,
        result_json=payload.result_json,
        error_message=payload.error_message,
        request_id=str(request.state.request_id),
    )


@router.post("/api/mcp-tool-invocations/{invocation_id}/reject")
def reject_mcp_tool_invocation(invocation_id: str, payload: MCPInvocationRejectRequest, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).reject_invocation(
        invocation_id=invocation_id,
        reason=payload.reason,
        request_context=get_request_context(request),
        request_id=str(request.state.request_id),
    )
