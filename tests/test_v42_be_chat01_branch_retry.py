from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.chat_shell_service import ChatShellService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def upgrade(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, core: str = "gpt") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{core}-fake-main",
        user_display_name=f"{core} core",
        system_identity_type="core_ai",
        core_ai_binding=core,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def initial_turn(client: TestClient, conversation_id: str, content: str = "ORIGINAL_USER") -> dict:
    response = client.post(
        "/api/core-ai/gpt/chat",
        headers={"X-Request-ID": "chat01-initial"},
        json={"conversation_id": conversation_id, "content": content},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_room_via_permission(client: TestClient, *, name: str, key: str) -> dict:
    proposed = client.post(
        "/api/spaces",
        headers={"X-Idempotency-Key": key},
        json={"parent_id": "space-app-room-area", "space_type": "app_room", "name": name},
    )
    assert proposed.status_code == 200, proposed.text
    pending_id = proposed.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]["space"]


def test_retry_clones_frozen_context_and_never_reads_previous_sibling(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area", title="retry")
    client = TestClient(create_app(settings))
    first = initial_turn(client, conversation["id"])

    # Change the shared message node after the original response. A retry must use
    # the exact version frozen in the original CTX, not the newly active version.
    service.edit_message(message_id=first["user_message_id"], content="LATER_EDIT_MUST_NOT_ENTER_RETRY")

    response = client.post(
        f"/api/conversations/{conversation['id']}/regenerate",
        headers={"X-Request-ID": "chat01-retry"},
        json={"message_id": first["assistant_message_id"]},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["context_build_record_id"] != first["context_build_record_id"]
    assert payload["context_badge_summary"]["retry_context_cloned"] is True
    assert payload["context_badge_summary"]["source_context_record_id"] == first["context_build_record_id"]
    assert "ORIGINAL_USER" in payload["assistant_message"]["metadata"]["created_by_operation"] or payload["assistant_message_id"]

    ctx = client.get(f"/api/context-build-records/{payload['context_build_record_id']}").json()["context_build_record"]
    included = "\n".join(item["content_snapshot"] for item in ctx["items"] if item["included"])
    assert "ORIGINAL_USER" in included
    assert "LATER_EDIT_MUST_NOT_ENTER_RETRY" not in included
    assert "已连接本地模拟模型。收到：ORIGINAL_USER" not in included

    path = client.get(
        f"/api/conversations/{conversation['id']}/view",
        params={"branch_id": payload["branch"]["id"]},
    ).json()["messages_on_active_path"]
    contents = [item["active_version"]["content"] for item in path]
    assert contents[0] == "ORIGINAL_USER"
    assert first["assistant_message_id"] not in [item["message"]["id"] for item in path]
    assert payload["assistant_message_id"] in [item["message"]["id"] for item in path]


def test_save_and_send_appends_version_forks_and_invokes_real_model(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area", title="save send")
    client = TestClient(create_app(settings))
    first = initial_turn(client, conversation["id"], "OLD_USER")

    response = client.post(
        f"/api/conversations/{conversation['id']}/save-and-send",
        headers={"X-Request-ID": "chat01-save-send"},
        json={
            "message_id": first["user_message_id"],
            "content": "EDITED_USER_FOR_NEW_BRANCH",
            "core_ai_type": "gpt",
            "expected_active_version_id": service.get_history_tree(conversation["id"])["messages"][0]["active_version_id"],
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["edited_message_version"]["version_number"] == 2
    assert payload["frozen_parent_version_id"] == payload["edited_message_version"]["id"]

    versions = client.get(f"/api/messages/{first['user_message_id']}/versions").json()["versions"]
    assert [item["content"] for item in versions] == ["OLD_USER", "EDITED_USER_FOR_NEW_BRANCH"]

    path = client.get(
        f"/api/conversations/{conversation['id']}/view",
        params={"branch_id": payload["branch"]["id"]},
    ).json()["messages_on_active_path"]
    contents = [item["active_version"]["content"] for item in path]
    assert contents[0] == "EDITED_USER_FOR_NEW_BRANCH"
    assert "已连接本地模拟模型。收到：EDITED_USER_FOR_NEW_BRANCH" in contents[-1]
    assert first["assistant_message_id"] not in [item["message"]["id"] for item in path]

    ctx = client.get(f"/api/context-build-records/{payload['context_build_record_id']}").json()["context_build_record"]
    included = "\n".join(item["content_snapshot"] for item in ctx["items"] if item["included"])
    assert "EDITED_USER_FOR_NEW_BRANCH" in included
    assert "已连接本地模拟模型。收到：OLD_USER" not in included


def test_new_from_message_copies_active_path_without_501(tmp_path: Path, monkeypatch) -> None:
    settings = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-app-room-area", title="source")
    client = TestClient(create_app(settings))
    first = initial_turn(client, conversation["id"], "COPY_ME")

    # Force the low-level query to return the assistant before its parent user
    # message. The public view must still reconstruct parent-before-child order.
    original_select_where = ChatShellService._select_where

    def reversed_message_query(self, connection, table, where, params, order_by="created_at, id"):
        rows = original_select_where(self, connection, table, where, params, order_by=order_by)
        return list(reversed(rows)) if table == "messages" else rows

    monkeypatch.setattr(ChatShellService, "_select_where", reversed_message_query)

    response = client.post(
        f"/api/conversations/{conversation['id']}/new-from-message",
        json={"message_id": first["assistant_message_id"], "title": "copied conversation"},
    )
    assert response.status_code == 200, response.text
    copied = response.json()
    assert copied["conversation"]["id"] != conversation["id"]
    assert copied["conversation"]["title"] == "copied conversation"
    assert len(copied["copied_messages"]) == 2
    copied_view = client.get(f"/api/conversations/{copied['conversation']['id']}/view").json()
    copied_contents = [item["active_version"]["content"] for item in copied_view["messages_on_active_path"]]
    assert copied_contents[0] == "COPY_ME"
    assert copied_contents[1].startswith("已连接本地模拟模型")


def test_legacy_regenerate_route_ignores_caller_supplied_assistant_text(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    client = TestClient(create_app(settings))
    first = initial_turn(client, conversation["id"], "SAFE_TRIGGER")

    response = client.post(
        f"/api/messages/{first['assistant_message_id']}/regenerate",
        json={"assistant_content": "MALICIOUS_CALLER_FAKE_AI_TEXT"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    versions = client.get(f"/api/messages/{payload['assistant_message_id']}/versions").json()["versions"]
    assert "MALICIOUS_CALLER_FAKE_AI_TEXT" not in versions[0]["content"]
    assert versions[0]["content"].startswith("已连接本地模拟模型")


def test_provider_failure_records_failed_retry_without_inserting_fake_reply(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    client = TestClient(create_app(settings))
    first = initial_turn(client, conversation["id"], "FAILURE_PARENT")

    response = client.post(
        f"/api/conversations/{conversation['id']}/regenerate",
        headers={"X-Request-ID": "chat01-retry-failure"},
        json={"message_id": first["assistant_message_id"], "scenario": "timeout"},
    )
    assert response.status_code == 504
    connection = connect_sqlite(settings.database_path)
    try:
        invocation = connection.execute(
            "SELECT * FROM core_ai_invocation_records WHERE request_id = ? ORDER BY started_at DESC LIMIT 1",
            ("chat01-retry-failure",),
        ).fetchone()
        fake_count = connection.execute(
            "SELECT COUNT(*) AS count FROM message_versions WHERE content = ?",
            ("MALICIOUS_CALLER_FAKE_AI_TEXT",),
        ).fetchone()["count"]
    finally:
        close_quietly(connection)
    assert invocation["status"] == "failed"
    assert invocation["context_record_id"]
    assert invocation["assistant_message_id"] is None
    assert fake_count == 0


def test_room_chat_scope_hides_other_room_conversations_and_messages(tmp_path: Path) -> None:
    settings = Settings(
        app_env="development",
        data_dir=tmp_path,
        debug=False,
        **{"local_session_secret": "v42-chat01-scope-signing-material-0001"},
    )
    DatabaseService(settings).upgrade()
    create_core(settings)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200

    room_a = create_room_via_permission(client, name="Chat Room A", key="chat01-room-a")
    room_b = create_room_via_permission(client, name="Chat Room B", key="chat01-room-b")
    conv_a = client.post("/api/conversations", json={"space_id": room_a["id"], "title": "A"}).json()["conversation"]
    conv_b = client.post("/api/conversations", json={"space_id": room_b["id"], "title": "B"}).json()["conversation"]
    msg_b = client.post(
        f"/api/conversations/{conv_b['id']}/messages",
        json={"role": "user", "content": "ROOM_B_SECRET_SENTINEL"},
    ).json()["message"]

    switched = client.post("/api/session/context/switch", json={"space_id": room_a["id"]})
    assert switched.status_code == 200

    listed = client.get("/api/conversations")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["conversations"]] == [conv_a["id"]]

    assert client.get(f"/api/conversations/{conv_b['id']}/view").status_code == 404
    cross_edit = client.patch(f"/api/messages/{msg_b['id']}/edit", json={"content": "stolen"})
    assert cross_edit.status_code == 403
    assert cross_edit.json()["error"]["code"] == "PTA-CHAT-SCOPE-0403"
    cross_chat = client.post(
        "/api/core-ai/gpt/chat",
        json={"conversation_id": conv_b["id"], "content": "steal"},
    )
    assert cross_chat.status_code == 403

    allowed = client.post(
        "/api/core-ai/gpt/chat",
        json={"conversation_id": conv_a["id"], "content": "room a allowed"},
    )
    assert allowed.status_code == 200, allowed.text
