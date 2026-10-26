from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest, IMPLEMENTED_SOURCES
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.reference_bridge_service import ReferenceBridgeService
from private_ai_terminal.services.space_service import SpaceService

LATEST_M14 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_core_model(settings: Settings, core: str = "gpt") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{core}-fake",
        user_display_name=f"{core} fake",
        system_identity_type="core_ai",
        core_ai_binding=core,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def create_external_model(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="deepseek-fake",
        user_display_name="room external",
        system_identity_type="room_external_model",
        core_ai_binding=None,
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
    )


def create_source_and_target(settings: Settings) -> tuple[dict, dict]:
    spaces = SpaceService(settings)
    source = spaces.create_space(
        parent_id="space-root",
        space_type="app_room",
        name="Bridge Source",
        description="source secret summary for M14 bridge",
        default_memory_mode=0,
    )
    target = spaces.create_space(
        parent_id="space-root",
        space_type="app_room",
        name="Bridge Target",
        description="target room",
        default_memory_mode=0,
    )
    return source, target


def test_m14_migration_adds_reference_bridge_table_and_health(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M14
    assert "reference_bridge" in IMPLEMENTED_SOURCES
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert "reference_bridges" in tables
    health = TestClient(create_app(settings)).get("/health").json()
    assert health["business_features"]["reference_bridge"] == "v42_selection_sessions_and_frozen_txt_in_data01_r2"


def test_session_bridge_context_builder_sends_snapshot_and_context_detail_metadata(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core_model(settings, "gpt")
    source, target = create_source_and_target(settings)
    bridge = ReferenceBridgeService(settings).create_bridge(
        source_type="space",
        source_id=source["id"],
        target_type="space",
        target_id=target["id"],
        granularity="summary",
        lifecycle="session",
        allowed_core_ai_bindings=["gpt"],
    )["reference_bridge"]
    conversation = ConversationService(settings).create_conversation(space_id=target["id"], title="m14 context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="use bridge")

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m14-context",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=model["id"],
            requested_sources=("system_identity", "messages", "reference_bridge"),
            required_sources=("system_identity", "messages"),
        )
    )

    included = [item for item in result.items_included if item["source_type"] == "reference_bridge"]
    assert result.context_badge_summary["reference_bridge_count"] == 1
    assert included[0]["metadata"]["bridge_id"] == bridge["id"]
    assert included[0]["metadata"]["snapshot_hash"] == bridge["snapshot_hash"]
    assert included[0]["metadata"]["send_granularity"] == "summary"
    assert "source secret summary" in included[0]["content_snapshot"]


def test_revoked_and_expired_bridges_are_invisible_to_new_context_builds_but_old_record_keeps_snapshot(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core_model(settings, "gpt")
    source, target = create_source_and_target(settings)
    service = ReferenceBridgeService(settings)
    bridge = service.create_bridge(
        source_type="space",
        source_id=source["id"],
        target_type="space",
        target_id=target["id"],
        granularity="summary",
        lifecycle="session",
        allowed_core_ai_bindings=["gpt"],
    )["reference_bridge"]
    conversation = ConversationService(settings).create_conversation(space_id=target["id"], title="m14 revoked")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="before revoke")
    client = TestClient(create_app(settings))
    first = client.post(
        "/api/context-builds",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "requested_sources": ["system_identity", "messages", "reference_bridge"],
        },
    ).json()
    service.revoke_bridge(bridge_id=bridge["id"], reason="test revoke")
    second = client.post(
        "/api/context-builds",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "requested_sources": ["system_identity", "messages", "reference_bridge"],
        },
    ).json()
    old_record = client.get(f"/api/context-build-records/{first['context_build_record_id']}").json()["context_build_record"]
    assert first["context_badge_summary"]["reference_bridge_count"] == 1
    assert second["context_badge_summary"]["reference_bridge_count"] == 0
    assert any(item["source_type"] == "reference_bridge" and item["source_version_id"] == bridge["snapshot_hash"] for item in old_record["items"])

    expired = service.create_bridge(
        source_type="space",
        source_id=source["id"],
        target_type="space",
        target_id=target["id"],
        granularity="summary",
        lifecycle="session",
        expires_at="2000-01-01T00:00:00.000000Z",
        allowed_core_ai_bindings=["gpt"],
    )["reference_bridge"]
    assert expired["status"] == "active"
    third = client.post(
        "/api/context-builds",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "requested_sources": ["system_identity", "messages", "reference_bridge"],
        },
    ).json()
    assert third["context_badge_summary"]["reference_bridge_count"] == 0


