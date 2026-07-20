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


def test_edit_message_api_generates_new_version_through_backend_service(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="m10 edit")
    created = ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="before")
    client = TestClient(create_app(settings))

    response = client.post(f"/api/messages/{created['message']['id']}/edit", json={"content": "after"})

    assert response.status_code == 200
    versions = client.get(f"/api/messages/{created['message']['id']}/versions").json()["versions"]
    assert [item["content"] for item in versions] == ["before", "after"]


def test_m10_operation_routes_are_registered(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    schema = client.get("/openapi.json").json()
    paths = schema["paths"]

    assert "/api/conversations/{conversation_id}/regenerate" in paths
    assert "/api/conversations/{conversation_id}/truncate" in paths
    assert "/api/conversations/{conversation_id}/new-from-message" in paths
    assert "/api/messages/{message_id}/edit" in paths
