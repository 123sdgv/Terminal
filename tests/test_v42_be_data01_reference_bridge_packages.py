from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.space_service import SpaceService

LATEST = "20260801_0039_v42_worldbook_contracts"


def upgrade(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings, TestClient(create_app(settings))


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-bridge-package",
        user_display_name="GPT Bridge Package",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def make_turn(client: TestClient, conversation_id: str, text: str) -> dict:
    response = client.post(
        "/api/core-ai/gpt/chat",
        headers={"X-Request-ID": f"bridge-turn-{text}"},
        json={"conversation_id": conversation_id, "content": text},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_session(client: TestClient, source_id: str, target_id: str, *, key: str = "bridge-session-1") -> dict:
    response = client.post(
        "/api/reference-bridge/sessions",
        headers={"X-Idempotency-Key": key},
        json={"source_conversation_id": source_id, "target_conversation_id": target_id},
    )
    assert response.status_code == 200, response.text
    return response.json()


def activate_memory(settings: Settings, *, space_id: str, bridgeable: bool) -> dict:
    memory = MemoryService(settings)
    candidate = memory.create_candidate(
        owner_scope="app_room",
        owner_space_id=space_id,
        title="Bridge memory",
        summary="Bridge summary",
        content="BRIDGEABLE_MEMORY_BODY",
        created_by_actor_type="core_ai",
        metadata={"bridgeable": bridgeable},
    )
    proposal = memory.propose_activate(card_id=candidate["id"])
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposal["pending_change"]["id"])
    pending.apply_change(pending_change_id=proposal["pending_change"]["id"])
    return memory.get_card(candidate["id"])


def test_bridge_package_migration_and_overview(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {
            "reference_bridge_sessions",
            "reference_bridge_selections",
            "reference_bridge_packages",
            "reference_bridge_package_items",
        } <= tables
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)
    overview = client.get("/api/reference-bridge/overview")
    assert overview.status_code == 200
    assert overview.json()["frozen_txt"] is True
    assert overview.json()["auto_context_injection"] is False
    assert overview.json()["long_term_access_granted"] is False


def test_selecting_session_blocks_send_until_cancel(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area", title="source")
    target = service.create_conversation(space_id="space-app-room-area", title="target")
    make_turn(client, source["id"], "SOURCE_BEFORE_LOCK")
    session = create_session(client, source["id"], target["id"])["session"]

    blocked = client.post(
        "/api/core-ai/gpt/chat",
        json={"conversation_id": target["id"], "content": "MUST_NOT_SEND"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "PTA-BRIDGE_V42_SEND-4091"
    assert blocked.json()["error"]["details"]["session_id"] == session["id"]

    cancelled = client.post(f"/api/reference-bridge/sessions/{session['id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["session"]["status"] == "cancelled"
    sent = client.post(
        "/api/core-ai/gpt/chat",
        json={"conversation_id": target["id"], "content": "SEND_AFTER_CANCEL"},
    )
    assert sent.status_code == 200, sent.text


def test_message_selection_is_server_resolved_and_forbidden_types_are_rejected(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area")
    target = service.create_conversation(space_id="space-app-room-area")
    turn = make_turn(client, source["id"], "MESSAGE_SENTINEL")
    session = create_session(client, source["id"], target["id"])["session"]

    selected = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={
            "selection_type": "message_body",
            "source_id": turn["user_message_id"],
        },
    )
    assert selected.status_code == 200, selected.text
    assert "snapshot_text" not in selected.json()["selection"]
    preview = client.get(f"/api/reference-bridge/sessions/{session['id']}/preview").json()
    item = preview["groups"]["message_body"][0]
    assert item["snapshot_text"] == "MESSAGE_SENTINEL"
    assert item["snapshot_hash"] == hashlib.sha256(b"MESSAGE_SENTINEL").hexdigest()

    for forbidden in ["private_notebook", "cot", "ctx", "tool_trace", "document", "image", "code_package", "canvas"]:
        response = client.post(
            f"/api/reference-bridge/sessions/{session['id']}/select",
            json={"selection_type": forbidden, "source_id": "attacker-supplied"},
        )
        assert response.status_code == 403, (forbidden, response.text)

    injected = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={
            "selection_type": "message_body",
            "source_id": turn["assistant_message_id"],
            "content": "CLIENT_SUPPLIED_BODY_MUST_BE_REJECTED",
        },
    )
    assert injected.status_code == 422


def test_system_tool_and_cross_source_conversation_messages_are_rejected(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area")
    other = service.create_conversation(space_id="space-app-room-area")
    target = service.create_conversation(space_id="space-app-room-area")
    system_message = service.add_message(conversation_id=source["id"], role="system", content="SYSTEM_SECRET")
    other_message = service.add_message(conversation_id=other["id"], role="user", content="OTHER_ROOM_TEXT")
    session = create_session(client, source["id"], target["id"])["session"]

    system_denied = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={"selection_type": "message_body", "source_id": system_message["message"]["id"]},
    )
    assert system_denied.status_code == 403
    cross_denied = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={"selection_type": "message_body", "source_id": other_message["message"]["id"]},
    )
    assert cross_denied.status_code == 403


def test_confirm_freezes_txt_creates_artifact_and_source_edits_do_not_change_package(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area")
    target = service.create_conversation(space_id="space-app-room-area")
    turn = make_turn(client, source["id"], "FROZEN_SOURCE_V1")
    session = create_session(client, source["id"], target["id"])["session"]
    selection = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={"selection_type": "message_body", "source_id": turn["user_message_id"]},
    )
    assert selection.status_code == 200, selection.text

    confirmed = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/confirm",
        headers={"X-Idempotency-Key": "bridge-confirm-1"},
        json={},
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    package = payload["package"]
    assert package["status"] == "frozen"
    assert payload["artifact"]["artifact_type"] == "reference_bridge_txt"
    assert payload["auto_context_injection"] is False
    artifact_id = payload["artifact"]["id"]
    before = client.post(f"/api/artifacts/{artifact_id}/copy-content").json()["content_text"]
    assert "FROZEN_SOURCE_V1" in before
    assert "Long-Term-Access: false" in before
    assert "Auto-Context-Injection: false" in before

    service.edit_message(message_id=turn["user_message_id"], content="SOURCE_EDITED_AFTER_CONFIRM")
    after = client.post(f"/api/artifacts/{artifact_id}/copy-content").json()["content_text"]
    assert after == before
    assert "SOURCE_EDITED_AFTER_CONFIRM" not in after

    replay = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/confirm",
        headers={"X-Idempotency-Key": "bridge-confirm-1"},
        json={},
    )
    assert replay.status_code == 200
    assert replay.json()["package"]["id"] == package["id"]

    archive = client.get(f"/api/conversations/{target['id']}/artifacts").json()
    assert archive["artifacts"][0]["artifact_type"] == "reference_bridge_txt"


def test_attach_returns_input_attachment_but_does_not_grant_model_context(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area")
    target = service.create_conversation(space_id="space-app-room-area")
    turn = make_turn(client, source["id"], "ATTACH_TEXT")
    session = create_session(client, source["id"], target["id"])["session"]
    client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={"selection_type": "message_body", "source_id": turn["assistant_message_id"]},
    )
    package = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/confirm",
        headers={"X-Idempotency-Key": "bridge-confirm-attach"},
        json={},
    ).json()["package"]

    attached = client.post(f"/api/reference-bridge/packages/{package['id']}/attach", json={})
    assert attached.status_code == 200, attached.text
    body = attached.json()
    assert body["package"]["status"] == "attached"
    assert body["input_attachment"]["model_context_granted"] is False
    assert "ATTACH_TEXT" in body["input_attachment"]["content_text"]
    assert body["input_attachment"]["checksum_sha256"] == package["txt_hash"]

    # Attached TXT is not automatically injected into the next model request.
    next_turn = client.post(
        "/api/core-ai/gpt/chat",
        json={"conversation_id": target["id"], "content": "NEXT_WITHOUT_EXPLICIT_PACKAGE"},
    )
    assert next_turn.status_code == 200, next_turn.text
    ctx = client.get(f"/api/context-build-records/{next_turn.json()['context_build_record_id']}").json()["context_build_record"]
    included = "\n".join(item["content_snapshot"] for item in ctx["items"] if item["included"])
    assert "ATTACH_TEXT" not in included


def test_memory_text_requires_active_local_explicit_bridgeable_flag(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    room = SpaceService(settings).create_space(
        parent_id="space-app-room-area",
        space_type="app_room",
        name="Bridge Memory Room",
    )
    service = ConversationService(settings)
    source = service.create_conversation(space_id=room["id"])
    target = service.create_conversation(space_id=room["id"])
    allowed = activate_memory(settings, space_id=room["id"], bridgeable=True)
    denied = activate_memory(settings, space_id=room["id"], bridgeable=False)
    session = create_session(client, source["id"], target["id"])["session"]

    selected = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={"selection_type": "memory_text", "source_id": allowed["id"]},
    )
    assert selected.status_code == 200, selected.text
    preview = client.get(f"/api/reference-bridge/sessions/{session['id']}/preview").json()
    assert preview["groups"]["memory_text"][0]["snapshot_text"] == "BRIDGEABLE_MEMORY_BODY"

    not_bridgeable = client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={"selection_type": "memory_text", "source_id": denied["id"]},
    )
    assert not_bridgeable.status_code == 403



