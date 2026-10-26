from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST = "20260801_0039_v42_worldbook_contracts"


def upgrade(tmp_path: Path, *, app_env: str = "test") -> tuple[Settings, TestClient]:
    kwargs = {"local_session_secret": "v42-data01-session-secret-material-0001"} if app_env != "test" else {}
    settings = Settings(app_env=app_env, data_dir=tmp_path, debug=False, **kwargs)
    DatabaseService(settings).upgrade()
    return settings, TestClient(create_app(settings))


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-data01",
        user_display_name="GPT Data 01",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def make_turn(client: TestClient, conversation_id: str, text: str = "ARTIFACT_SOURCE") -> dict:
    response = client.post(
        "/api/core-ai/gpt/chat",
        headers={"X-Request-ID": "data01-turn"},
        json={"conversation_id": conversation_id, "content": text},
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


def create_text_artifact(client: TestClient, turn: dict, conversation_id: str, *, key: str, content: str = "VERSION_ONE") -> dict:
    response = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": key},
        json={
            "conversation_id": conversation_id,
            "display_name": "report.md",
            "artifact_type": "document",
            "origin_type": "model",
            "created_by_model_instance_id": turn["model_instance_id"],
            "content_text": content,
            "original_filename": "report.md",
            "mime_type": "text/markdown",
            "source_type": "model_output",
            "source_id": turn["assistant_message_id"],
            "source_version_id": turn["assistant_message"]["active_version_id"],
            "message_id": turn["assistant_message_id"],
            "message_version_id": turn["assistant_message"]["active_version_id"],
            "message_link_type": "generated",
            "context_build_record_id": turn["context_build_record_id"],
            "context_link_type": "generated",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_data01_migration_creates_artifact_archive_tables(tmp_path: Path) -> None:
    settings, _ = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        names = {
            row["name"]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        assert {
            "files",
            "conversation_artifacts",
            "artifact_versions",
            "artifact_sources",
            "artifact_message_links",
            "artifact_ctx_links",
            "artifact_retention_state",
            "retention_review_jobs",
        } <= names
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)


def test_artifact_archive_links_message_and_ctx_without_public_content_or_path_leak(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="archive")
    turn = make_turn(client, conversation["id"])
    created = create_text_artifact(client, turn, conversation["id"], key="data01-create-001")
    artifact_id = created["artifact"]["id"]

    archive = client.get(f"/api/conversations/{conversation['id']}/artifacts")
    assert archive.status_code == 200, archive.text
    listed = archive.json()["artifacts"][0]
    assert listed["id"] == artifact_id
    assert listed["active_version_status"] == "complete"
    assert "content_text" not in str(listed)
    assert "storage_ref" not in str(listed)

    detail = client.get(f"/api/artifacts/{artifact_id}").json()
    assert detail["version_count"] == 1
    assert detail["message_links"][0]["message_id"] == turn["assistant_message_id"]
    assert detail["context_links"][0]["context_build_record_id"] == turn["context_build_record_id"]
    assert "message_content" not in detail["message_links"][0]

    preview = client.get(f"/api/artifacts/{artifact_id}/preview").json()
    assert preview["preview_text"] == "VERSION_ONE"
    assert preview["storage_ref_exposed"] is False
    copied = client.post(f"/api/artifacts/{artifact_id}/copy-content").json()
    assert copied["content_text"] == "VERSION_ONE"
    assert copied["checksum_sha256"] == hashlib.sha256(b"VERSION_ONE").hexdigest()

    source = client.get(f"/api/artifacts/{artifact_id}/source-message").json()
    assert source["message_links"][0]["message_content"].startswith("已连接本地模拟模型")

    connection = connect_sqlite(settings.database_path)
    try:
        log = connection.execute(
            "SELECT after_json FROM logs WHERE action_type = 'artifact.create' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()["after_json"]
    finally:
        close_quietly(connection)
    assert "VERSION_ONE" not in log
    assert '"content_logged":false' in log


def test_artifact_versions_are_append_only_and_failed_history_is_preserved(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    turn = make_turn(client, conversation["id"])
    created = create_text_artifact(client, turn, conversation["id"], key="data01-create-002", content="OLD_CONTENT")
    artifact_id = created["artifact"]["id"]

    failed = client.post(
        f"/api/artifacts/{artifact_id}/versions",
        headers={"X-Idempotency-Key": "data01-version-failed"},
        json={
            "content_text": "PARTIAL_OUTPUT",
            "status": "failed",
            "source_type": "model_output",
            "message_id": turn["assistant_message_id"],
            "message_version_id": turn["assistant_message"]["active_version_id"],
        },
    )
    assert failed.status_code == 200, failed.text
    complete = client.post(
        f"/api/artifacts/{artifact_id}/versions",
        headers={"X-Idempotency-Key": "data01-version-complete"},
        json={
            "content_text": "NEW_CONTENT",
            "status": "complete",
            "source_type": "model_output",
            "message_id": turn["assistant_message_id"],
            "message_version_id": turn["assistant_message"]["active_version_id"],
        },
    )
    assert complete.status_code == 200, complete.text

    versions = client.get(f"/api/artifacts/{artifact_id}/versions").json()["versions"]
    assert [item["version_number"] for item in versions] == [1, 2, 3]
    assert [item["status"] for item in versions] == ["complete", "failed", "complete"]
    assert all("content_text" not in item for item in versions)
    assert client.post(
        f"/api/artifacts/{artifact_id}/copy-content",
        params={"version_id": versions[0]["id"]},
    ).json()["content_text"] == "OLD_CONTENT"
    assert client.post(
        f"/api/artifacts/{artifact_id}/copy-content",
        params={"version_id": versions[1]["id"]},
    ).json()["content_text"] == "PARTIAL_OUTPUT"
    assert client.post(f"/api/artifacts/{artifact_id}/copy-content").json()["content_text"] == "NEW_CONTENT"


def test_artifact_writes_are_idempotent_and_cross_conversation_links_are_rejected(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    service = ConversationService(settings)
    first_conversation = service.create_conversation(space_id="space-app-room-area")
    second_conversation = service.create_conversation(space_id="space-app-room-area")
    first_turn = make_turn(client, first_conversation["id"], "FIRST")
    second_turn = make_turn(client, second_conversation["id"], "SECOND")

    first = create_text_artifact(client, first_turn, first_conversation["id"], key="data01-idempotent")
    replay = create_text_artifact(client, first_turn, first_conversation["id"], key="data01-idempotent")
    assert replay["artifact"]["id"] == first["artifact"]["id"]
    assert replay["version_count"] == 1

    collision = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": "data01-idempotent"},
        json={
            "conversation_id": second_conversation["id"],
            "display_name": "collision.md",
            "artifact_type": "document",
            "origin_type": "model",
            "created_by_model_instance_id": second_turn["model_instance_id"],
            "content_text": "COLLISION",
            "source_type": "model_output",
        },
    )
    assert collision.status_code == 409

    cross_link = client.post(
        f"/api/artifacts/{first['artifact']['id']}/versions",
        headers={"X-Idempotency-Key": "data01-cross-link"},
        json={
            "content_text": "SHOULD_NOT_WRITE",
            "source_type": "message",
            "message_id": second_turn["assistant_message_id"],
            "message_version_id": second_turn["assistant_message"]["active_version_id"],
        },
    )
    assert cross_link.status_code == 403
    assert len(client.get(f"/api/artifacts/{first['artifact']['id']}/versions").json()["versions"]) == 1


def test_artifact_api_rejects_notebook_source_and_requires_checksum_and_idempotency_integrity(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area")
    turn = make_turn(client, conversation["id"])

    missing_key = client.post(
        "/api/artifacts",
        json={
            "conversation_id": conversation["id"],
            "display_name": "missing.txt",
            "artifact_type": "document",
            "origin_type": "user",
            "content_text": "x",
        },
    )
    assert missing_key.status_code == 422

    notebook_source = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": "data01-notebook-denied"},
        json={
            "conversation_id": conversation["id"],
            "display_name": "forbidden.txt",
            "artifact_type": "document",
            "origin_type": "model",
            "created_by_model_instance_id": turn["model_instance_id"],
            "content_text": "PRIVATE_NOTEBOOK_SENTINEL",
            "source_type": "private_notebook",
        },
    )
    assert notebook_source.status_code == 400

    bad_checksum = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": "data01-bad-checksum"},
        json={
            "conversation_id": conversation["id"],
            "display_name": "bad.txt",
            "artifact_type": "document",
            "origin_type": "user",
            "content_text": "CONTENT",
            "checksum_sha256": "0" * 64,
        },
    )
    assert bad_checksum.status_code == 409


def test_retention_review_is_frozen_non_destructive_and_has_no_purge_route(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path)
    create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="retention")
    turn = make_turn(client, conversation["id"])
    first = create_text_artifact(client, turn, conversation["id"], key="data01-retain-a", content="AAA")

    prepared = client.post(
        "/api/retention/review",
        headers={"X-Idempotency-Key": "data01-review-001"},
        json={"conversation_id": conversation["id"]},
    )
    assert prepared.status_code == 200, prepared.text
    review = prepared.json()["retention_review"]
    assert prepared.json()["purge_executed"] is False
    assert review["artifact_count"] == 1
    assert review["review_snapshot"]["artifacts"][0]["artifact_id"] == first["artifact"]["id"]
    frozen_hash = review["review_snapshot_hash"]

    create_text_artifact(client, turn, conversation["id"], key="data01-retain-b", content="BBBB")
    fetched = client.get(f"/api/retention/reviews/{review['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["retention_review"]["review_snapshot_hash"] == frozen_hash
    assert fetched.json()["retention_review"]["artifact_count"] == 1

    acknowledged = client.post(f"/api/retention/reviews/{review['id']}/mark-reviewed")
    assert acknowledged.status_code == 200
    assert acknowledged.json()["retention_review"]["status"] == "reviewed"
    assert acknowledged.json()["purge_executed"] is False

    openapi = client.get("/openapi.json").json()["paths"]
    assert "/api/retention/purge" not in openapi
    assert client.get(f"/api/conversations/{conversation['id']}/artifacts").json()["summary"]["artifact_count"] == 2


def test_room_scope_cannot_read_or_mutate_other_room_artifacts(tmp_path: Path) -> None:
    settings, client = upgrade(tmp_path, app_env="development")
    assert client.get("/").status_code == 200
    room_a = create_room_via_permission(client, name="Artifact Room A", key="data01-artifact-room-a")
    room_b = create_room_via_permission(client, name="Artifact Room B", key="data01-artifact-room-b")
    conversation_a = client.post(
        "/api/conversations",
        json={"space_id": room_a["id"], "title": "A"},
    ).json()["conversation"]
    conversation_b = client.post(
        "/api/conversations",
        json={"space_id": room_b["id"], "title": "B"},
    ).json()["conversation"]
    artifact_b = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": "data01-room-b"},
        json={
            "conversation_id": conversation_b["id"],
            "display_name": "b.txt",
            "artifact_type": "document",
            "origin_type": "user",
            "content_text": "ROOM_B_SECRET",
            "source_type": "manual_import",
        },
    ).json()["artifact"]

    switched = client.post("/api/session/context/switch", json={"space_id": room_a["id"]})
    assert switched.status_code == 200
    assert client.get(f"/api/conversations/{conversation_b['id']}/artifacts").status_code == 404
    assert client.get(f"/api/artifacts/{artifact_b['id']}").status_code == 404
    assert client.post(
        f"/api/artifacts/{artifact_b['id']}/versions",
        headers={"X-Idempotency-Key": "data01-room-cross-write"},
        json={"content_text": "MUTATION"},
    ).status_code == 403

    local = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": "data01-room-a"},
        json={
            "conversation_id": conversation_a["id"],
            "display_name": "a.txt",
            "artifact_type": "document",
            "origin_type": "user",
            "content_text": "ROOM_A_CONTENT",
            "source_type": "manual_import",
        },
    )
    assert local.status_code == 200, local.text


def test_artifact_migration_upgrades_existing_m35_database_without_changing_old_rows(tmp_path: Path) -> None:
    from private_ai_terminal.db.migrations import REGISTERED_MIGRATIONS
    from private_ai_terminal.db.migration_runner import MigrationRunner

    database_path = tmp_path / "m35.sqlite3"
    old_runner = MigrationRunner(database_path, migrations=REGISTERED_MIGRATIONS[:-1])
    old_runner.upgrade()
    old_settings = Settings(app_env="test", data_dir=tmp_path, database_filename="m35.sqlite3")
    conversation = ConversationService(old_settings).create_conversation(
        space_id="space-app-room-area",
        title="pre-existing-m35",
    )
    ConversationService(old_settings).add_message(
        conversation_id=conversation["id"],
        role="user",
        content="OLD_ROW_MUST_SURVIVE",
    )

    upgraded = MigrationRunner(database_path).upgrade()
    assert upgraded == [LATEST]
    connection = connect_sqlite(database_path)
    try:
        assert connection.execute(
            "SELECT title FROM conversations WHERE id = ?",
            (conversation["id"],),
        ).fetchone()["title"] == "pre-existing-m35"
        assert connection.execute(
            "SELECT content FROM message_versions WHERE content = 'OLD_ROW_MUST_SURVIVE'"
        ).fetchone()["content"] == "OLD_ROW_MUST_SURVIVE"
        assert connection.execute("SELECT COUNT(*) AS count FROM conversation_artifacts").fetchone()["count"] == 0
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)


