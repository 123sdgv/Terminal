from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_model(settings: Settings, *, identity_type: str = "core_ai", core: str | None = "gpt") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{core or 'external'}-fake",
        user_display_name=f"{identity_type} model",
        system_identity_type=identity_type,
        core_ai_binding=core if identity_type == "core_ai" else None,
        runtime_role="main_chat" if identity_type == "core_ai" else "creative_assistant",
        owner_scope_type="global" if identity_type == "core_ai" else "app_room_scoped",
        owner_space_id=None if identity_type == "core_ai" else "space-app-room-area",
        is_default_for_binding=identity_type == "core_ai",
    )


def test_m09_migration_adds_context_builder_tables(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert {"context_build_records", "context_build_record_items", "context_source_status_records"}.issubset(tables)


def test_context_build_is_deterministic_for_same_snapshot(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="deterministic")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="same input")
    client = TestClient(create_app(settings))
    payload = {"conversation_id": conversation["id"], "model_instance_id": model["id"], "max_context_messages": 40}

    first = client.post("/api/context-builds", headers={"X-Request-ID": "same-a"}, json=payload)
    second = client.post("/api/context-builds", headers={"X-Request-ID": "same-b"}, json=payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["plan_hash"] == second.json()["plan_hash"]
    assert first.json()["snapshot_hash"] == second.json()["snapshot_hash"]


def test_context_builder_uses_current_message_version_and_records_old_version_excluded(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="versions")
    created = ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="old text")
    old_version_id = created["message"]["active_version_id"]
    ConversationService(settings).edit_message(message_id=created["message"]["id"], content="new text")

    client = TestClient(create_app(settings))
    response = client.post("/api/context-builds", json={"conversation_id": conversation["id"], "model_instance_id": model["id"]})

    assert response.status_code == 200
    record = client.get(f"/api/context-build-records/{response.json()['context_build_record_id']}").json()["context_build_record"]
    included_text = "\n".join(item["content_snapshot"] for item in record["items"] if item["included"])
    excluded_old = [item for item in record["items"] if item["source_version_id"] == old_version_id]
    assert "new text" in included_text
    assert "old text" not in included_text
    assert excluded_old[0]["excluded_reason"] == "old_message_version_not_selected"


def test_external_model_public_memory_and_private_notebook_requests_are_denied(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_model(settings, identity_type="room_external_model", core=None)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="denied")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")

    client = TestClient(create_app(settings))
    response = client.post(
        "/api/context-builds",
        headers={"X-Request-ID": "m09-denied"},
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "requested_sources": ["system_identity", "messages", "public_core_memory", "private_notebook"],
            "required_sources": ["system_identity", "messages", "public_core_memory"],
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-CONTEXT-0403"
    connection = connect_sqlite(settings.database_path)
    try:
        statuses = connection.execute(
            "SELECT source_type, status FROM context_source_status_records ORDER BY source_type"
        ).fetchall()
    finally:
        close_quietly(connection)
    denied = {(row["source_type"], row["status"]) for row in statuses}
    assert ("public_core_memory", "permission_denied") in denied
    assert ("private_notebook", "permission_denied") in denied


def test_m11_space_memory_requested_source_is_implemented(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="not implemented")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")

    client = TestClient(create_app(settings))
    response = client.post(
        "/api/context-builds",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "requested_sources": ["system_identity", "messages", "space_memory"],
            "required_sources": ["system_identity", "messages"],
        },
    )

    assert response.status_code == 200
    statuses = response.json()["source_statuses"]
    space_status = next(item for item in statuses if item["source_type"] == "space_memory")
    assert space_status["requested"] is True
    assert space_status["status"] == "resolved"


def test_token_budget_records_unsent_items_and_context_badge_counts(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="budget")
    for index in range(5):
        ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content=f"long message {index} " * 20)

    client = TestClient(create_app(settings))
    response = client.post(
        "/api/context-builds",
        json={"conversation_id": conversation["id"], "model_instance_id": model["id"], "max_context_messages": 4, "token_budget": 30},
    )

    assert response.status_code == 200
    payload = response.json()
    assert "/4" in payload["context_badge_summary"]["messages"]
    assert any(item["excluded_reason"] == "over_token_budget" for item in payload["items_excluded"])


def test_old_context_record_preserves_snapshot_after_message_edit(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="immutable")
    created = ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="before edit")
    client = TestClient(create_app(settings))
    response = client.post("/api/context-builds", json={"conversation_id": conversation["id"], "model_instance_id": model["id"]})
    record_id = response.json()["context_build_record_id"]

    ConversationService(settings).edit_message(message_id=created["message"]["id"], content="after edit")
    record = client.get(f"/api/context-build-records/{record_id}").json()["context_build_record"]
    text = "\n".join(item["content_snapshot"] for item in record["items"])

    assert "before edit" in text
    assert "after edit" not in text


def test_other_core_raw_message_is_excluded_from_current_core_context(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    gpt = create_model(settings, identity_type="core_ai", core="gpt")
    claude = create_model(settings, identity_type="core_ai", core="claude")
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="isolation")
    ConversationService(settings).add_message(
        conversation_id=conversation["id"],
        role="assistant",
        content="gpt raw memory",
        author_type="core_ai",
        author_model_instance_id=str(gpt["id"]),
    )
    ConversationService(settings).add_message(
        conversation_id=conversation["id"],
        role="assistant",
        content="claude raw memory",
        author_type="core_ai",
        author_model_instance_id=str(claude["id"]),
    )

    client = TestClient(create_app(settings))
    response = client.post("/api/context-builds", json={"conversation_id": conversation["id"], "model_instance_id": claude["id"]})

    assert response.status_code == 200
    included = "\n".join(item["content_snapshot"] for item in response.json()["items_included"])
    excluded = {item["content_snapshot"]: item["excluded_reason"] for item in response.json()["items_excluded"]}
    assert "claude raw memory" in included
    assert excluded["gpt raw memory"] == "other_core_ai_raw_message"
