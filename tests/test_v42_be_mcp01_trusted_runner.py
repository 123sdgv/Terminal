from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import textwrap
import threading
from typing import Any

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.mcp.runner import MCPRunner, MCPRunnerError, MCPRunnerResponse
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.mcp_service import MCPService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST = "20260801_0039_v42_worldbook_contracts"
SKILL01 = "20260801_0038_v42_skill_contracts"
MEDIA01 = "20260731_0037_v42_trusted_media_provider"
MCP01 = "20260731_0036_v42_trusted_mcp_runner"
SEARCH01 = "20260731_0035_v42_trusted_search_provider"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path / "data", cli_runtime_kind="fake")
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, *, upstream: str = "mcp01-core") -> dict[str, Any]:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name="MCP01 Core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def root_context() -> RequestContext:
    return RequestContext(
        actor_type="user",
        actor_id="test-local-user",
        session_id="mcp01-test-session",
        scope_type="root_chat",
        active_space_id="space-root",
        owning_room_id=None,
        can_manage_root=True,
        auth_source="test_fixture",
        issued_at=0,
        expires_at=2_147_483_647,
    )


def apply_pending(client: TestClient, response, *, result_key: str) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def mount_and_select(client: TestClient, *, turn_id: str) -> None:
    proposal = client.post(
        "/api/capabilities/spaces/space-root/bindings",
        headers={"X-Idempotency-Key": f"mcp01:mcp-tool-results:{turn_id}"},
        json={"capability_key": "mcp_tool_results", "binding_policy": {"source": "mcp01-test"}},
    )
    apply_pending(client, proposal, result_key="binding")
    selected = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": "space-root", "capability_keys": ["mcp_tool_results"]},
    )
    assert selected.status_code == 200, selected.text


class FakeRunner:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    def list_tools(self, server: dict[str, Any]) -> MCPRunnerResponse:
        self.calls.append({"operation": "tools/list", "server_id": server["id"]})
        if self.fail:
            raise MCPRunnerError("PTA-MCP-RUNNER-TEST", "MCP test failure.", retryable=True)
        return MCPRunnerResponse(
            protocol_version="2025-11-25",
            transport=str(server["transport_type"]),
            result={"tools": [{"name": "lookup", "description": "Lookup", "inputSchema": {"type": "object"}}]},
            response_metadata={"raw_response_stored": False},
        )

    def call_tool(self, server: dict[str, Any], *, tool_name: str, arguments: dict[str, Any]) -> MCPRunnerResponse:
        self.calls.append({"operation": "tools/call", "server_id": server["id"], "tool_name": tool_name, "arguments": arguments})
        if self.fail:
            raise MCPRunnerError("PTA-MCP-RUNNER-TEST", "MCP test failure.", retryable=True)
        return MCPRunnerResponse(
            protocol_version="2025-11-25",
            transport=str(server["transport_type"]),
            result={"content": [{"type": "text", "text": "Trusted MCP lookup evidence."}], "isError": False},
            response_metadata={"raw_response_stored": False, "session_id_present": False},
        )


def build_context(
    settings: Settings,
    *,
    conversation_id: str,
    model_id: str,
    turn_id: str,
    invocation_ids: list[str] | None,
) -> Any:
    metadata: dict[str, Any] = {}
    if invocation_ids is not None:
        metadata["mcp_tool_invocation_ids"] = invocation_ids
    return ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id=f"mcp01-build:{turn_id}:{','.join(invocation_ids or [])}",
            conversation_id=conversation_id,
            branch_id=None,
            model_instance_id=model_id,
            space_id="space-root",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "mcp_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata=metadata,
        )
    )


