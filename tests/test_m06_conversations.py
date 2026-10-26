from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def test_create_message_generates_v1_and_token_stats(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area", title="chat")

    created = service.add_message(
        conversation_id=str(conversation["id"]),
        role="user",
        content="hello world",
        token_count=None,
        token_status="unknown",
    )

    message = created["message"]
    versions = created["versions"]
    assert versions[0]["version_number"] == 1
    assert versions[0]["content"] == "hello world"
    assert message["active_version_id"] == versions[0]["id"]
    assert message["char_count"] == len("hello world")
    assert message["token_status"] == "unknown"
    connection = connect_sqlite(settings.database_path)
    try:
        stats = connection.execute("SELECT COUNT(*) AS count FROM message_token_stats WHERE message_id = ?", (message["id"],)).fetchone()["count"]
    finally:
        close_quietly(connection)
    assert stats == 1


def test_edit_user_and_ai_messages_append_versions_without_overwrite(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area")
    u1 = service.add_message(conversation_id=str(conversation["id"]), role="user", content="U1 original")
    a1 = service.add_message(
        conversation_id=str(conversation["id"]),
        role="assistant",
        content="A1 original",
        parent_message_id=str(u1["message"]["id"]),
    )

    edited_user = service.edit_message(message_id=str(u1["message"]["id"]), content="U1 edited", expected_active_version_id=str(u1["message"]["active_version_id"]))
    edited_ai = service.edit_message(message_id=str(a1["message"]["id"]), content="A1 user edited")

    assert [version["content"] for version in edited_user["versions"]] == ["U1 original", "U1 edited"]
    assert [version["content"] for version in edited_ai["versions"]] == ["A1 original", "A1 user edited"]
    assert edited_ai["new_version"]["is_user_edited_assistant_message"] is True
    connection = connect_sqlite(settings.database_path)
    try:
        rows = connection.execute("SELECT content FROM message_versions WHERE message_id = ? ORDER BY version_number", (u1["message"]["id"],)).fetchall()
    finally:
        close_quietly(connection)
    assert [row["content"] for row in rows] == ["U1 original", "U1 edited"]


def test_u1_a1_edit_u1_and_regenerate_preserves_all_paths(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area")
    u1 = service.add_message(conversation_id=str(conversation["id"]), role="user", content="U1 v1")
    a1 = service.add_message(
        conversation_id=str(conversation["id"]),
        role="assistant",
        content="A1 old",
        parent_message_id=str(u1["message"]["id"]),
    )
    service.edit_message(message_id=str(u1["message"]["id"]), content="U1 v2")

    regenerated = service.regenerate_from_message(source_message_id=str(u1["message"]["id"]), assistant_content="A2 new")
    tree = service.get_history_tree(str(conversation["id"]))
    current_path = service.get_current_branch_path(str(conversation["id"]), branch_id=str(regenerated["branch"]["id"]))

    all_contents = []
    for message in tree["messages"]:
        all_contents.extend(version["content"] for version in message["versions"])
    assert {"U1 v1", "U1 v2", "A1 old", "A2 new"}.issubset(set(all_contents))
    assert len(tree["branches"]) == 2
    assert [message["id"] for message in current_path["messages"]] == [u1["message"]["id"], regenerated["assistant_message"]["id"]]
    assert a1["message"]["id"] not in [message["id"] for message in current_path["messages"]]


def test_truncate_changes_context_start_without_deleting_history(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area")
    u1 = service.add_message(conversation_id=str(conversation["id"]), role="user", content="first")
    a1 = service.add_message(conversation_id=str(conversation["id"]), role="assistant", content="second", parent_message_id=str(u1["message"]["id"]))

    truncated = service.truncate_from_message(message_id=str(a1["message"]["id"]))
    tree = service.get_history_tree(str(conversation["id"]))

    assert truncated["context_start_message_id"] == a1["message"]["id"]
    assert len(tree["messages"]) == 2
    assert {version["content"] for message in tree["messages"] for version in message["versions"]} == {"first", "second"}


def test_branch_tree_persists_after_service_reopen_and_stale_edit_conflicts(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area")
    u1 = service.add_message(conversation_id=str(conversation["id"]), role="user", content="original")
    old_version_id = str(u1["message"]["active_version_id"])
    service.edit_message(message_id=str(u1["message"]["id"]), content="edited once")
    service.regenerate_from_message(source_message_id=str(u1["message"]["id"]), assistant_content="branch answer")

    reopened_tree = ConversationService(settings).get_history_tree(str(conversation["id"]))

    assert len(reopened_tree["branches"]) == 2
    try:
        service.edit_message(
            message_id=str(u1["message"]["id"]),
            content="stale edit",
            expected_active_version_id=old_version_id,
        )
        raise AssertionError("stale edit should fail")
    except AppError as exc:
        assert exc.code == "PTA-CHAT-4090"


def test_conversation_api_current_path_and_history_tree(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-fake-main",
        user_display_name="gpt core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )
    client = TestClient(create_app(settings))
    conversation_response = client.post("/api/conversations", json={"space_id": "space-app-room-area", "title": "api chat"})
    assert conversation_response.status_code == 200
    conversation_id = conversation_response.json()["conversation"]["id"]

    u1 = client.post(f"/api/conversations/{conversation_id}/messages", json={"role": "user", "content": "hello"})
    assert u1.status_code == 200
    message_id = u1.json()["message"]["id"]
    edit = client.patch(f"/api/messages/{message_id}/edit", json={"content": "hello edited"})
    regen = client.post(f"/api/messages/{message_id}/regenerate", json={"core_ai_type": "gpt"})
    tree = client.get(f"/api/conversations/{conversation_id}/history-tree")

    assert edit.status_code == 200
    assert regen.status_code == 200
    assert tree.status_code == 200
    assert len(tree.json()["branches"]) == 2
    assert "hello edited" in str(tree.json())
    assert "已连接本地模拟模型。收到：hello edited" in str(tree.json())
