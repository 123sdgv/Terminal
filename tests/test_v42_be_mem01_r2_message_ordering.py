from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
import private_ai_terminal.repositories.conversation_repository as conversation_repository_module


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def create_core(settings: Settings, core_ai_type: str, upstream: str) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name=f"{core_ai_type} core",
        system_identity_type="core_ai",
        core_ai_binding=core_ai_type,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def test_same_timestamp_messages_keep_insertion_order_for_model_switch_summary(tmp_path: Path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    gpt = create_core(settings, "gpt", "gpt-fake")
    create_core(settings, "claude", "claude-fake")
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area", title="same timestamp")

    ids = iter(
        [
            "10000000000000000000000000000000",  # first user message
            "11000000000000000000000000000000",  # first version
            "12000000000000000000000000000000",  # first token stats
            "f0000000000000000000000000000000",  # assistant message; sorts last by UUID
            "f1000000000000000000000000000000",  # assistant version
            "f2000000000000000000000000000000",  # assistant token stats
            "20000000000000000000000000000000",  # final user message; sorts before assistant
            "21000000000000000000000000000000",  # final version
            "22000000000000000000000000000000",  # final token stats
        ]
    )
    monkeypatch.setattr(conversation_repository_module, "utc_now", lambda: "2026-07-31T00:00:00.000000Z")
    monkeypatch.setattr(conversation_repository_module, "new_id", lambda: next(ids))

    first = service.add_message(
        conversation_id=conversation["id"],
        role="user",
        content="先和 GPT 讨论 Project 文件归属。",
        author_type="user",
    )
    service.add_message(
        conversation_id=conversation["id"],
        role="assistant",
        content="GPT 建议文件默认归当前 Project。",
        parent_message_id=first["message"]["id"],
        author_type="core_ai",
        author_model_instance_id=str(gpt["id"]),
    )
    service.add_message(
        conversation_id=conversation["id"],
        role="user",
        content="准备切到 Claude，让它接着做。",
        author_type="user",
    )

    view = service.get_conversation_view(conversation["id"])
    assert [item["active_version"]["content"] for item in view["messages_on_active_path"]] == [
        "先和 GPT 讨论 Project 文件归属。",
        "GPT 建议文件默认归当前 Project。",
        "准备切到 Claude，让它接着做。",
    ]

    response = TestClient(create_app(settings)).post(
        "/api/model-switch-summaries/prepare",
        json={
            "conversation_id": conversation["id"],
            "source_core_ai_type": "gpt",
            "target_core_ai_type": "claude",
            "limit": 20,
        },
    )
    assert response.status_code == 200
    assert response.json()["selected_message_count"] == 2