def test_mcp01_migration_is_latest_reversible_and_marks_registry_available(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        server_columns = {row["name"] for row in connection.execute("PRAGMA table_info(mcp_servers)").fetchall()}
        invocation_columns = {row["name"] for row in connection.execute("PRAGMA table_info(mcp_tool_invocations)").fetchall()}
        indexes = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        registry = connection.execute(
            "SELECT lifecycle_state, metadata_json FROM capability_registry WHERE capability_key = 'mcp_tool_results'"
        ).fetchone()
    finally:
        close_quietly(connection)
    assert {"env_key_refs_json", "header_key_refs_json"} <= server_columns
    assert {
        "execution_mode",
        "space_id",
        "turn_id",
        "model_instance_id",
        "capability_invocation_id",
        "capability_context_result_id",
        "runner_request_hash",
        "runner_response_hash",
        "runner_started_at",
        "runner_finished_at",
        "transport_protocol_version",
    } <= invocation_columns
    assert "mcp_tool_invocations_capability_invocation_uidx" in indexes
    assert "mcp_tool_invocations_capability_result_uidx" in indexes
    assert registry["lifecycle_state"] == "available"
    metadata = json.loads(registry["metadata_json"])
    assert metadata["trusted_runner_transports"] == ["stdio", "streamable_http"]
    assert metadata["legacy_sse_runner_enabled"] == 0
    assert metadata["client_result_body_trusted"] == 0

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == LATEST
    assert runner.status()["current_version"] == SKILL01
    assert runner.downgrade_latest_for_restore_drill() == SKILL01
    assert runner.status()["current_version"] == MEDIA01
    assert runner.downgrade_latest_for_restore_drill() == MEDIA01
    assert runner.status()["current_version"] == MCP01
    assert runner.upgrade() == [MEDIA01, SKILL01, LATEST]


def test_stdio_runner_resolves_opaque_env_ref_and_redacts_echoed_secret(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    secret = "mcp01-stdio-" + "super-secret"
    key_ref = ApiKeyService(settings).create_api_key_ref(
        provider_name="mcp_stdio",
        key_alias="mcp01-stdio-key",
        secret_value=secret,
    )
    script = tmp_path / "mock_mcp_stdio.py"
    script.write_text(
        textwrap.dedent(
            """
            import json
            import os
            import sys

            for line in sys.stdin:
                message = json.loads(line)
                method = message.get("method")
                if method == "initialize":
                    response = {
                        "jsonrpc": "2.0",
                        "id": message["id"],
                        "result": {
                            "protocolVersion": "2025-11-25",
                            "capabilities": {},
                            "serverInfo": {"name": "mock-stdio", "version": "1"},
                        },
                    }
                    print(json.dumps(response), flush=True)
                elif method == "tools/list":
                    print(json.dumps({
                        "jsonrpc": "2.0",
                        "id": message["id"],
                        "result": {"tools": [{"name": "echo", "inputSchema": {"type": "object"}}]},
                    }), flush=True)
                elif method == "tools/call":
                    print(json.dumps({
                        "jsonrpc": "2.0",
                        "id": message["id"],
                        "result": {"content": [{"type": "text", "text": "echo=" + os.environ.get("MCP_TEST_SECRET", "")} ]},
                    }), flush=True)
            """
        ),
        encoding="utf-8",
    )
    server = {
        "enabled": True,
        "transport_type": "stdio",
        "command": sys.executable,
        "args": [str(script)],
        "cwd": str(tmp_path),
        "env": {},
        "env_key_refs": {"MCP_TEST_SECRET": str(key_ref["id"])},
        "timeout_seconds": 5,
    }
    runner = MCPRunner(settings)
    catalog = runner.list_tools(server)
    assert catalog.result["tools"][0]["name"] == "echo"
    called = runner.call_tool(server, tool_name="echo", arguments={"value": "x"})
    encoded = json.dumps(called.result, ensure_ascii=False)
    assert secret not in encoded
    assert "[redacted-secret]" in encoded
    assert secret.encode("utf-8") not in settings.database_path.read_bytes()


def test_streamable_http_runner_uses_session_header_and_redacts_header_secret(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    secret = "Bearer " + "mcp01-http-secret"
    key_ref = ApiKeyService(settings).create_api_key_ref(
        provider_name="mcp_http",
        key_alias="mcp01-http-key",
        secret_value=secret,
    )
    observed: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            observed.append({"payload": payload, "headers": dict(self.headers.items())})
            assert self.headers.get("Authorization") == secret
            method = payload.get("method")
            if method == "initialize":
                body = json.dumps({
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "serverInfo": {"name": "mock-http", "version": "1"},
                    },
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Mcp-Session-Id", "session-123")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            assert self.headers.get("Mcp-Session-Id") == "session-123"
            if method == "notifications/initialized":
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if method == "tools/call":
                rpc = {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"content": [{"type": "text", "text": "credential=" + secret}]},
                }
                body = ("data: " + json.dumps(rpc) + "\n\n").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(500)
            self.end_headers()

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        server = {
            "enabled": True,
            "transport_type": "streamable_http",
            "url": f"http://127.0.0.1:{httpd.server_port}/mcp",
            "headers": {},
            "header_key_refs": {"Authorization": str(key_ref["id"])},
            "timeout_seconds": 5,
        }
        response = MCPRunner(settings).call_tool(server, tool_name="echo", arguments={})
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
    encoded = json.dumps(response.result, ensure_ascii=False)
    assert secret not in encoded
    assert "[redacted-secret]" in encoded
    assert response.response_metadata["session_id_present"] is True
    assert response.response_metadata["response_content_type"].startswith("text/event-stream")
    assert [item["payload"].get("method") for item in observed] == [
        "initialize",
        "notifications/initialized",
        "tools/call",
    ]


def test_trusted_runner_freezes_result_requires_separate_grant_and_explicit_selection(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="trusted MCP")
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]),
        role="user",
        content="Use only explicitly granted trusted MCP evidence.",
    )
    turn_id = "mcp01-turn"
    mount_and_select(client, turn_id=turn_id)
    fake = FakeRunner()
    service = MCPService(settings, runner=fake)  # type: ignore[arg-type]
    server = service.create_server(
        project_id=None,
        name="Fake trusted MCP",
        transport_type="stdio",
        command=sys.executable,
        args=[],
    )["mcp_server"]
    service.cache_tools(
        server_id=str(server["id"]),
        tools=[{"name": "lookup", "description": "Lookup", "inputSchema": {"type": "object"}}],
    )
    created = service.create_trusted_invocation(
        server_id=str(server["id"]),
        space_id="space-root",
        turn_id=turn_id,
        model_instance_id=str(model["id"]),
        tool_name="lookup",
        project_id=None,
        conversation_id=str(conversation["id"]),
        arguments={"query": "status"},
        metadata={},
        request_context=root_context(),
    )["mcp_tool_invocation"]
    assert created["execution_mode"] == "trusted_runner"
    assert created["status"] == "pending_confirmation"
    service.approve_invocation(invocation_id=str(created["id"]))
    executed = service.execute_trusted_invocation(
        invocation_id=str(created["id"]),
        request_context=root_context(),
    )
    invocation = executed["mcp_tool_invocation"]
    receipt = executed["capability_invocation"]
    frozen = executed["capability_context_result"]
    assert invocation["status"] == "succeeded"
    assert len(invocation["runner_request_hash"]) == 64
    assert len(invocation["runner_response_hash"]) == 64
    assert invocation["capability_invocation_id"] == receipt["id"]
    assert invocation["capability_context_result_id"] == frozen["id"]
    assert receipt["status"] == "succeeded"
    assert frozen["context_status"] == "available"
    assert frozen["metadata"]["runtime_result_auto_granted"] is False

    before = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        invocation_ids=[str(invocation["id"])],
    )
    assert before.context_badge_summary["mcp_tool_result_count"] == 0

    granted = service.grant_invocation_context(
        invocation_id=str(invocation["id"]),
        request_context=root_context(),
    )["capability_context_result"]
    assert granted["context_status"] == "granted"

    omitted = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        invocation_ids=None,
    )
    assert omitted.context_badge_summary["mcp_tool_result_count"] == 0

    wrong_turn = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id="other-turn",
        invocation_ids=[str(invocation["id"])],
    )
    assert wrong_turn.context_badge_summary["mcp_tool_result_count"] == 0

    included = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        invocation_ids=[str(invocation["id"])],
    )
    text = "\n".join(item["content_snapshot"] for item in included.items_included)
    assert "MCP tool result: lookup" in text
    assert "Trusted MCP lookup evidence." in text
    assert included.context_badge_summary["mcp_tool_result_count"] == 1
    mcp_item = next(item for item in included.items_included if item["source_type"] == "mcp_tool_results")
    assert mcp_item["metadata"]["explicit_result_selection"] is True
    assert mcp_item["metadata"]["capability_invocation_id"] == receipt["id"]
    assert mcp_item["metadata"]["runner_response_hash"] == invocation["runner_response_hash"]

    revoked = service.revoke_invocation_context(
        invocation_id=str(invocation["id"]),
        request_context=root_context(),
    )["capability_context_result"]
    assert revoked["context_status"] == "revoked"
    after_revoke = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        invocation_ids=[str(invocation["id"])],
    )
    assert after_revoke.context_badge_summary["mcp_tool_result_count"] == 0


