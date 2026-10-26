from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.pending_change_service import PendingChangeService

LATEST = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path, debug=False)
    DatabaseService(settings).upgrade()
    return settings


def make_client(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = Settings(
        app_env="development",
        data_dir=tmp_path,
        debug=False,
        **{"local_session_secret": "perm01-local-session-signing-material-0001"},
    )
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    return settings, client


def create_room(client: TestClient, name: str = "PERM Room") -> dict:
    response = client.post(
        "/api/spaces",
        json={"parent_id": "space-app-room-area", "space_type": "app_room", "name": name},
        headers={"X-Idempotency-Key": f"perm-room-create:{name}"},
    )
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]["space"]


def proposal_items() -> list[dict]:
    return [
        {
            "item_key": "one",
            "action_type": "settings.set",
            "target_type": "settings",
            "apply_payload": {"key": "perm.one", "value": 1},
        },
        {
            "item_key": "two",
            "action_type": "settings.set",
            "target_type": "settings",
            "apply_payload": {"key": "perm.two", "value": 2},
        },
    ]


def propose_partial(service: PendingChangeService, key: str = "partial-1") -> dict:
    return service.propose_change(
        change_type="settings.batch",
        target_type="settings",
        operation="settings.update",
        actor_type="user",
        actor_id="tester",
        idempotency_key=key,
        idempotency_scope="test-user:root",
        item_mode="partial",
        items=proposal_items(),
    )


def test_perm01_migration_creates_kernel_tables_and_columns(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    status = DatabaseService(settings).status()
    assert status["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(pending_changes)")}
    finally:
        close_quietly(connection)
    assert {"pending_action_items", "permission_confirmation_items", "pending_execution_reviews", "write_command_receipts"} <= tables
    assert {"idempotency_scope", "request_fingerprint", "item_mode", "verification_status", "state_version"} <= columns


