from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def upgrade(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-mcp-test",
        user_display_name="GPT MCP Test",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def test_m29_imports_common_mcpservers_json_and_redacts_secrets(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    project = client.post("/api/projects", json={"name": "MCP Project"}).json()["project"]

    payload = {
        "project_id": project["id"],
        "raw_config": {
            "mcpServers": {
                "filesystem": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/Terminal"],
                    "env": {"MCP_API_KEY": "secret-value"},
                },
                "remote": {
                    "transport": "sse",
                    "url": "http://127.0.0.1:8765/sse",
                    "headers": {"Authorization": "Bearer secret"},
                },
            }
        },
    }
    response = client.post("/api/mcp-config-imports", json=payload)
    assert response.status_code == 200
    imported = response.json()["mcp_servers"]
    assert {item["transport_type"] for item in imported} == {"stdio", "sse"}
    stdio_server = next(item for item in imported if item["transport_type"] == "stdio")
    assert stdio_server["env"]["MCP_API_KEY"] == "***"
    remote_server = next(item for item in imported if item["transport_type"] == "sse")
    assert remote_server["headers"]["Authorization"] == "***"
    assert response.json()["mcp_config_import"]["status"] == "succeeded"


def test_m29_diagnostics_and_tool_cache_allow_degraded_schema(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    server = client.post(
        "/api/mcp-servers",
        json={"name": "local stdio", "transport_type": "stdio", "command": "uvx", "args": ["mcp-server-demo"]},
    ).json()["mcp_server"]

    diagnostic = client.post(f"/api/mcp-servers/{server['id']}/diagnose", json={"stderr_excerpt": "demo stderr"}).json()
    assert diagnostic["mcp_connection_diagnostic"]["status"] == "degraded"
    assert diagnostic["mcp_connection_diagnostic"]["metadata"]["real_network_or_process_started"] is False

    tools = client.patch(
        f"/api/mcp-servers/{server['id']}/tools-cache",
        json={
            "tools": [
                {"name": "read_file", "description": "Read a file", "inputSchema": {"type": "object"}},
                {"name": "delete_file", "description": "Dangerous", "inputSchema": "not a dict"},
            ]
        },
    ).json()["mcp_server_tools"]
    assert len(tools) == 2
    bad_tool = next(item for item in tools if item["tool_name"] == "delete_file")
    assert bad_tool["schema_status"] == "degraded"
    assert bad_tool["dangerous_hint"] is True


def test_m29_invocation_requires_approval_before_result_and_context(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="mcp context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="Use an MCP result.")
    client = TestClient(create_app(settings))
    project = client.post("/api/projects", json={"name": "MCP Context Project"}).json()["project"]
    server = client.post(
        "/api/mcp-servers",
        json={"project_id": project["id"], "name": "manual mcp", "transport_type": "streamable_http", "url": "http://127.0.0.1:9000/mcp"},
    ).json()["mcp_server"]
    client.patch(f"/api/mcp-servers/{server['id']}/tools-cache", json={"tools": [{"name": "lookup", "inputSchema": {"type": "object"}}]})
    invocation = client.post(
        f"/api/mcp-servers/{server['id']}/tool-invocations",
        json={
            "project_id": project["id"],
            "conversation_id": conversation["id"],
            "tool_name": "lookup",
            "arguments": {"query": "status"},
            "result_text": "MCP lookup result text.",
        },
    ).json()["mcp_tool_invocation"]

    blocked = client.post(
        f"/api/mcp-tool-invocations/{invocation['id']}/finish",
        json={"status": "succeeded", "result_text": "MCP lookup result text."},
    )
    assert blocked.status_code == 403

    approved = client.post(f"/api/mcp-tool-invocations/{invocation['id']}/approve").json()["mcp_tool_invocation"]
    assert approved["status"] == "approved"
    finished = client.post(
        f"/api/mcp-tool-invocations/{invocation['id']}/finish",
        json={"status": "succeeded", "result_text": "MCP lookup result text."},
    ).json()["mcp_tool_invocation"]
    assert finished["confirmed_by_user"] is True

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m29-mcp-context",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "mcp_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"project_id": project["id"], "mcp_tool_invocation_ids": [invocation["id"]]},
        )
    )
    text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "MCP tool result: lookup" in text
    assert "does not grant extra file, memory" in text
    assert result.context_badge_summary["mcp_tool_result_count"] == 1
    assert result.context_badge_summary["mcp_tool_results_used"] is True


def test_m29_external_model_needs_explicit_mcp_tool_results_grant(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="mcp external")
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="external-mcp-test",
        user_display_name="External MCP Test",
        system_identity_type="tool_model",
        core_ai_binding=None,
        runtime_role="tool_helper",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
        allowed_tools=[],
    )
    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m29-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=str(model["id"]),
                requested_sources=("system_identity", "messages", "mcp_tool_results"),
                required_sources=("system_identity", "messages"),
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"


def test_m29_shell_health_and_static_markers(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    health = client.get("/health").json()
    assert health["business_features"]["v312_mcp_compat"] == "implemented_in_m29_stdio_streamable_http_sse_registry"
    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v312_mcp_compat"] == "implemented_in_m29_compatibility_first"
    assert shell["permission_status_summary"]["mcp_tool_invocation_requires_confirmation"] is True
    root = Path(__file__).resolve().parents[1]
    html = (root / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    js = (root / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")
    assert "mcp-server-count" in html
    assert "renderMcpPanel" in js
