from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.database_service import DatabaseService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def confirm_and_apply(client: TestClient, proposal_response) -> dict:
    assert proposal_response.status_code == 200, proposal_response.text
    proposal = proposal_response.json()
    pending_id = proposal["pending_change"]["id"]
    assert proposal["pending_change"]["status"] == "awaiting_confirmation"
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    assert applied.json()["pending_change"]["verification_status"] == "passed"
    return applied.json()


def test_settings_api_requires_permission_then_persists_across_app_recreation_and_blocks_generic_secrets(
    tmp_path: Path,
) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))

    proposal = client.put(
        "/api/settings/theme",
        json={"value": {"mode": "dark"}},
        headers={"X-Idempotency-Key": "m03-setting-theme-v1"},
    )
    assert proposal.status_code == 200
    assert client.get("/api/settings/theme").status_code == 404
    confirm_and_apply(client, proposal)

    persisted_now = client.get("/api/settings/theme")
    assert persisted_now.status_code == 200
    assert persisted_now.json()["setting"]["value_json"] == {"mode": "dark"}
    assert persisted_now.json()["setting"]["is_secret"] is False

    # Generic settings are not a credential transport. Plain secret material must
    # never be copied into the pending tables while awaiting confirmation.
    secret = client.put(
        "/api/settings/provider_key_ref",
        json={"value": {"api_key": "sk-test-secret-value"}, "is_secret": True},
        headers={"X-Idempotency-Key": "m03-setting-secret-v1"},
    )
    assert secret.status_code == 409
    assert secret.json()["error"]["code"] == "PTA-SETTING-SECRET-1004"

    new_client = TestClient(create_app(settings))
    persisted = new_client.get("/api/settings/theme")
    assert persisted.status_code == 200
    assert persisted.json()["setting"]["value_json"] == {"mode": "dark"}
    assert new_client.get("/api/settings/provider_key_ref").status_code == 404


def test_prompt_api_adds_new_version_via_permission_without_overwriting_old_content(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))

    proposed_create = client.post(
        "/api/prompts",
        json={
            "prompt_key": "space.default",
            "title": "Space Default",
            "content": "first prompt",
            "created_by": "spoofed-public-caller",
        },
        headers={"X-Idempotency-Key": "m03-prompt-create-v1"},
    )
    assert proposed_create.status_code == 200
    assert client.get("/api/prompts/space.default").status_code == 404
    applied_create = confirm_and_apply(client, proposed_create)
    prompt = applied_create["pending_change"]["apply_result"]["prompt"]
    prompt_id = prompt["id"]
    first_version_id = prompt["current_version_id"]

    proposed_version = client.post(
        "/api/prompts/space.default/versions",
        json={
            "content": "second prompt",
            "change_reason": "M03 version test",
            "created_by": "another-spoofed-caller",
        },
        headers={"X-Idempotency-Key": "m03-prompt-version-v2"},
    )
    assert proposed_version.status_code == 200
    before_apply = client.get("/api/prompts/space.default").json()["prompt"]
    assert before_apply["current_version_id"] == first_version_id
    applied_version = confirm_and_apply(client, proposed_version)
    updated = applied_version["pending_change"]["apply_result"]["prompt"]
    second_version_id = updated["current_version_id"]
    assert second_version_id != first_version_id
    assert updated["current_version"]["version_number"] == 2

    versions = client.get("/api/prompts/space.default/versions")
    assert versions.status_code == 200
    assert [row["content"] for row in versions.json()["versions"]] == ["first prompt", "second prompt"]
    assert [row["is_current"] for row in versions.json()["versions"]] == [False, True]
    # Caller-supplied created_by is never trusted; the signed local session owns
    # both mutations.
    assert {row["created_by"] for row in versions.json()["versions"]} == {"test-local-user"}

    connection = connect_sqlite(settings.database_path)
    try:
        stored = connection.execute(
            "SELECT content, created_by FROM prompt_versions WHERE prompt_id = ? ORDER BY version_number",
            (prompt_id,),
        ).fetchall()
    finally:
        close_quietly(connection)
    assert [row["content"] for row in stored] == ["first prompt", "second prompt"]
    assert {row["created_by"] for row in stored} == {"test-local-user"}
