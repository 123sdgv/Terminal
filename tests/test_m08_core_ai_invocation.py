from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST_M08_M09 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, core_ai_type: str, upstream: str, *, default: bool = True) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name=f"{core_ai_type} core",
        system_identity_type="core_ai",
        core_ai_binding=core_ai_type,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=default,
    )


def create_external_spoof(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="claude-4.5-haiku",
        user_display_name="Claude",
        system_identity_type="room_external_model",
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
    )


def test_m08_migration_adds_core_invocation_tables(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M08_M09
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert {"core_ai_invocation_records", "third_person_summary_slots"}.issubset(tables)


def test_core_ai_chat_records_provider_context_tokens_and_audit(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    create_core(settings, "gpt", "gpt-fake-main")
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="gpt chat")

    client = TestClient(create_app(settings))
    response = client.post(
        "/api/core-ai/gpt/chat",
        headers={"X-Request-ID": "m08-success"},
        json={"conversation_id": conversation["id"], "content": "hello core", "max_context_messages": 40},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["core_ai_type"] == "gpt"
    assert payload["assistant_message_id"]
    assert payload["provider_invocation_record_id"]
    assert payload["context_build_record_id"]
    assert payload["token_usage"]["total_tokens"] is not None

    connection = connect_sqlite(settings.database_path)
    try:
        invocation = connection.execute("SELECT * FROM core_ai_invocation_records WHERE request_id = ?", ("m08-success",)).fetchone()
        provider = connection.execute("SELECT * FROM provider_invocation_records WHERE id = ?", (payload["provider_invocation_record_id"],)).fetchone()
        assistant = connection.execute("SELECT * FROM messages WHERE id = ?", (payload["assistant_message_id"],)).fetchone()
        audit_count = connection.execute("SELECT COUNT(*) AS count FROM logs WHERE request_id = ?", ("m08-success",)).fetchone()["count"]
    finally:
        close_quietly(connection)
    assert invocation["status"] == "completed"
    assert invocation["provider_invocation_record_id"] == payload["provider_invocation_record_id"]
    assert invocation["context_record_id"] == payload["context_build_record_id"]
    assert provider["status"] == "success"
    assert assistant["author_type"] == "core_ai"
    assert audit_count >= 1


def test_spoofed_room_external_model_cannot_call_core_mainline(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    spoof = create_external_spoof(settings)
    service = ModelInstanceService(settings)
    service.make_default_for_binding(model_instance_id=str(spoof["id"])) if False else None
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="spoof")

    client = TestClient(create_app(settings))
    response = client.post(
        "/api/core-ai/claude/current-model",
        json={"model_instance_id": spoof["id"]},
        headers={"X-Idempotency-Key": "m08-spoof-current-model"},
    )
    assert response.status_code == 400

    chat = client.post(
        "/api/core-ai/claude/chat",
        json={"conversation_id": conversation["id"], "content": "should fail"},
    )
    assert chat.status_code == 409
    assert chat.json()["error"]["code"] == "PTA-COREAI-1002"


def test_provider_error_does_not_create_completed_assistant_message(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    create_core(settings, "claude", "claude-fake-main")
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="provider failure")

    client = TestClient(create_app(settings))
    response = client.post(
        "/api/core-ai/claude/chat",
        headers={"X-Request-ID": "m08-provider-failure"},
        json={"conversation_id": conversation["id"], "content": "fail please", "scenario": "timeout"},
    )

    assert response.status_code == 504
    connection = connect_sqlite(settings.database_path)
    try:
        assistant_count = connection.execute(
            "SELECT COUNT(*) AS count FROM messages WHERE conversation_id = ? AND role = 'assistant'",
            (conversation["id"],),
        ).fetchone()["count"]
        invocation = connection.execute(
            "SELECT * FROM core_ai_invocation_records WHERE request_id = ?",
            ("m08-provider-failure",),
        ).fetchone()
        provider = connection.execute(
            "SELECT * FROM provider_invocation_records WHERE id = ?",
            (invocation["provider_invocation_record_id"],),
        ).fetchone()
    finally:
        close_quietly(connection)
    assert assistant_count == 0
    assert invocation["status"] == "failed"
    assert invocation["assistant_message_id"] is None
    assert provider["status"] == "timeout"


def test_core_model_switch_preserves_binding_and_mainline_context(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    old = create_core(settings, "claude", "claude-4.5-sonnet")
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="switch")
    first = ConversationService(settings).add_message(
        conversation_id=conversation["id"],
        role="assistant",
        content="old claude mainline",
        author_type="core_ai",
        author_model_instance_id=str(old["id"]),
    )
    new = create_core(settings, "claude", "claude-4.6-sonnet", default=False)
    ModelInstanceService(settings).make_default_for_binding(model_instance_id=str(new["id"]))

    client = TestClient(create_app(settings))
    response = client.post(
        "/api/core-ai/claude/chat",
        json={"conversation_id": conversation["id"], "content": "continue", "max_context_messages": 40},
    )

    assert response.status_code == 200
    record_id = response.json()["context_build_record_id"]
    context = client.get(f"/api/context-build-records/{record_id}").json()["context_build_record"]
    included_text = "\n".join(item["content_snapshot"] for item in context["items"] if item["included"])
    assert "old claude mainline" in included_text
    assert context["core_ai_binding"] == "claude"
    assert context["upstream_model_id"] == "claude-4.6-sonnet"
    assert first["message"]["author_model_instance_id"] == old["id"]
