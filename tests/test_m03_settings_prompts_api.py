from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.services.database_service import DatabaseService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def test_settings_api_persists_across_app_recreation_and_redacts_secret_values(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))

    response = client.put("/api/settings/theme", json={"value": {"mode": "dark"}})
    assert response.status_code == 200
    assert response.json()["setting"]["value_json"] == {"mode": "dark"}

    secret = client.put("/api/settings/provider_key_ref", json={"value": "key-ref-only", "is_secret": True})
    assert secret.status_code == 200
    assert secret.json()["setting"]["value_json"] == {"redacted": True}

    new_client = TestClient(create_app(settings))
    persisted = new_client.get("/api/settings/theme")
    assert persisted.status_code == 200
    assert persisted.json()["setting"]["value_json"] == {"mode": "dark"}
    hidden = new_client.get("/api/settings/provider_key_ref")
    assert hidden.json()["setting"]["value_json"] == {"redacted": True}


def test_prompt_api_adds_new_version_without_overwriting_old_content(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    client = TestClient(create_app(settings))

    created = client.post(
        "/api/prompts",
        json={"prompt_key": "space.default", "title": "Space Default", "content": "first prompt"},
    )
    assert created.status_code == 200
    prompt_id = created.json()["prompt"]["id"]
    first_version_id = created.json()["prompt"]["current_version_id"]

    updated = client.post(
        "/api/prompts/space.default/versions",
        json={"content": "second prompt", "change_reason": "M03 version test"},
    )
    assert updated.status_code == 200
    second_version_id = updated.json()["prompt"]["current_version_id"]
    assert second_version_id != first_version_id
    assert updated.json()["prompt"]["current_version"]["version_number"] == 2

    versions = client.get("/api/prompts/space.default/versions")
    assert versions.status_code == 200
    assert [row["content"] for row in versions.json()["versions"]] == ["first prompt", "second prompt"]
    assert [row["is_current"] for row in versions.json()["versions"]] == [False, True]

    connection = connect_sqlite(settings.database_path)
    try:
        stored = connection.execute(
            "SELECT content FROM prompt_versions WHERE prompt_id = ? ORDER BY version_number",
            (prompt_id,),
        ).fetchall()
    finally:
        close_quietly(connection)
    assert [row["content"] for row in stored] == ["first prompt", "second prompt"]