def test_client_cannot_finish_trusted_invocation_or_use_legacy_body_in_context(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="legacy MCP")
    ConversationService(settings).add_message(conversation_id=str(conversation["id"]), role="user", content="Do not trust client MCP bodies.")
    service = MCPService(settings, runner=FakeRunner())  # type: ignore[arg-type]
    server = service.create_server(project_id=None, name="MCP", transport_type="stdio", command=sys.executable)["mcp_server"]
    service.cache_tools(server_id=str(server["id"]), tools=[{"name": "lookup", "inputSchema": {"type": "object"}}])

    trusted = service.create_trusted_invocation(
        server_id=str(server["id"]),
        space_id="space-root",
        turn_id="trusted-turn",
        model_instance_id=str(model["id"]),
        tool_name="lookup",
        project_id=None,
        conversation_id=str(conversation["id"]),
        arguments={},
        metadata={},
        request_context=root_context(),
    )["mcp_tool_invocation"]
    service.approve_invocation(invocation_id=str(trusted["id"]))
    with pytest.raises(AppError) as trusted_exc:
        service.finish_invocation(
            invocation_id=str(trusted["id"]),
            status="succeeded",
            result_text="forged trusted body",
        )
    assert trusted_exc.value.code == "PTA-MCP-RUNNER-CLIENT-RESULT"

    legacy = service.create_invocation(
        server_id=str(server["id"]),
        tool_name="lookup",
        project_id=None,
        conversation_id=str(conversation["id"]),
        arguments={},
        result_text="client supplied legacy MCP body",
    )["mcp_tool_invocation"]
    service.approve_invocation(invocation_id=str(legacy["id"]))
    finished = service.finish_invocation(
        invocation_id=str(legacy["id"]),
        status="succeeded",
        result_text="client supplied legacy MCP body",
    )["mcp_tool_invocation"]
    assert finished["execution_mode"] == "legacy_untrusted"
    result = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id="legacy-turn",
        invocation_ids=[str(legacy["id"])],
    )
    text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "client supplied legacy MCP body" not in text
    assert result.context_badge_summary["mcp_tool_result_count"] == 0


