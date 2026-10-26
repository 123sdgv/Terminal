from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.external_api_config_service import ExternalApiConfigService
from private_ai_terminal.services.external_output_service import ExternalOutputService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.space_service import SpaceService

LATEST_M15 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_room(settings: Settings, name: str = "M15 Room") -> dict:
    return SpaceService(settings).create_space(
        parent_id="space-app-room-area",
        space_type="app_room",
        name=name,
        description="room for m15 scoped external model",
        default_memory_mode=2,
    )


def create_external_model(settings: Settings, room_id: str, **overrides) -> dict:
    payload = {
        "provider_name": "fake",
        "api_base_url": "http://fake.local",
        "upstream_model_id": "claude-haiku-name-does-not-grant-core",
        "user_display_name": "haiku room helper",
        "system_identity_type": "room_external_model",
        "core_ai_binding": None,
        "runtime_role": "creative_assistant",
        "owner_scope_type": "app_room_scoped",
        "owner_space_id": room_id,
        "allowed_memory_layers": ["space_memory"],
        "allowed_object_ids": [],
    }
    payload.update(overrides)
    return ModelInstanceService(settings).create_model_instance(**payload)


def test_m15_migration_adds_external_api_tables_and_health(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M15
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        model_cols = {row["name"] for row in connection.execute("PRAGMA table_info(model_instances)")}
    finally:
        close_quietly(connection)
    assert {"external_api_configs", "external_model_outputs"}.issubset(tables)
    assert "allowed_object_ids" in model_cols
    health = TestClient(create_app(settings)).get("/health").json()
    assert health["business_features"]["external_api_configs"] == "implemented_in_m15"


def test_external_api_config_create_is_yellow_pending_and_applies_to_room_model(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room = create_room(settings)
    proposal = ExternalApiConfigService(settings).propose_create_config(
        payload={
            "space_id": room["id"],
            "provider_name": "fake",
            "api_base_url": "http://fake.local",
            "upstream_model_id": "deepseek-chat",
            "user_display_name": "DeepSeek Creative Desk",
            "system_identity_type": "room_external_model",
            "runtime_role": "creative_assistant",
            "scope_type": "app_room_scoped",
            "scope_space_id": room["id"],
            "allowed_memory_layers": ["space_memory"],
        }
    )
    pending = proposal["pending_change"]
    assert pending["risk_level"] == "yellow"
    assert pending["status"] == "awaiting_confirmation"
    assert ExternalApiConfigService(settings).list_configs(include_disabled=True)["external_api_configs"] == []

    pending_service = PendingChangeService(settings)
    pending_service.confirm_change(pending_change_id=pending["id"])
    applied = pending_service.apply_change(pending_change_id=pending["id"])
    config_id = applied["pending_change"]["apply_result"]["external_api_config_id"]
    model_id = applied["pending_change"]["apply_result"]["model_instance_id"]
    config = ExternalApiConfigService(settings).get_config(config_id)["external_api_config"]
    model = ModelInstanceService(settings).get_model_instance(model_id)
    assert config["system_identity_type"] == "room_external_model"
    assert config["core_ai_binding"] is None
    assert model["system_identity_type"] == "room_external_model"
    assert model["core_ai_binding"] is None
    assert model["owner_scope_type"] == "app_room_scoped"
    assert model["allowed_memory_layers"] == ["space_memory"]


def test_external_model_badge_denies_public_core_and_private_notebook(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room = create_room(settings)
    model = create_external_model(settings, room["id"])
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="m15 badge")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="hello external")

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m15-external-badge",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=model["id"],
            requested_sources=("system_identity", "messages"),
            required_sources=("system_identity", "messages"),
        )
    )
    badge = result.context_badge_summary
    assert badge["system_identity_type"] == "room_external_model"
    assert badge["core_ai_binding"] is None
    assert badge["public_memory_count"] == 0
    assert badge["private_notebook_count"] == 0
    assert badge["public_core_memory_available"] is False
    assert badge["private_notebook_available"] is False

    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m15-public-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=model["id"],
                requested_sources=("system_identity", "messages", "public_core_memory"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 3},
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"

    with pytest.raises(AppError) as notebook_exc:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m15-notebook-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=model["id"],
                requested_sources=("system_identity", "messages", "private_notebook"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 3},
            )
        )
    assert notebook_exc.value.code == "PTA-CONTEXT-0403"


