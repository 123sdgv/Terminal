from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.space_service import SpaceService

LATEST_M11 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_model(settings: Settings, *, identity_type: str = "core_ai") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-memory-fake" if identity_type == "core_ai" else "external-memory-fake",
        user_display_name="memory model",
        system_identity_type=identity_type,
        core_ai_binding="gpt" if identity_type == "core_ai" else None,
        runtime_role="main_chat" if identity_type == "core_ai" else "creative_assistant",
        owner_scope_type="global" if identity_type == "core_ai" else "app_room_scoped",
        owner_space_id=None if identity_type == "core_ai" else "space-app-room-area",
        is_default_for_binding=identity_type == "core_ai",
    )


def create_scope(settings: Settings, *, memory_mode: int = 2) -> dict[str, str]:
    spaces = SpaceService(settings)
    app_room = spaces.create_space(
        parent_id="space-app-room-area",
        space_type="app_room",
        name="M11 Test Room",
        default_memory_mode=memory_mode,
    )
    cabinet = spaces.create_space(parent_id=app_room["id"], space_type="cabinet", name="OC Cabinet", default_memory_mode=memory_mode)
    obj1 = spaces.create_space(parent_id=cabinet["id"], space_type="object", name="Object One", default_memory_mode=memory_mode)
    obj2 = spaces.create_space(parent_id=cabinet["id"], space_type="object", name="Object Two", default_memory_mode=memory_mode)
    return {"app_room": app_room["id"], "cabinet": cabinet["id"], "object_one": obj1["id"], "object_two": obj2["id"]}


def create_active_memory(
    settings: Settings,
    *,
    owner_scope: str,
    owner_space_id: str | None = None,
    owner_object_id: str | None = None,
    title: str = "Active memory",
    summary: str = "Active summary",
    content: str = "Active full content",
) -> dict:
    memory = MemoryService(settings)
    candidate = memory.create_candidate(
        owner_scope=owner_scope,
        owner_space_id=owner_space_id,
        owner_object_id=owner_object_id,
        title=title,
        summary=summary,
        content=content,
        created_by_actor_type="core_ai",
    )
    proposed = memory.propose_activate(card_id=candidate["id"])
    pending_id = proposed["pending_change"]["id"]
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=pending_id)
    pending.apply_change(pending_change_id=pending_id)
    return memory.get_card(candidate["id"])


def build_context(settings: Settings, *, conversation_id: str, model_id: str, memory_mode: int | None = None, full_ids: list[str] | None = None) -> dict:
    metadata = {}
    if memory_mode is not None:
        metadata["memory_mode"] = memory_mode
    if full_ids:
        metadata["memory_full_card_ids"] = full_ids
    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m11-context",
            conversation_id=conversation_id,
            branch_id=None,
            model_instance_id=model_id,
            requested_sources=("system_identity", "messages", "space_memory", "object_memory"),
            required_sources=("system_identity", "messages"),
            metadata=metadata,
        )
    )
    client = TestClient(create_app(settings))
    return client.get(f"/api/context-build-records/{result.record_id}").json()["context_build_record"]


def test_m11_migration_adds_memory_tables_and_latest_schema(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M11
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert {"memory_cards", "memory_links"}.issubset(tables)


def test_candidate_never_enters_context_until_pending_change_applied(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_scope(settings, memory_mode=1)
    model = create_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id=scope["object_one"], title="candidate isolation")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")
    candidate = MemoryService(settings).create_candidate(
        owner_scope="object",
        owner_object_id=scope["object_one"],
        title="Candidate only",
        summary="Candidate summary",
        content="Candidate full content must not appear",
        created_by_actor_type="core_ai",
    )

    record_before = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=1)
    assert all(item["source_id"] != candidate["id"] for item in record_before["items"])

    proposed = MemoryService(settings).propose_activate(card_id=candidate["id"])
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposed["pending_change"]["id"])
    pending.apply_change(pending_change_id=proposed["pending_change"]["id"])

    record_after = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=1)
    memory_items = [item for item in record_after["items"] if item["item_type"] == "memory_card" and item["included"]]
    assert [item["source_id"] for item in memory_items] == [candidate["id"]]
    assert memory_items[0]["metadata"]["delivery_mode"] == "summary_only"
    assert "Candidate full content must not appear" not in memory_items[0]["content_snapshot"]


def test_object_scope_isolated_between_sibling_objects(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_scope(settings, memory_mode=1)
    model = create_model(settings)
    create_active_memory(
        settings,
        owner_scope="object",
        owner_object_id=scope["object_one"],
        title="Object One Secret",
        summary="Only object one should see this",
    )
    create_active_memory(
        settings,
        owner_scope="object",
        owner_object_id=scope["object_two"],
        title="Object Two Memory",
        summary="Object two can see this",
    )
    conversation = ConversationService(settings).create_conversation(space_id=scope["object_two"], title="sibling isolation")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")

    record = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=1)
    included = "\n".join(item["content_snapshot"] for item in record["items"] if item["included"])
    assert "Object Two Memory" in included
    assert "Object One Secret" not in included