def test_artifact_migration_downgrade_restore_drill_preserves_preexisting_chat(tmp_path: Path) -> None:
    from private_ai_terminal.db.migration_runner import MigrationRunner

    settings, client = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(
        space_id="space-app-room-area",
        title="survive-data01-downgrade",
    )
    artifact = client.post(
        "/api/artifacts",
        headers={"X-Idempotency-Key": "data01-downgrade-artifact"},
        json={
            "conversation_id": conversation["id"],
            "display_name": "temporary.txt",
            "artifact_type": "document",
            "origin_type": "user",
            "content_text": "TEMPORARY_ARTIFACT",
            "source_type": "manual_import",
        },
    )
    assert artifact.status_code == 200, artifact.text

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0039_v42_worldbook_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0038_v42_skill_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0037_v42_trusted_media_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0036_v42_trusted_mcp_runner"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0035_v42_trusted_search_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0034_v42_cli_runtime_readiness"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0033_v42_trusted_runtime_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0032_v42_capability_context_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0031_v42_memory_recall"
    assert runner.downgrade_latest_for_restore_drill() == "20260730_0030_v42_capability_registry"
    assert runner.downgrade_latest_for_restore_drill() == "20260730_0029_v42_permission_kernel"
    assert runner.downgrade_latest_for_restore_drill() == "20260730_0028_v42_notebook_access"
    assert runner.downgrade_latest_for_restore_drill() == "20260728_0027_v42_retention_purge"
    assert runner.downgrade_latest_for_restore_drill() == "20260728_0026_v42_reference_bridge_packages"
    assert runner.downgrade_latest_for_restore_drill() == "20260728_0025_v42_artifact_archive"
    connection = connect_sqlite(settings.database_path)
    try:
        names = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "conversation_artifacts" not in names
        assert "artifact_versions" not in names
        assert connection.execute(
            "SELECT title FROM conversations WHERE id = ?",
            (conversation["id"],),
        ).fetchone()["title"] == "survive-data01-downgrade"
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        close_quietly(connection)
