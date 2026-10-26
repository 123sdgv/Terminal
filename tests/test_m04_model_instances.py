from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


LATEST_M04 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_claude_core(service: ModelInstanceService, upstream: str, display: str, *, make_default: bool) -> dict:
    return service.create_model_instance(
        provider_name="openrouter",
        api_base_url="https://openrouter.example/v1",
        api_key_ref="secret-ref-openrouter",
        upstream_model_id=upstream,
        user_display_name=display,
        system_identity_type="core_ai",
        core_ai_binding="claude",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=make_default,
    )


def test_m04_migration_seeds_core_ai_identities_and_updates_latest_schema(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    status = DatabaseService(settings).status()
    assert status["current_version"] == LATEST_M04
    assert status["is_latest"] is True

    connection = connect_sqlite(settings.database_path)
    try:
        identities = connection.execute(
            "SELECT core_ai_type, mainline_identity_key, current_model_instance_id FROM core_ai_identities ORDER BY core_ai_type"
        ).fetchall()
    finally:
        close_quietly(connection)

    assert [row["core_ai_type"] for row in identities] == ["claude", "gemini", "gpt", "grok"]
    assert [row["mainline_identity_key"] for row in identities] == [
        "core_ai:claude",
        "core_ai:gemini",
        "core_ai:gpt",
        "core_ai:grok",
    ]
    assert [row["current_model_instance_id"] for row in identities] == [None, None, None, None]


def test_non_core_core_ai_binding_is_rejected_by_service_and_database(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ModelInstanceService(settings)

    with pytest.raises(AppError) as service_error:
        service.create_model_instance(
            provider_name="openrouter",
            upstream_model_id="claude-4.5-haiku",
            user_display_name="Claude named room helper",
            system_identity_type="room_external_model",
            core_ai_binding="claude",
            runtime_role="creative_assistant",
            owner_scope_type="app_room_scoped",
            owner_space_id="space-app-room-area",
        )
    assert service_error.value.code == "PTA-MODEL-1002"

    connection = connect_sqlite(settings.database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO model_instances(
                    id, provider_name, upstream_model_id, user_display_name, system_identity_type,
                    core_ai_binding, runtime_role, owner_scope_type, owner_space_id, enabled,
                    is_default_for_binding, created_at, updated_at
                )
                VALUES (
                    'bad-non-core-binding', 'openrouter', 'claude-4.5-haiku', 'Claude helper',
                    'room_external_model', 'claude', 'creative_assistant', 'app_room_scoped',
                    'space-app-room-area', 1, 0,
                    '2026-06-25T00:00:00.000000Z', '2026-06-25T00:00:00.000000Z'
                )
                """
            )
    finally:
        close_quietly(connection)


def test_name_spoofing_does_not_grant_core_permissions(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ModelInstanceService(settings)
    spoofed = service.create_model_instance(
        provider_name="openrouter",
        upstream_model_id="gpt-claude-gemini-grok-spoof",
        user_display_name="GPT Claude Gemini Grok 全部写在名字里",
        system_identity_type="room_external_model",
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
        allowed_memory_layers=["public_core_long_term_memory", "core_ai_private_notebook"],
    )

    capability_result = service.calculate_capabilities(str(spoofed["id"]))
    capabilities = capability_result["capabilities"]
    assert capabilities["can_enter_core_mainline"] is False
    assert capabilities["can_read_public_core_long_term_memory"] is False
    assert capabilities["can_read_own_core_private_notebook"] is False
    assert capabilities["can_inherit_core_ai_mainline"] is False
    assert capabilities["can_act_as_room_external_model"] is True
    assert capability_result["resource_reads_performed"] == []


def test_claude_default_switch_preserves_core_identity_mainline(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ModelInstanceService(settings)

    first = create_claude_core(service, "claude-4.5-sonnet", "Claude old", make_default=True)
    identity_after_first = service.get_core_ai_identity("claude")
    second = create_claude_core(service, "claude-4.6-sonnet", "Claude new", make_default=False)

    service.make_default_for_binding(model_instance_id=str(second["id"]))
    identity_after_second = service.get_core_ai_identity("claude")

    assert identity_after_second["id"] == identity_after_first["id"] == "core-ai-claude"
    assert identity_after_second["mainline_identity_key"] == identity_after_first["mainline_identity_key"]
    assert identity_after_second["mainline_space_id"] == identity_after_first["mainline_space_id"]
    assert identity_after_second["private_notebook_space_id"] == identity_after_first["private_notebook_space_id"]
    assert identity_after_first["current_model_instance_id"] == first["id"]
    assert identity_after_second["current_model_instance_id"] == second["id"]

    rows = service.list_model_instances(include_disabled=True, system_identity_type="core_ai", core_ai_binding="claude")
    default_ids = [row["id"] for row in rows if row["enabled"] and row["is_default_for_binding"]]
    assert default_ids == [second["id"]]

    connection = connect_sqlite(settings.database_path)
    try:
        log_count = connection.execute(
            "SELECT COUNT(*) AS count FROM logs WHERE action_type = 'model_instance.default_switch'"
        ).fetchone()["count"]
    finally:
        close_quietly(connection)
    assert log_count == 2


def test_room_haiku_instance_cannot_get_claude_core_capabilities_and_logs_mutations(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    proposed = client.post(
        "/api/model-instances",
        json={
            "provider_name": "openrouter",
            "upstream_model_id": "claude-4.5-haiku",
            "user_display_name": "Claude Haiku room helper",
            "system_identity_type": "room_external_model",
            "runtime_role": "creative_assistant",
            "owner_scope_type": "app_room_scoped",
            "owner_space_id": "space-app-room-area",
            "api_key_ref": "opaque-openrouter-ref",
        },
        headers={"X-Idempotency-Key": "m04-room-haiku-create-v1"},
    )
    assert proposed.status_code == 200
    pending_id = proposed.json()["pending_change"]["id"]
    assert client.get("/api/model-instances", params={"include_disabled": True}).json()["model_instances"] == []
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200
    model_instance = applied.json()["pending_change"]["apply_result"]["model_instance"]
    model_instance_id = model_instance["id"]
    assert model_instance["api_key_ref"] == "opaque-openrouter-ref"

    capabilities = client.get(f"/api/model-instances/{model_instance_id}/capabilities")
    assert capabilities.status_code == 200
    capability_map = capabilities.json()["capability_result"]["capabilities"]
    assert capability_map["can_read_public_core_long_term_memory"] is False
    assert capability_map["can_read_own_core_private_notebook"] is False
    assert capability_map["can_inherit_core_ai_mainline"] is False
    assert capability_map["can_act_as_room_external_model"] is True

    proposed_disable = client.patch(
        f"/api/model-instances/{model_instance_id}/disable",
        headers={"X-Idempotency-Key": "m04-room-haiku-disable-v1"},
    )
    assert proposed_disable.status_code == 200
    assert client.get(f"/api/model-instances/{model_instance_id}").json()["model_instance"]["enabled"] is True
    disable_pending_id = proposed_disable.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{disable_pending_id}/confirm", json={}).status_code == 200
    disabled = client.post(f"/api/pending-changes/{disable_pending_id}/apply", json={})
    assert disabled.status_code == 200
    assert disabled.json()["pending_change"]["apply_result"]["model_instance"]["enabled"] is False

    connection = connect_sqlite(settings.database_path)
    try:
        actions = [
            row["action_type"]
            for row in connection.execute(
                "SELECT action_type FROM logs WHERE target_id = ? ORDER BY created_at",
                (model_instance_id,),
            ).fetchall()
        ]
    finally:
        close_quietly(connection)
    assert actions[0] == "model_instance.create"
    assert "policy.decide" in actions
    assert actions[-1] == "model_instance.disable"


def test_core_ai_default_uniqueness_is_enforced_by_database(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ModelInstanceService(settings)
    first = create_claude_core(service, "claude-4.5-sonnet", "Claude one", make_default=True)
    second = create_claude_core(service, "claude-4.6-sonnet", "Claude two", make_default=False)

    connection = connect_sqlite(settings.database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE model_instances SET is_default_for_binding = 1 WHERE id = ?",
                (second["id"],),
            )
    finally:
        close_quietly(connection)

    still_default = service.get_model_instance(str(first["id"]))
    assert still_default["is_default_for_binding"] is True