def test_legacy_reference_bridge_http_routes_are_fail_closed(tmp_path: Path) -> None:
    _, client = upgrade(tmp_path)
    create = client.post(
        "/api/reference-bridges",
        json={
            "source_type": "conversation",
            "source_id": "legacy-source",
            "target_type": "conversation",
            "target_id": "legacy-target",
            "granularity": "document_excerpt",
        },
    )
    assert create.status_code == 410
    assert create.json()["error"]["code"] == "PTA-BRIDGE_V42_LEGACY-0410"
    listed = client.get("/api/reference-bridges")
    assert listed.status_code == 410


def test_direct_message_create_is_blocked_while_selecting(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area")
    target = service.create_conversation(space_id="space-app-room-area")
    session = create_session(client, source["id"], target["id"])["session"]
    blocked = client.post(
        f"/api/conversations/{target['id']}/messages",
        json={"role": "user", "content": "DIRECT_BYPASS"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "PTA-BRIDGE_V42_SEND-4091"
    client.post(f"/api/reference-bridge/sessions/{session['id']}/cancel", json={})
    allowed = client.post(
        f"/api/conversations/{target['id']}/messages",
        json={"role": "user", "content": "AFTER_CANCEL"},
    )
    assert allowed.status_code == 200

def test_bridge_logs_never_store_selected_text(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area")
    target = service.create_conversation(space_id="space-app-room-area")
    turn = make_turn(client, source["id"], "LOG_SENTINEL_MUST_NOT_APPEAR")
    session = create_session(client, source["id"], target["id"])["session"]
    client.post(
        f"/api/reference-bridge/sessions/{session['id']}/select",
        json={"selection_type": "message_body", "source_id": turn["user_message_id"]},
    )
    client.post(
        f"/api/reference-bridge/sessions/{session['id']}/confirm",
        headers={"X-Idempotency-Key": "bridge-confirm-log"},
        json={},
    )
    connection = connect_sqlite(settings.database_path)
    try:
        raw = "\n".join(
            str(value)
            for row in connection.execute(
                "SELECT before_json, after_json, input_json, output_json, metadata_json FROM logs WHERE action_type LIKE 'reference_bridge.%'"
            ).fetchall()
            for value in row
        )
    finally:
        close_quietly(connection)
    assert "LOG_SENTINEL_MUST_NOT_APPEAR" not in raw