def test_memory_mode_two_reads_object_cabinet_and_app_room(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_scope(settings, memory_mode=2)
    model = create_model(settings)
    create_active_memory(settings, owner_scope="object", owner_object_id=scope["object_one"], title="Object Card")
    create_active_memory(settings, owner_scope="cabinet", owner_space_id=scope["cabinet"], title="Cabinet Card")
    create_active_memory(settings, owner_scope="app_room", owner_space_id=scope["app_room"], title="Room Card")
    conversation = ConversationService(settings).create_conversation(space_id=scope["object_one"], title="mode two")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")

    record = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=2)
    included = "\n".join(item["content_snapshot"] for item in record["items"] if item["included"])
    assert "Object Card" in included
    assert "Cabinet Card" in included
    assert "Room Card" in included


def test_context_record_distinguishes_summary_only_and_full_content(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_scope(settings, memory_mode=1)
    model = create_model(settings)
    card = create_active_memory(
        settings,
        owner_scope="object",
        owner_object_id=scope["object_one"],
        title="Expandable Card",
        summary="Short summary",
        content="Long protected full content",
    )
    conversation = ConversationService(settings).create_conversation(space_id=scope["object_one"], title="full expand")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")

    summary_record = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=1)
    summary_item = next(item for item in summary_record["items"] if item["item_type"] == "memory_card")
    assert summary_item["metadata"]["delivery_mode"] == "summary_only"
    assert summary_item["metadata"]["full_content_sent"] is False
    assert "Long protected full content" not in summary_item["content_snapshot"]

    full_record = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=1, full_ids=[card["id"]])
    full_item = next(item for item in full_record["items"] if item["item_type"] == "memory_card")
    assert full_item["metadata"]["delivery_mode"] == "full_content"
    assert full_item["metadata"]["full_content_sent"] is True
    assert "Long protected full content" in full_item["content_snapshot"]


def test_external_model_full_object_memory_requires_confirmation(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_scope(settings)
    card = create_active_memory(settings, owner_scope="object", owner_object_id=scope["object_one"])

    result = MemoryService(settings).get_full_content(
        card["id"],
        actor_type="room_external_model",
        system_identity_type="room_external_model",
        runtime_role="creative_assistant",
        request_id="m11-external-full",
    )

    assert result["requires_confirmation"] is True
    assert result["policy_decision"]["risk_level"] == "yellow"


def test_archive_keeps_context_history_and_logs(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_scope(settings, memory_mode=1)
    model = create_model(settings)
    card = create_active_memory(settings, owner_scope="object", owner_object_id=scope["object_one"], title="Archive Me")
    conversation = ConversationService(settings).create_conversation(space_id=scope["object_one"], title="archive")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")
    old_record = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=1)
    old_record_id = old_record["id"]

    proposed = MemoryService(settings).propose_archive(card_id=card["id"], reason="done")
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposed["pending_change"]["id"])
    pending.apply_change(pending_change_id=proposed["pending_change"]["id"])
    archived = MemoryService(settings).get_card(card["id"])
    assert archived["status"] == "archived"

    new_record = build_context(settings, conversation_id=conversation["id"], model_id=model["id"], memory_mode=1)
    assert all(item["source_id"] != card["id"] for item in new_record["items"] if item["included"])

    client = TestClient(create_app(settings))
    old_snapshot = client.get(f"/api/context-build-records/{old_record_id}").json()["context_build_record"]
    assert any(item["source_id"] == card["id"] for item in old_snapshot["items"])
    logs = client.get("/api/audit-logs", params={"target_id": card["id"], "log_type": "memory_archive_log"})
    assert logs.status_code == 200
    assert logs.json()["audit_logs"]


def test_memory_api_and_shell_health_flags(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    scope = create_scope(settings)
    client = TestClient(create_app(settings))
    created = client.post(
        "/api/memory/cards/candidates",
        json={
            "owner_scope": "object",
            "owner_object_id": scope["object_one"],
            "title": "API Candidate",
            "summary": "Created through API",
            "content": "Full API content",
            "status": "active",
        },
    )
    assert created.status_code == 200
    assert created.json()["memory_card"]["status"] == "candidate"

    listed = client.get("/api/memory/cards", params={"space_id": scope["object_one"], "status": "candidate"})
    assert listed.status_code == 200
    assert listed.json()["memory_cards"][0]["title"] == "API Candidate"
    health = client.get("/health").json()
    assert health["business_features"]["space_object_memory_cards"] == "implemented_in_m11"
    shell = client.get("/api/shell/bootstrap").json()
    assert shell["business_features"]["memory_panel_ui"] == "implemented_in_m12_minimal"