def test_object_scoped_external_model_cannot_read_other_object_memory(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room = create_room(settings)
    object_a = SpaceService(settings).create_space(parent_id=room["id"], space_type="object", name="Object A", default_memory_mode=2)
    object_b = SpaceService(settings).create_space(parent_id=room["id"], space_type="object", name="Object B", default_memory_mode=2)
    model = create_external_model(
        settings,
        room["id"],
        owner_scope_type="object_scoped",
        owner_object_id=object_a["id"],
        allowed_memory_layers=["object_memory"],
        allowed_object_ids=[object_a["id"]],
    )
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="m15 object scope")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="read object")

    ok = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m15-object-ok",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=model["id"],
            space_id=room["id"],
            object_id=object_a["id"],
            requested_sources=("system_identity", "messages", "object_memory"),
            required_sources=("system_identity", "messages"),
            metadata={"memory_mode": 2},
        )
    )
    assert ok.context_badge_summary["denied_source_count"] == 0

    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m15-object-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=model["id"],
                space_id=room["id"],
                object_id=object_b["id"],
                requested_sources=("system_identity", "messages", "object_memory"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 2},
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"


def test_external_output_is_quarantined_and_only_third_person_summary_is_suggested(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room = create_room(settings)
    model = create_external_model(settings, room["id"])
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="m15 output")
    output = ExternalOutputService(settings).record_output(
        model_instance_id=model["id"],
        conversation_id=conversation["id"],
        raw_output_snapshot={"content": "raw external model answer that must not enter core context"},
    )
    assert output["must_not_export_raw"] is True
    assert output["export_status"] == "none"

    suggested = ExternalOutputService(settings).suggest_export_to_core(
        external_model_output_id=output["id"],
        target_core_ai_type="gpt",
        summary_text="用户曾让一个房间级外接模型讨论该问题，外接模型给出了一个需要复核的普通建议。",
    )
    assert suggested["raw_exported"] is False
    slot = suggested["third_person_summary_slot"]
    assert slot["status"] == "candidate"
    assert slot["confirmed_by_user"] is False
    assert slot["metadata"]["must_not_export_raw"] is True


def test_external_config_test_connection_writes_log_without_identity_mutation(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    room = create_room(settings)
    proposal = ExternalApiConfigService(settings).propose_create_config(
        payload={
            "space_id": room["id"],
            "provider_name": "fake",
            "api_base_url": "http://fake.local",
            "upstream_model_id": "fake-chat-model",
            "user_display_name": "Fake Room API",
            "system_identity_type": "room_external_model",
            "runtime_role": "creative_assistant",
            "scope_type": "app_room_scoped",
            "scope_space_id": room["id"],
        }
    )
    pending = PendingChangeService(settings)
    pending.confirm_change(pending_change_id=proposal["pending_change"]["id"])
    applied = pending.apply_change(pending_change_id=proposal["pending_change"]["id"])
    config_id = applied["pending_change"]["apply_result"]["external_api_config_id"]
    model_id = applied["pending_change"]["apply_result"]["model_instance_id"]
    result = ExternalApiConfigService(settings).test_connection(config_id=config_id)
    assert result["test_status"] == "success"
    assert ModelInstanceService(settings).get_model_instance(model_id)["core_ai_binding"] is None
    connection = connect_sqlite(settings.database_path)
    try:
        actions = [row["action_type"] for row in connection.execute("SELECT action_type FROM logs WHERE log_type='external_api_config_log'")]
    finally:
        close_quietly(connection)
    assert "external_api_test_connection" in actions
