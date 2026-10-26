from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.repositories.artifact_repository import ArtifactRepository
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService

LATEST = "20260801_0039_v42_worldbook_contracts"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


def upgrade(tmp_path: Path, *, app_env: str = "test") -> tuple[Settings, TestClient]:
    kwargs = {"local_session_secret": "v42-data01-r4-session-secret-material"} if app_env != "test" else {}
    settings = Settings(app_env=app_env, data_dir=tmp_path, debug=False, **kwargs)
    DatabaseService(settings).upgrade()
    return settings, TestClient(create_app(settings))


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


def create_artifact(client: TestClient, conversation_id: str, key: str, content: str) -> dict:
    response = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": key},
        json={
            "conversation_id": conversation_id,
            "display_name": f"{key}.txt",
            "artifact_type": "document",
            "origin_type": "user",
            "content_text": content,
            "source_type": "manual_import",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def prepare_review(client: TestClient, conversation_id: str, key: str) -> dict:
    response = client.post(
        "/api/retention/review",
        headers={"X-Idempotency-Key": key},
        json={"conversation_id": conversation_id},
    )
    assert response.status_code == 200, response.text
    return response.json()["retention_review"]


def mark_reviewed(client: TestClient, review_id: str) -> dict:
    response = client.post(f"/api/retention/reviews/{review_id}/mark-reviewed")
    assert response.status_code == 200, response.text
    return response.json()["retention_review"]


def prepare_purge(client: TestClient, review: dict, key: str) -> dict:
    response = client.post(
        f"/api/retention/reviews/{review['id']}/prepare-purge",
        headers={"X-Idempotency-Key": key},
        json={"expected_snapshot_hash": review["review_snapshot_hash"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def execute_purge(client: TestClient, transaction: dict, snapshot_hash: str) -> dict:
    response = client.post(
        f"/api/retention/purge-transactions/{transaction['id']}/execute",
        json={"expected_snapshot_hash": snapshot_hash, "confirmation_text": "PURGE"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_r4_migration_adds_transaction_tables_and_schedules_review(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    created = create_artifact(client, conversation["id"], "r4-review-after", "SCHEDULED")

    connection = connect_sqlite(settings.database_path)
    try:
        names = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"purge_transactions", "purge_transaction_items"} <= names
        retention = connection.execute(
            "SELECT review_after FROM artifact_retention_state WHERE artifact_id = ?",
            (created["artifact"]["id"],),
        ).fetchone()
        assert retention["review_after"]
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)

    overview = client.get("/api/artifacts/overview").json()
    assert overview["purge_enabled"] is True
    assert overview["purge_scope"] == "artifact_content_only"
    assert overview["conversation_messages_or_ctx_purged"] is False


def test_review_acknowledgement_hash_and_stale_snapshot_are_required(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    create_artifact(client, conversation["id"], "r4-stale-a", "AAA")
    review = prepare_review(client, conversation["id"], "r4-review-stale")

    before_ack = client.post(
        f"/api/retention/reviews/{review['id']}/prepare-purge",
        headers={"X-Idempotency-Key": "r4-purge-before-ack"},
        json={"expected_snapshot_hash": review["review_snapshot_hash"]},
    )
    assert before_ack.status_code == 409

    mark_reviewed(client, review["id"])
    wrong_hash = client.post(
        f"/api/retention/reviews/{review['id']}/prepare-purge",
        headers={"X-Idempotency-Key": "r4-purge-wrong-hash"},
        json={"expected_snapshot_hash": "0" * 64},
    )
    assert wrong_hash.status_code == 409

    create_artifact(client, conversation["id"], "r4-stale-b", "BBBB")
    stale = client.post(
        f"/api/retention/reviews/{review['id']}/prepare-purge",
        headers={"X-Idempotency-Key": "r4-purge-stale"},
        json={"expected_snapshot_hash": review["review_snapshot_hash"]},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "PTA-PURGE-4094"
    assert client.get(f"/api/conversations/{conversation['id']}/artifacts").json()["summary"]["artifact_count"] == 2


def test_copy_is_independent_and_survives_source_artifact_purge(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    service = ConversationService(settings)
    source = service.create_conversation(space_id="space-app-room-area", title="source")
    target = service.create_conversation(space_id="space-app-room-area", title="target")
    source_artifact = create_artifact(client, source["id"], "r4-source", "COPY_SURVIVES_PURGE")
    source_id = source_artifact["artifact"]["id"]

    copied_response = client.post(
        f"/api/artifacts/{source_id}/copy-to-conversation",
        headers={"X-Idempotency-Key": "r4-independent-copy"},
        json={"target_conversation_id": target["id"], "display_name": "independent.txt"},
    )
    assert copied_response.status_code == 200, copied_response.text
    copied = copied_response.json()
    copied_id = copied["artifact"]["id"]
    assert copied_id != source_id
    assert copied["sources"][0]["source_type"] == "copied_artifact"
    assert copied["sources"][0]["metadata"]["independent_lifecycle"] is True

    review = prepare_review(client, source["id"], "r4-review-source")
    mark_reviewed(client, review["id"])
    prepared = prepare_purge(client, review, "r4-purge-source")
    result = execute_purge(client, prepared["purge_transaction"], review["review_snapshot_hash"])
    assert result["purge_executed"] is True
    assert result["purge_transaction"]["purge_summary"]["independent_copied_artifacts_preserved"] is True

    assert client.get(f"/api/artifacts/{source_id}").status_code == 404
    source_connection = connect_sqlite(settings.database_path)
    try:
        source_version = source_connection.execute(
            "SELECT content_text, preview_text, size_bytes, checksum_sha256 FROM artifact_versions WHERE artifact_id = ?",
            (source_id,),
        ).fetchone()
        assert source_version["content_text"] == ""
        assert source_version["preview_text"] == ""
        assert source_version["size_bytes"] == 0
        assert source_version["checksum_sha256"] == EMPTY_SHA256
    finally:
        close_quietly(source_connection)

    copied_content = client.post(f"/api/artifacts/{copied_id}/copy-content")
    assert copied_content.status_code == 200
    assert copied_content.json()["content_text"] == "COPY_SURVIVES_PURGE"
    assert client.get(f"/api/conversations/{target['id']}/artifacts").json()["summary"]["artifact_count"] == 1


def test_purge_requires_explicit_confirmation_is_idempotent_and_keeps_chat(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    message = ConversationService(settings).add_message(
        conversation_id=conversation["id"], role="user", content="CHAT_MUST_REMAIN"
    )
    create_artifact(client, conversation["id"], "r4-confirm", "PURGE_ME")
    review = prepare_review(client, conversation["id"], "r4-review-confirm")
    mark_reviewed(client, review["id"])
    prepared = prepare_purge(client, review, "r4-purge-confirm")
    transaction = prepared["purge_transaction"]

    denied = client.post(
        f"/api/retention/purge-transactions/{transaction['id']}/execute",
        json={"expected_snapshot_hash": review["review_snapshot_hash"], "confirmation_text": "YES"},
    )
    assert denied.status_code == 400
    assert client.get(f"/api/conversations/{conversation['id']}/artifacts").json()["summary"]["artifact_count"] == 1

    first = execute_purge(client, transaction, review["review_snapshot_hash"])
    replay = execute_purge(client, transaction, review["review_snapshot_hash"])
    assert first["purge_transaction"]["id"] == replay["purge_transaction"]["id"]
    assert replay["purge_executed"] is True

    view = client.get(f"/api/conversations/{conversation['id']}/view")
    assert view.status_code == 200
    contents = [item["active_version"]["content"] for item in view.json()["messages_on_active_path"]]
    assert "CHAT_MUST_REMAIN" in contents
    assert message["message"]["id"]

    connection = connect_sqlite(settings.database_path)
    try:
        raw_logs = "\n".join(
            str(value)
            for row in connection.execute(
                "SELECT before_json, after_json, input_json, output_json, error_message FROM logs WHERE action_type LIKE 'retention.purge.%'"
            ).fetchall()
            for value in row
        )
    finally:
        close_quietly(connection)
    assert "PURGE_ME" not in raw_logs
    assert "CHAT_MUST_REMAIN" not in raw_logs


def test_unexpected_failure_rolls_back_all_artifact_content(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, client = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    first = create_artifact(client, conversation["id"], "r4-atomic-a", "ATOMIC_A")
    second = create_artifact(client, conversation["id"], "r4-atomic-b", "ATOMIC_B")
    review = prepare_review(client, conversation["id"], "r4-review-atomic")
    mark_reviewed(client, review["id"])
    prepared = prepare_purge(client, review, "r4-purge-atomic")
    transaction = prepared["purge_transaction"]

    original = ArtifactRepository.purge_artifact_content
    calls = {"count": 0}

    def fail_second(self: ArtifactRepository, artifact_id: str):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("injected purge failure")
        return original(self, artifact_id)

    monkeypatch.setattr(ArtifactRepository, "purge_artifact_content", fail_second)
    response = client.post(
        f"/api/retention/purge-transactions/{transaction['id']}/execute",
        json={"expected_snapshot_hash": review["review_snapshot_hash"], "confirmation_text": "PURGE"},
    )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "PTA-PURGE-0500"

    connection = connect_sqlite(settings.database_path)
    try:
        contents = {
            row["artifact_id"]: row["content_text"]
            for row in connection.execute(
                "SELECT artifact_id, content_text FROM artifact_versions WHERE artifact_id IN (?, ?)",
                (first["artifact"]["id"], second["artifact"]["id"]),
            ).fetchall()
        }
        assert contents[first["artifact"]["id"]] == "ATOMIC_A"
        assert contents[second["artifact"]["id"]] == "ATOMIC_B"
        lifecycles = {
            row["id"]: row["lifecycle_status"]
            for row in connection.execute(
                "SELECT id, lifecycle_status FROM conversation_artifacts WHERE id IN (?, ?)",
                (first["artifact"]["id"], second["artifact"]["id"]),
            ).fetchall()
        }
        assert set(lifecycles.values()) == {"active"}
        tx = connection.execute(
            "SELECT status, error_summary FROM purge_transactions WHERE id = ?", (transaction["id"],)
        ).fetchone()
        assert tx["status"] == "failed"
        assert tx["error_summary"] == "RuntimeError"
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)


def test_room_scope_cannot_prepare_or_execute_other_room_purge(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path, app_env="development")
    assert client.get("/").status_code == 200
    room_a = create_room_via_permission(client, name="Purge A", key="r4-room-a-create")
    room_b = create_room_via_permission(client, name="Purge B", key="r4-room-b-create")
    conv_b = client.post("/api/conversations", json={"space_id": room_b["id"], "title": "B"}).json()["conversation"]
    create_artifact(client, conv_b["id"], "r4-room-b", "ROOM_B_PURGE_SECRET")
    review = prepare_review(client, conv_b["id"], "r4-room-b-review")
    mark_reviewed(client, review["id"])
    prepared = prepare_purge(client, review, "r4-room-b-purge")

    assert client.post("/api/session/context/switch", json={"space_id": room_a["id"]}).status_code == 200
    get_tx = client.get(f"/api/retention/purge-transactions/{prepared['purge_transaction']['id']}")
    assert get_tx.status_code == 404
    execute = client.post(
        f"/api/retention/purge-transactions/{prepared['purge_transaction']['id']}/execute",
        json={"expected_snapshot_hash": review["review_snapshot_hash"], "confirmation_text": "PURGE"},
    )
    assert execute.status_code == 403


def test_migration_from_0026_preserves_existing_artifact_and_bridge_rows(tmp_path: Path) -> None:
    from private_ai_terminal.db.migration_runner import MigrationRunner
    from private_ai_terminal.db.migrations import REGISTERED_MIGRATIONS

    database_path = tmp_path / "r4.sqlite3"
    old_runner = MigrationRunner(database_path, migrations=REGISTERED_MIGRATIONS[:-1])
    old_runner.upgrade()
    old_settings = Settings(app_env="test", data_dir=tmp_path, database_filename="r4.sqlite3")
    old_client = TestClient(create_app(old_settings))
    conversation = ConversationService(old_settings).create_conversation(space_id="space-app-room-area")
    artifact = create_artifact(old_client, conversation["id"], "r4-preexisting", "PREEXISTING_R4")

    assert MigrationRunner(database_path).upgrade() == [LATEST]
    connection = connect_sqlite(database_path)
    try:
        row = connection.execute(
            "SELECT lifecycle_status FROM conversation_artifacts WHERE id = ?", (artifact["artifact"]["id"],)
        ).fetchone()
        assert row["lifecycle_status"] == "active"
        retention = connection.execute(
            "SELECT review_after FROM artifact_retention_state WHERE artifact_id = ?", (artifact["artifact"]["id"],)
        ).fetchone()
        assert retention["review_after"]
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)
