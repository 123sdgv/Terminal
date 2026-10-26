from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.audit_log_service import AuditLogService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.policy_service import PolicyService

LATEST_M07 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def test_m07_migration_adds_policy_pending_and_audit_columns(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M07
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        log_columns = {row["name"] for row in connection.execute("PRAGMA table_info(logs)")}
    finally:
        close_quietly(connection)
    assert {"policy_decisions", "pending_changes", "permission_confirmations"}.issubset(tables)
    assert {"privacy_level", "decision", "event_name", "idempotency_key", "snapshot_hash"}.issubset(log_columns)


def test_audit_log_service_redacts_secrets_and_supports_request_query(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = AuditLogService(settings)
    request_id = "m07-redaction-test"

    event = service.record(
        log_type="mutation_log",
        action_type="secret.example",
        event_name="audit.secret.example.v1",
        risk_level="yellow",
        request_id=request_id,
        before={"api_key": "<REDACTED_API_KEY>"},
        after={"nested": {"storage_ref": "local_file:v1:abc.key"}},
        input_data={"authorization": "Bearer <REDACTED_TOKEN>"},
    )

    assert event["privacy_level"] == "redacted_snapshot"
    assert "sk-secret" not in str(event)
    assert "local_file:v1" not in str(event)
    assert event["before"]["api_key"] == "[redacted]"
    queried = service.list_events(request_id=request_id)
    assert [item["id"] for item in queried] == [event["id"]]


def test_policy_service_denies_red_zone_even_when_frontend_claims_safe(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)

    decision = PolicyService(settings).decide(
        resource_type="public_core_memory",
        operation="read",
        system_identity_type="room_external_model",
        runtime_role="creative_assistant",
        metadata={"frontend_claimed_risk": "green"},
    )

    assert decision["risk_level"] == "red"
    assert decision["decision"] == "deny"
    assert decision["requires_confirmation"] is False


@pytest.mark.parametrize(
    ("operation", "expected_decision", "expected_risk"),
    [
        ("conversation.create", "allow", "green"),
        ("prompt.update", "confirm", "yellow"),
        ("apply_change", "deny", "red"),
    ],
)
def test_policy_service_green_yellow_red_rules(tmp_path: Path, operation: str, expected_decision: str, expected_risk: str) -> None:
    settings = upgrade(tmp_path)
    identity_type = "compression_worker" if operation == "apply_change" else "core_ai"
    core_binding = None if identity_type == "compression_worker" else "gpt"

    decision = PolicyService(settings).decide(
        resource_type="conversations" if expected_risk == "green" else "prompts",
        operation=operation,
        system_identity_type=identity_type,
        core_ai_binding=core_binding,
        runtime_role="main_chat",
    )

    assert decision["decision"] == expected_decision
    assert decision["risk_level"] == expected_risk


def test_pending_change_requires_confirmation_and_apply_is_idempotent(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PendingChangeService(settings)

    proposed = service.propose_change(
        change_type="noop.audit_only",
        target_type="prompts",
        target_id="prompt-1",
        operation="prompt.update",
        actor_type="user",
        actor_id="tester",
        idempotency_key="same-change-once",
        before={"content": "old"},
        proposed_after={"content": "new"},
    )
    pending_id = proposed["pending_change"]["id"]
    assert proposed["pending_change"]["status"] == "awaiting_confirmation"

    with pytest.raises(AppError) as exc_info:
        service.apply_change(pending_change_id=pending_id)
    assert exc_info.value.code == "PTA-PENDING-1001"

    replay = service.propose_change(
        change_type="noop.audit_only",
        target_type="prompts",
        target_id="prompt-1",
        operation="prompt.update",
        actor_type="user",
        actor_id="tester",
        idempotency_key="same-change-once",
        before={"content": "old"},
        proposed_after={"content": "new"},
    )
    assert replay["pending_change"]["id"] == pending_id
    assert replay["idempotent_replay"] is True

    confirmed = service.confirm_change(pending_change_id=pending_id, actor_id="tester")
    assert confirmed["pending_change"]["status"] == "approved"

    applied = service.apply_change(pending_change_id=pending_id)
    assert applied["pending_change"]["status"] == "applied"
    assert applied["pending_change"]["apply_result"]["applied"] is True

    applied_again = service.apply_change(pending_change_id=pending_id)
    assert applied_again["pending_change"]["id"] == pending_id
    assert applied_again["idempotent_replay"] is True


def test_pending_change_failure_is_recorded_without_marking_applied(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PendingChangeService(settings)

    proposed = service.propose_change(
        change_type="unregistered.change",
        target_type="conversations",
        target_id="conversation-1",
        operation="conversation.create",
    )
    pending_id = proposed["pending_change"]["id"]

    with pytest.raises(AppError) as exc_info:
        service.apply_change(pending_change_id=pending_id)
    assert exc_info.value.code == "PTA-PENDING-1004"

    failed = service.get_change(pending_id)
    assert failed["status"] == "failed"
    assert failed["applied_at"] is None
    assert failed["error_code"] == "PTA-PENDING-1004"


def test_pending_change_api_blocks_red_zone_and_exposes_audit_queries(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    denied = client.post(
        "/api/pending-changes",
        headers={"X-Request-ID": "m07-red-api", "X-Idempotency-Key": "m07-red-api"},
        json={
            "change_type": "noop.audit_only",
            "target_type": "public_core_memory",
            "target_id": "public-memory-1",
            "operation": "read",
            "system_identity_type": "room_external_model",
            "runtime_role": "creative_assistant",
        },
    )

    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "PTA-POLICY-0403"
    logs = client.get("/api/audit-logs", params={"request_id": "m07-red-api"})
    assert logs.status_code == 200
    assert logs.json()["audit_logs"][0]["decision"] == "deny"


def test_pending_change_api_confirm_and_apply(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    proposed = client.post(
        "/api/pending-changes",
        headers={"X-Idempotency-Key": "m07-api-confirm-apply"},
        json={
            "change_type": "noop.audit_only",
            "target_type": "prompts",
            "target_id": "prompt-api",
            "operation": "prompt.update",
            "actor_type": "user",
            "actor_id": "tester",
        },
    )
    assert proposed.status_code == 200
    pending_id = proposed.json()["pending_change"]["id"]

    blocked_apply = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert blocked_apply.status_code == 409

    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={"actor_id": "tester"})
    assert confirmed.status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200
    assert applied.json()["pending_change"]["status"] == "applied"