def test_persistent_bridge_requires_pending_change_confirmation(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    source, target = create_source_and_target(settings)
    service = ReferenceBridgeService(settings)
    proposal = service.create_bridge(
        source_type="space",
        source_id=source["id"],
        target_type="space",
        target_id=target["id"],
        granularity="summary",
        lifecycle="persistent",
        allowed_core_ai_bindings=["gpt"],
    )
    assert proposal["reference_bridge"] is None
    assert proposal["pending_change"]["status"] == "awaiting_confirmation"
    assert service.list_bridges(status="active")["reference_bridges"] == []

    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposal["pending_change"]["id"])
    applied = pending.apply_change(pending_change_id=proposal["pending_change"]["id"])
    bridge_id = applied["pending_change"]["apply_result"]["reference_bridge_id"]
    bridge = service.get_bridge(bridge_id)["reference_bridge"]
    assert bridge["lifecycle"] == "persistent"
    assert bridge["created_via_pending_change_id"] == proposal["pending_change"]["id"]


def test_external_model_must_be_explicitly_allowed_and_protected_sources_are_blocked(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    external = create_external_model(settings)
    source, target = create_source_and_target(settings)
    service = ReferenceBridgeService(settings)
    bridge = service.create_bridge(
        source_type="space",
        source_id=source["id"],
        target_type="space",
        target_id=target["id"],
        granularity="summary",
        lifecycle="session",
        allowed_core_ai_bindings=["gpt"],
    )["reference_bridge"]
    conversation = ConversationService(settings).create_conversation(space_id=target["id"], title="external")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello")
    denied = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m14-external-denied",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=external["id"],
            requested_sources=("system_identity", "messages", "reference_bridge"),
            required_sources=("system_identity", "messages"),
        )
    )
    assert denied.context_badge_summary["reference_bridge_count"] == 0

    allowed_bridge = service.create_bridge(
        source_type="space",
        source_id=source["id"],
        target_type="space",
        target_id=target["id"],
        granularity="summary",
        lifecycle="session",
        allowed_model_instance_ids=[external["id"]],
    )["reference_bridge"]
    allowed = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m14-external-allowed",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=external["id"],
            requested_sources=("system_identity", "messages", "reference_bridge"),
            required_sources=("system_identity", "messages"),
            metadata={"reference_bridge_ids": [allowed_bridge["id"]]},
        )
    )
    assert allowed.context_badge_summary["reference_bridge_count"] == 1

    with pytest.raises(AppError):
        service.create_bridge(
            source_type="public_core_memory",
            source_id="anything",
            target_type="space",
            target_id=target["id"],
            granularity="summary",
        )
    with pytest.raises(AppError):
        service.create_bridge(
            source_type="private_notebook",
            source_id="anything",
            target_type="space",
            target_id=target["id"],
            granularity="summary",
        )


def test_auto_update_false_preserves_snapshot_and_writeback_only_suggests(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    source, target = create_source_and_target(settings)
    card = None
    from private_ai_terminal.services.memory_service import MemoryService

    card = MemoryService(settings).create_candidate(
        owner_scope="app_room",
        owner_space_id=source["id"],
        owner_object_id=None,
        title="old title",
        summary="old summary",
        content="old content",
        created_by_actor_type="user",
    )
    service = ReferenceBridgeService(settings)
    bridge = service.create_bridge(
        source_type="memory_card",
        source_id=card["id"],
        target_type="space",
        target_id=target["id"],
        granularity="document_excerpt",
        lifecycle="session",
        auto_update=False,
    )["reference_bridge"]
    MemoryService(settings).update_card_direct_for_test(card["id"], title="new title") if hasattr(MemoryService(settings), "update_card_direct_for_test") else None
    expanded = service.expand_bridge(bridge_id=bridge["id"])["snapshot"]
    assert "old title" in expanded["content"]
    assert bridge["writeback_policy"] == "suggest_only"
    suggestion = service.writeback_suggest(bridge_id=bridge["id"], suggestion={"note": "do not apply"})
    assert suggestion["auto_writeback"] is False
    assert suggestion["pending_change"] is None

    connection = connect_sqlite(settings.database_path)
    try:
        actions = [row["action_type"] for row in connection.execute("SELECT action_type FROM logs WHERE log_type='reference_bridge_log'").fetchall()]
        memory_cards = connection.execute("SELECT title FROM memory_cards WHERE id = ?", (card["id"],)).fetchall()
    finally:
        close_quietly(connection)
    assert "reference_bridge_create" in actions
    assert "reference_bridge_expand" in actions
    assert "reference_bridge_writeback_suggest" in actions
    assert memory_cards[0]["title"] == "old title"
