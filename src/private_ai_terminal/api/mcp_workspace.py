"""M29 MCP compatibility API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.mcp_service import MCPService

router = APIRouter(tags=["mcp-workspace"])


class MCPServerCreateRequest(BaseModel):
    project_id: str | None = None
    name: str
    transport_type: str
    command: str = ""
    args: list[str] = Field(default_factory=list)
    cwd: str = ""
    env: dict[str, str] = Field(default_factory=dict)
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)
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
    return MCPService(get_settings(request)).overview()


@router.get("/api/mcp-servers")
def list_mcp_servers(request: Request, project_id: str | None = Query(default=None), enabled: bool | None = Query(default=None)) -> dict[str, Any]:
    return {"mcp_servers": MCPService(get_settings(request)).list_servers(project_id=project_id, enabled=enabled)}


@router.post("/api/mcp-servers")
def create_mcp_server(payload: MCPServerCreateRequest, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).create_server(
        project_id=payload.project_id,
        name=payload.name,
        transport_type=payload.transport_type,
        command=payload.command,
        args=payload.args,
        cwd=payload.cwd,
        env=payload.env,
        url=payload.url,
        headers=payload.headers,
        timeout_seconds=payload.timeout_seconds,
        auto_start=payload.auto_start,
        enabled=payload.enabled,
        tool_allowlist=payload.tool_allowlist,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.post("/api/mcp-config-imports")
def import_mcp_config(payload: MCPConfigImportRequest, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).import_config(
        project_id=payload.project_id,
        raw_config=payload.raw_config,
        source_format=payload.source_format,
        request_id=str(request.state.request_id),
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


@router.get("/api/mcp-servers/{server_id}/tools")
def list_mcp_server_tools(server_id: str, request: Request) -> dict[str, Any]:
    return {"mcp_server_tools": MCPService(get_settings(request)).list_tools(server_id=server_id)}


@router.patch("/api/mcp-servers/{server_id}/tools-cache")
def cache_mcp_server_tools(server_id: str, payload: MCPToolsCacheRequest, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).cache_tools(
        server_id=server_id,
        tools=payload.tools,
        request_id=str(request.state.request_id),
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


@router.post("/api/mcp-tool-invocations/{invocation_id}/approve")
def approve_mcp_tool_invocation(invocation_id: str, request: Request) -> dict[str, Any]:
    return MCPService(get_settings(request)).approve_invocation(invocation_id=invocation_id, request_id=str(request.state.request_id))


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
        request_id=str(request.state.request_id),
    )
