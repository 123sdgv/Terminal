from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def test_conversation_view_returns_active_path_versions_and_backend_flags(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area", title="m10 view")
    created = service.add_message(conversation_id=conversation["id"], role="user", content="first text")
    service.edit_message(message_id=created["message"]["id"], content="edited text")
    client = TestClient(create_app(settings))

    response = client.get(f"/api/conversations/{conversation['id']}/view")

    assert response.status_code == 200
    payload = response.json()
    assert payload["conversation"]["id"] == conversation["id"]
    assert payload["operation_capabilities"]["ui_direct_database_access"] is False
    messages = payload["messages_on_active_path"]
    assert messages[0]["active_version"]["content"] == "edited text"
    assert messages[0]["versions_summary"]["count"] == 2
    assert messages[0]["versions_summary"]["has_history"] is True


def test_message_versions_route_returns_old_versions_without_overwriting(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area", title="m10 versions")
    created = service.add_message(conversation_id=conversation["id"], role="assistant", content="old answer")
    service.edit_message(message_id=created["message"]["id"], content="user edited answer")
    client = TestClient(create_app(settings))

    response = client.get(f"/api/messages/{created['message']['id']}/versions")

    assert response.status_code == 200
    contents = [item["content"] for item in response.json()["versions"]]
    assert contents == ["old answer", "user edited answer"]
