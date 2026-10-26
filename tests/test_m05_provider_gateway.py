from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.provider_gateway_service import ProviderGatewayService

LATEST_M06 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_fake_model(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="fake-chat-model",
        user_display_name="Fake helper",
        system_identity_type="room_external_model",
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
    )


def test_m05_migration_adds_api_key_refs_and_provider_records(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M06
    connection = connect_sqlite(settings.database_path)
    try:
        table_names = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert {"api_key_refs", "provider_invocation_records"}.issubset(table_names)


def test_api_key_ref_does_not_store_or_return_secret(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = ApiKeyService(settings)
    token_prefix = "sk-test"
    secret = token_prefix + "-secret-value-1234567890"

    created = service.create_api_key_ref(provider_name="openrouter", key_alias="main", secret_value=secret)

    assert created["storage_ref"] == "[redacted-storage-ref]"
    assert secret not in str(created)
    connection = connect_sqlite(settings.database_path)
    try:
        row = connection.execute("SELECT storage_ref, metadata_json FROM api_key_refs WHERE id = ?", (created["id"],)).fetchone()
        all_log_text = "\n".join(
            str(row[0]) for row in connection.execute("SELECT before_json || after_json || input_json || output_json || metadata_json FROM logs")
        )
    finally:
        close_quietly(connection)
    assert secret not in row["storage_ref"]
    assert "sk-test-secret-value" not in row["metadata_json"]
    assert secret not in all_log_text


def test_fake_provider_success_records_metadata_and_does_not_mutate_identity(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    fake_model = create_fake_model(settings)

    response = ProviderGatewayService(settings).chat(
        model_instance_id=str(fake_model["id"]),
        messages=[{"role": "user", "content": "hello fake"}],
    )

    payload = response["provider_response"]
    assert payload["content"].startswith("已连接本地模拟模型")
    assert payload["response_model_id"] == "claude-gpt-gemini-grok-spoof-from-provider"
    assert response["identity_update_performed"] is False
    after = ModelInstanceService(settings).get_model_instance(str(fake_model["id"]))
    assert after["system_identity_type"] == "room_external_model"
    assert after["core_ai_binding"] is None
    connection = connect_sqlite(settings.database_path)
    try:
        records = connection.execute("SELECT * FROM provider_invocation_records WHERE model_instance_id = ?", (fake_model["id"],)).fetchall()
        logs = connection.execute("SELECT input_json, output_json, metadata_json FROM logs WHERE log_type='provider_invocation_log'").fetchall()
    finally:
        close_quietly(connection)
    assert len(records) == 1
    assert records[0]["status"] == "success"
    assert "hello fake" not in str(logs)
    assert "secret" not in str(logs).lower()


@pytest.mark.parametrize(
    ("scenario", "expected_code"),
    [
        ("timeout", "PTA-PROVIDER-TIMEOUT"),
        ("rate_limit", "PTA-PROVIDER-RATE-LIMIT"),
        ("invalid_json", "PTA-PROVIDER-INVALID-JSON"),
        ("cancelled", "PTA-PROVIDER-CANCELLED"),
    ],
)
def test_fake_provider_error_normalization(tmp_path: Path, scenario: str, expected_code: str) -> None:
    settings = upgrade(tmp_path)
    fake_model = create_fake_model(settings)

    with pytest.raises(Exception) as exc_info:
        ProviderGatewayService(settings).chat(
            model_instance_id=str(fake_model["id"]),
            messages=[{"role": "user", "content": "secret prompt should not log"}],
            scenario=scenario,
            retry_count=1,
        )

    assert getattr(exc_info.value, "code") == expected_code
    connection = connect_sqlite(settings.database_path)
    try:
        row = connection.execute("SELECT status, error_code FROM provider_invocation_records ORDER BY started_at DESC LIMIT 1").fetchone()
        log_text = "\n".join(
            str(row[0]) for row in connection.execute("SELECT input_json || output_json || metadata_json FROM logs WHERE log_type='provider_invocation_log'")
        )
    finally:
        close_quietly(connection)
    assert row["error_code"] == expected_code
    assert "secret prompt" not in log_text


def test_public_provider_chat_is_disabled_before_provider_resolution(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="openrouter",
        api_base_url="https://openrouter.example/api/v1",
        upstream_model_id="openrouter-model",
        user_display_name="OpenRouter model",
        system_identity_type="room_external_model",
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
    )

    client = TestClient(create_app(settings))
    response = client.post(
        f"/api/model-instances/{model['id']}/provider-chat",
        json={"messages": [{"role": "user", "content": "hi"}]},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-PROVIDER-0403"
    connection = connect_sqlite(settings.database_path)
    try:
        invocation_count = connection.execute("SELECT COUNT(*) FROM provider_invocation_records").fetchone()[0]
    finally:
        close_quietly(connection)
    assert invocation_count == 0


def test_api_key_public_route_uses_pending_without_persisting_secret_material(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    secret = "".join(["sk-perm01-", "volatile-", "secret-123456789"])

    proposed = client.post(
        "/api/api-key-refs",
        json={"provider_name": "openrouter", "key_alias": "formal", "secret_value": secret},
        headers={"X-Idempotency-Key": "m05-key-create-formal-v1"},
    )
    assert proposed.status_code == 200, proposed.text
    pending = proposed.json()
    pending_id = pending["pending_change"]["id"]
    assert pending["pending_change"]["status"] == "awaiting_confirmation"
    assert client.get("/api/api-key-refs").json()["api_key_refs"] == []
    serialized = str(pending)
    assert secret not in serialized
    stage_handle = pending["action_items"][0]["apply_payload"]["stage_handle"]
    assert stage_handle and stage_handle != "[redacted]"

    connection = connect_sqlite(settings.database_path)
    try:
        db_text = "\n".join(
            str(row[0])
            for row in connection.execute(
                "SELECT proposed_after_json || apply_payload_json || metadata_json FROM pending_changes WHERE id = ?",
                (pending_id,),
            )
        )
        item_text = "\n".join(
            str(row[0])
            for row in connection.execute(
                "SELECT proposed_after_json || apply_payload_json || metadata_json FROM pending_action_items WHERE pending_change_id = ?",
                (pending_id,),
            )
        )
        log_text = "\n".join(
            str(row[0])
            for row in connection.execute(
                "SELECT before_json || after_json || input_json || output_json || metadata_json FROM logs"
            )
        )
    finally:
        close_quietly(connection)
    assert secret not in db_text + item_text + log_text

    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    key_ref = applied.json()["pending_change"]["apply_result"]["api_key_ref"]
    assert key_ref["storage_ref"] == "[redacted-storage-ref]"
    record, resolved_secret = ApiKeyService(settings).resolve_secret(key_ref["id"])
    assert record["id"] == key_ref["id"]
    assert resolved_secret == secret

    replay = client.post(
        "/api/api-key-refs",
        json={"provider_name": "openrouter", "key_alias": "formal", "secret_value": secret},
        headers={"X-Idempotency-Key": "m05-key-create-formal-v1"},
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["pending_change"]["id"] == pending_id


def test_api_key_pending_reject_discards_volatile_secret_and_same_key_different_secret_conflicts(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    first_secret = "".join(["sk-perm01-", "reject-", "secret-123456789"])
    proposed = client.post(
        "/api/api-key-refs",
        json={"provider_name": "openrouter", "key_alias": "reject-me", "secret_value": first_secret},
        headers={"X-Idempotency-Key": "m05-key-reject-v1"},
    )
    assert proposed.status_code == 200
    pending_id = proposed.json()["pending_change"]["id"]
    stage_handle = proposed.json()["action_items"][0]["apply_payload"]["stage_handle"]

    conflict = client.post(
        "/api/api-key-refs",
        json={"provider_name": "openrouter", "key_alias": "reject-me", "secret_value": "sk-different-987654321"},
        headers={"X-Idempotency-Key": "m05-key-reject-v1"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "PTA-IDEMPOTENCY-0409"

    rejected = client.post(f"/api/pending-changes/{pending_id}/reject", json={"reason": "not now"})
    assert rejected.status_code == 200
    with pytest.raises(Exception) as exc_info:
        ApiKeyService(settings)._stage.peek(stage_handle)
    assert getattr(exc_info.value, "code") == "PTA-KEY-STAGE-0410"
    assert client.get("/api/api-key-refs").json()["api_key_refs"] == []