def test_public_proposal_requires_idempotency_key(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    response = client.post(
        "/api/pending-changes",
        json={"change_type": "noop.audit_only", "target_type": "settings", "operation": "settings.update"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PTA-IDEMPOTENCY-1001"


def test_public_body_and_header_idempotency_must_match(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    response = client.post(
        "/api/pending-changes",
        headers={"X-Idempotency-Key": "header"},
        json={
            "change_type": "noop.audit_only",
            "target_type": "settings",
            "operation": "settings.update",
            "idempotency_key": "body",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PTA-IDEMPOTENCY-1000"


def test_scoped_idempotency_replays_same_payload(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    kwargs = dict(
        change_type="noop.audit_only",
        target_type="settings",
        operation="settings.update",
        actor_type="user",
        actor_id="tester",
        idempotency_key="same",
        idempotency_scope="scope-a",
        proposed_after={"value": 1},
    )
    first = service.propose_change(**kwargs)
    second = service.propose_change(**kwargs)
    assert second["idempotent_replay"] is True
    assert first["pending_change"]["id"] == second["pending_change"]["id"]


def test_scoped_idempotency_rejects_different_payload(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    base = dict(
        change_type="noop.audit_only",
        target_type="settings",
        operation="settings.update",
        actor_type="user",
        actor_id="tester",
        idempotency_key="collision",
        idempotency_scope="scope-a",
    )
    service.propose_change(**base, proposed_after={"value": 1})
    with pytest.raises(AppError) as exc:
        service.propose_change(**base, proposed_after={"value": 2})
    assert exc.value.code == "PTA-IDEMPOTENCY-0409"


def test_same_idempotency_key_isolated_between_scopes(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    first = service.propose_change(
        change_type="noop.audit_only", target_type="settings", operation="settings.update",
        idempotency_key="shared", idempotency_scope="room-a",
    )
    second = service.propose_change(
        change_type="noop.audit_only", target_type="settings", operation="settings.update",
        idempotency_key="shared", idempotency_scope="room-b",
    )
    assert first["pending_change"]["id"] != second["pending_change"]["id"]


def test_public_cannot_spoof_core_ai_identity_to_bypass_policy(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    response = client.post(
        "/api/pending-changes",
        headers={"X-Idempotency-Key": "spoof-core"},
        json={
            "change_type": "noop.audit_only",
            "target_type": "public_core_memory",
            "operation": "retrieve",
            "system_identity_type": "core_ai",
            "core_ai_binding": "gpt",
            "model_instance_id": "spoofed",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-POLICY-0403"


def test_room_cannot_create_root_scoped_pending_change(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room = create_room(client)
    assert client.post("/api/session/context/switch", json={"space_id": room["id"]}).status_code == 200
    response = client.post(
        "/api/pending-changes",
        headers={"X-Idempotency-Key": "room-root"},
        json={
            "change_type": "noop.audit_only", "target_type": "settings", "operation": "settings.update",
            "scope_space_id": "space-root",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-PENDING-SCOPE-0403"


def test_room_list_get_and_confirm_hide_root_pending(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room = create_room(client)
    created = client.post(
        "/api/pending-changes",
        headers={"X-Idempotency-Key": "root-pending"},
        json={
            "change_type": "noop.audit_only", "target_type": "settings", "operation": "settings.update",
            "scope_space_id": "space-root",
        },
    )
    assert created.status_code == 200, created.text
    pending_id = created.json()["pending_change"]["id"]
    assert client.post("/api/session/context/switch", json={"space_id": room["id"]}).status_code == 200
    listed = client.get("/api/pending-changes")
    assert listed.status_code == 200
    assert pending_id not in {row["id"] for row in listed.json()["pending_changes"]}
    assert client.get(f"/api/pending-changes/{pending_id}").status_code == 404
    denied = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert denied.status_code == 403


def test_action_items_are_persisted_and_returned(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    result = propose_partial(PendingChangeService(settings))
    assert [item["item_key"] for item in result["action_items"]] == ["one", "two"]
    assert result["pending_change"]["item_mode"] == "partial"


def test_partial_approval_applies_only_selected_items(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    proposed = propose_partial(service)
    pending_id = proposed["pending_change"]["id"]
    confirmed = service.confirm_change(
        pending_change_id=pending_id,
        actor_type="user", actor_id="tester",
        approved_item_keys=["one"], rejected_item_keys=["two"],
    )
    assert {item["item_key"]: item["status"] for item in confirmed["action_items"]} == {"one": "approved", "two": "rejected"}
    applied = service.apply_change(pending_change_id=pending_id, actor_type="user", actor_id="tester")
    assert applied["execution_review"]["status"] == "partial"
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.settings is not None
        assert uow.settings.get_value("perm.one") == 1
        assert uow.settings.get_value("perm.two") is None
        uow.commit()


def test_required_action_item_cannot_be_rejected(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    result = service.propose_change(
        change_type="settings.batch", target_type="settings", operation="settings.update",
        idempotency_key="required", idempotency_scope="test", item_mode="partial",
        items=[
            {**proposal_items()[0], "is_required": True},
            proposal_items()[1],
        ],
    )
    with pytest.raises(AppError) as exc:
        service.confirm_change(
            pending_change_id=result["pending_change"]["id"],
            approved_item_keys=["two"], rejected_item_keys=["one"],
        )
    assert exc.value.code == "PTA-PENDING-ITEM-1004"


def test_execution_failure_rolls_back_prior_item_domain_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    proposed = propose_partial(service, key="rollback")
    pending_id = proposed["pending_change"]["id"]
    service.confirm_change(pending_change_id=pending_id, approved_item_keys=["one", "two"])
    original = service._apply_registered_item
    calls = 0

    def fail_second(uow, pending, item, *, item_count):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise AppError("PTA-TEST-0500", "simulated second item failure", 500)
        return original(uow, pending, item, item_count=item_count)

    monkeypatch.setattr(service, "_apply_registered_item", fail_second)
    with pytest.raises(AppError) as exc:
        service.apply_change(pending_change_id=pending_id)
    assert exc.value.code == "PTA-TEST-0500"
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.settings is not None
        assert uow.settings.get_value("perm.one") is None
        assert uow.settings.get_value("perm.two") is None
        uow.commit()
    review = service.get_review(pending_id)
    assert review["status"] == "failed"
    assert review["metadata"]["rolled_back_to_savepoint"] is True


def test_execution_review_snapshot_hash_is_verifiable(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    proposed = service.propose_change(
        change_type="noop.audit_only", target_type="settings", operation="settings.update",
        idempotency_key="review", idempotency_scope="test",
    )
    pending_id = proposed["pending_change"]["id"]
    service.confirm_change(pending_change_id=pending_id)
    result = service.apply_change(pending_change_id=pending_id)
    review = result["execution_review"]
    expected = hashlib.sha256(json.dumps(review["result_snapshot"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert review["result_snapshot_hash"] == expected
    detail = service.get_change_details(pending_id)
    assert detail["pending_change"]["verification_snapshot_hash"] == expected


def test_apply_is_idempotent_and_creates_single_review(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    proposed = service.propose_change(
        change_type="noop.audit_only", target_type="settings", operation="settings.update",
        idempotency_key="apply-once", idempotency_scope="test",
    )
    pending_id = proposed["pending_change"]["id"]
    service.confirm_change(pending_change_id=pending_id)
    first = service.apply_change(pending_change_id=pending_id)
    second = service.apply_change(pending_change_id=pending_id)
    assert first["pending_change"]["status"] == "applied"
    assert second["idempotent_replay"] is True
    connection = connect_sqlite(settings.database_path)
    try:
        count = connection.execute("SELECT COUNT(*) FROM pending_execution_reviews WHERE pending_change_id = ?", (pending_id,)).fetchone()[0]
    finally:
        close_quietly(connection)
    assert count == 1


def test_reject_revokes_active_confirmation_and_rejects_approved_items(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    proposed = propose_partial(service, key="reject-after-confirm")
    pending_id = proposed["pending_change"]["id"]
    service.confirm_change(pending_change_id=pending_id, approved_item_keys=["one", "two"])
    rejected = service.reject_change(pending_change_id=pending_id, reason="user changed mind")
    assert rejected["pending_change"]["status"] == "rejected"
    assert {item["status"] for item in rejected["action_items"]} == {"rejected"}
    connection = connect_sqlite(settings.database_path)
    try:
        statuses = {row[0] for row in connection.execute("SELECT status FROM permission_confirmations WHERE pending_change_id = ?", (pending_id,))}
    finally:
        close_quietly(connection)
    assert statuses == {"revoked"}


def test_concurrent_confirm_creates_one_active_confirmation(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    service = PendingChangeService(settings)
    proposed = service.propose_change(
        change_type="noop.audit_only", target_type="settings", operation="settings.update",
        idempotency_key="concurrent-confirm", idempotency_scope="test",
    )
    pending_id = proposed["pending_change"]["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: PendingChangeService(settings).confirm_change(pending_change_id=pending_id), range(2)))
    assert {row["pending_change"]["status"] for row in results} == {"approved"}
    connection = connect_sqlite(settings.database_path)
    try:
        active = connection.execute("SELECT COUNT(*) FROM permission_confirmations WHERE pending_change_id = ? AND status='active'", (pending_id,)).fetchone()[0]
    finally:
        close_quietly(connection)
    assert active == 1


def test_review_endpoint_returns_frozen_review(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    created = client.post(
        "/api/pending-changes",
        headers={"X-Idempotency-Key": "api-review"},
        json={"change_type": "noop.audit_only", "target_type": "settings", "operation": "settings.update"},
    )
    assert created.status_code == 200, created.text
    pending_id = created.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    assert client.post(f"/api/pending-changes/{pending_id}/apply", json={}).status_code == 200
    response = client.get(f"/api/pending-changes/{pending_id}/review")
    assert response.status_code == 200
    assert response.json()["execution_review"]["status"] == "passed"


def apply_api_pending(client: TestClient, response) -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]


def create_external_config_for_room(client: TestClient, room_id: str, suffix: str) -> dict:
    return apply_api_pending(
        client,
        client.post(
            "/api/external-api-configs",
            headers={"X-Idempotency-Key": f"perm-external-{suffix}"},
            json={
                "space_id": room_id,
                "provider_name": "fake",
                "api_base_url": "http://fake.local",
                "upstream_model_id": f"room-helper-{suffix}",
                "user_display_name": f"Room helper {suffix}",
                "system_identity_type": "room_external_model",
                "runtime_role": "creative_assistant",
                "scope_type": "app_room_scoped",
                "scope_space_id": room_id,
                "allowed_memory_layers": ["space_memory"],
            },
        ),
    )


def create_project_for_room(client: TestClient, room_id: str, suffix: str) -> dict:
    return apply_api_pending(
        client,
        client.post(
            "/api/projects",
            headers={"X-Idempotency-Key": f"perm-project-{suffix}"},
            json={"name": f"Project {suffix}", "default_space_id": room_id},
        ),
    )["project"]


def test_room_cannot_read_root_configuration_registries(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room = create_room(client, "PERM registry room")
    assert client.post("/api/session/context/switch", json={"space_id": room["id"]}).status_code == 200
    for path in ("/api/settings", "/api/prompts", "/api/model-instances", "/api/core-ai/identities"):
        response = client.get(path)
        assert response.status_code == 403, (path, response.text)
        assert response.json()["error"]["code"] == "PTA-AUTH-SCOPE-0403"


def test_external_api_config_reads_are_room_scoped(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room_a = create_room(client, "PERM external A")
    room_b = create_room(client, "PERM external B")
    result_a = create_external_config_for_room(client, room_a["id"], "a")
    result_b = create_external_config_for_room(client, room_b["id"], "b")
    config_a = result_a["external_api_config_id"]
    config_b = result_b["external_api_config_id"]

    root_list = client.get("/api/external-api-configs", params={"include_disabled": True})
    assert {row["id"] for row in root_list.json()["external_api_configs"]} >= {config_a, config_b}

    assert client.post("/api/session/context/switch", json={"space_id": room_a["id"]}).status_code == 200
    room_list = client.get("/api/external-api-configs", params={"include_disabled": True})
    assert {row["id"] for row in room_list.json()["external_api_configs"]} == {config_a}
    assert client.get(f"/api/external-api-configs/{config_a}").status_code == 200
    assert client.get(f"/api/external-api-configs/{config_b}").status_code == 404
    denied = client.patch(
        f"/api/external-api-configs/{config_b}",
        headers={"X-Idempotency-Key": "perm-cross-room-external"},
        json={"user_display_name": "forbidden"},
    )
    assert denied.status_code == 403


def test_project_reads_and_updates_are_room_scoped(tmp_path: Path) -> None:
    _, client = make_client(tmp_path)
    room_a = create_room(client, "PERM project A")
    room_b = create_room(client, "PERM project B")
    project_a = create_project_for_room(client, room_a["id"], "a")
    project_b = create_project_for_room(client, room_b["id"], "b")

    assert client.post("/api/session/context/switch", json={"space_id": room_a["id"]}).status_code == 200
    listed = client.get("/api/projects")
    assert {row["id"] for row in listed.json()["projects"]} == {project_a["id"]}
    assert client.get(f"/api/projects/{project_b['id']}/conversation-links").status_code == 404
    denied = client.patch(
        f"/api/projects/{project_b['id']}",
        headers={"X-Idempotency-Key": "perm-cross-room-project"},
        json={"name": "forbidden"},
    )
    assert denied.status_code == 403

    own = client.patch(
        f"/api/projects/{project_a['id']}",
        headers={"X-Idempotency-Key": "perm-own-room-project"},
        json={"name": "Project A updated"},
    )
    assert own.status_code == 200, own.text
    assert own.json()["pending_change"]["scope_space_id"] == room_a["id"]