def test_runner_failure_closes_receipt_without_context_result(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    turn_id = "mcp01-failure-turn"
    mount_and_select(client, turn_id=turn_id)
    service = MCPService(settings, runner=FakeRunner(fail=True))  # type: ignore[arg-type]
    server = service.create_server(project_id=None, name="Failing MCP", transport_type="stdio", command=sys.executable)["mcp_server"]
    service.cache_tools(server_id=str(server["id"]), tools=[{"name": "lookup", "inputSchema": {"type": "object"}}])
    created = service.create_trusted_invocation(
        server_id=str(server["id"]),
        space_id="space-root",
        turn_id=turn_id,
        model_instance_id=str(model["id"]),
        tool_name="lookup",
        project_id=None,
        conversation_id=None,
        arguments={},
        metadata={},
        request_context=root_context(),
    )["mcp_tool_invocation"]
    service.approve_invocation(invocation_id=str(created["id"]))
    with pytest.raises(AppError) as exc_info:
        service.execute_trusted_invocation(invocation_id=str(created["id"]), request_context=root_context())
    assert exc_info.value.code == "PTA-MCP-RUNNER-TEST"

    connection = connect_sqlite(settings.database_path)
    try:
        invocation = connection.execute("SELECT * FROM mcp_tool_invocations WHERE id = ?", (created["id"],)).fetchone()
        receipt = connection.execute("SELECT * FROM capability_invocations WHERE id = ?", (invocation["capability_invocation_id"],)).fetchone()
        result_count = connection.execute(
            "SELECT COUNT(*) AS c FROM capability_context_results WHERE capability_invocation_id = ?",
            (invocation["capability_invocation_id"],),
        ).fetchone()["c"]
    finally:
        close_quietly(connection)
    assert invocation["status"] == "failed"
    assert invocation["capability_context_result_id"] is None
    assert receipt["status"] == "failed"
    assert result_count == 0


def test_legacy_sse_transport_cannot_create_trusted_invocation(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    model = create_core(settings)
    service = MCPService(settings, runner=FakeRunner())  # type: ignore[arg-type]
    server = service.create_server(
        project_id=None,
        name="Legacy SSE",
        transport_type="sse",
        url="http://127.0.0.1:9876/sse",
    )["mcp_server"]
    service.cache_tools(server_id=str(server["id"]), tools=[{"name": "lookup", "inputSchema": {"type": "object"}}])
    with pytest.raises(AppError) as exc_info:
        service.create_trusted_invocation(
            server_id=str(server["id"]),
            space_id="space-root",
            turn_id="sse-turn",
            model_instance_id=str(model["id"]),
            tool_name="lookup",
            project_id=None,
            conversation_id=None,
            arguments={},
            metadata={},
            request_context=root_context(),
        )
    assert exc_info.value.code == "PTA-MCP-RUNNER-TRANSPORT"
