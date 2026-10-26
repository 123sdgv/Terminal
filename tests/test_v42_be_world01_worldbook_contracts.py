from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

LATEST = "20260801_0039_v42_worldbook_contracts"
PREVIOUS = "20260801_0038_v42_skill_contracts"


def make_settings(tmp_path: Path, *, development: bool = False) -> Settings:
    settings = Settings(
        app_env="development" if development else "test",
        data_dir=tmp_path / "data",
        debug=False,
        local_session_secret="world01-" + "local-session-material-0001",
    )
    DatabaseService(settings).upgrade()
    return settings


def make_client(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = make_settings(tmp_path, development=True)
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    return settings, client


def apply_pending(client: TestClient, response, *, result_key: str) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    pending = response.json()["pending_change"]
    assert pending["status"] in {"proposed", "awaiting_confirmation"}
    confirmed = client.post(f"/api/pending-changes/{pending['id']}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending['id']}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def create_space(client: TestClient, *, parent_id: str, space_type: str, name: str) -> dict[str, Any]:
    proposal = client.post(
        "/api/spaces",
        headers={"X-Idempotency-Key": f"world01-space:{space_type}:{name}"},
        json={"parent_id": parent_id, "space_type": space_type, "name": name},
    )
    return apply_pending(client, proposal, result_key="space")


def create_room(client: TestClient, name: str) -> dict[str, Any]:
    return create_space(client, parent_id="space-app-room-area", space_type="app_room", name=name)


def create_core(settings: Settings, *, upstream: str = "world01-core") -> dict[str, Any]:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name="WORLD01 Core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def create_external(settings: Settings, *, room_id: str) -> dict[str, Any]:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="world01-room-external",
        user_display_name="WORLD01 Room External",
        system_identity_type="room_external_model",
        runtime_role="main_chat",
        owner_scope_type="app_room_scoped",
        owner_space_id=room_id,
        allowed_tools=[],
    )


def create_entry(
    client: TestClient,
    *,
    owner_type: str,
    owner_id: str,
    title: str = "Dragon law",
    keywords: list[str] | None = None,
    content: str = "Dragons cannot cross the northern gate after sunset.",
    token_budget: int = 512,
    priority: int = 200,
    idem: str = "world01-entry-create",
) -> dict[str, Any]:
    proposal = client.post(
        "/api/worldbook/entries",
        headers={"X-Idempotency-Key": idem},
        json={
            "owner_type": owner_type,
            "owner_id": owner_id,
            "title": title,
            "trigger_keywords": keywords or ["dragon", "northern gate"],
            "content_text": content,
            "priority": priority,
            "token_budget": token_budget,
            "metadata": {"test": "world01"},
        },
    )
    return apply_pending(client, proposal, result_key="worldbook_entry")


def build_worldbook_context(
    settings: Settings,
    *,
    conversation_id: str,
    model_id: str,
    space_id: str,
    query: str,
    object_id: str | None = None,
    project_id: str | None = None,
):
    return ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id=f"world01-build:{query}",
            conversation_id=conversation_id,
            branch_id=None,
            model_instance_id=model_id,
            space_id=space_id,
            object_id=object_id,
            requested_sources=("system_identity", "messages", "worldbook"),
            required_sources=("system_identity", "worldbook"),
            metadata={"worldbook_query": query, "project_id": project_id},
        )
    )


def test_world01_migration_is_latest_and_reversible(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert {"worldbook_entries", "worldbook_versions"} <= tables

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == LATEST
    assert runner.status()["current_version"] == PREVIOUS
    assert runner.upgrade() == [LATEST]


def test_room_entry_is_a_formal_write_and_root_has_no_implicit_worldbook_owner(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    room = create_room(client, "Worldbook Room")
    entry = create_entry(client, owner_type="room", owner_id=room["id"])
    assert entry["owner_type"] == "room"
    assert entry["active_version"]["version_number"] == 1
    assert len(entry["active_version"]["content_hash"]) == 64

    invalid_root = client.post(
        "/api/worldbook/entries",
        headers={"X-Idempotency-Key": "world01-invalid-root-owner"},
        json={
            "owner_type": "room",
            "owner_id": "space-root",
            "title": "Root must not inherit",
            "trigger_keywords": ["root"],
            "content_text": "This must be rejected.",
        },
    )
    assert invalid_root.status_code == 400
    assert invalid_root.json()["error"]["code"] == "PTA-WORLDBOOK-OWNER-1001"

    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="root")
    model = create_core(settings)
    result = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        space_id=room["id"],  # caller-supplied spoof must not cross the persisted conversation owner
        query="dragon northern gate",
    )
    assert not [item for item in result.items_included if item["source_type"] == "worldbook"]


def test_deterministic_preview_and_ctx_freeze_entry_version_keywords_and_tokens(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    room = create_room(client, "Trigger Room")
    entry = create_entry(client, owner_type="room", owner_id=room["id"])
    preview = client.post(
        "/api/worldbook/preview",
        json={"owner_type": "room", "owner_id": room["id"], "query": "A DRAGON waits at the northern gate."},
    )
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["deterministic"] is True
    assert payload["matching_rule"] == "unicode_casefold_substring"
    assert payload["matched_count"] == 1
    assert payload["matched_entries"][0]["entry_id"] == entry["id"]
    assert payload["matched_entries"][0]["triggered_keywords"] == ["dragon", "northern gate"]

    model = create_core(settings, upstream="world01-ctx")
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="worldbook ctx")
    result = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        space_id=room["id"],
        query="A DRAGON waits at the northern gate.",
    )
    items = [item for item in result.items_included if item["source_type"] == "worldbook"]
    assert len(items) == 1
    item = items[0]
    assert item["source_id"] == entry["id"]
    assert item["source_version_id"] == entry["active_version"]["id"]
    assert item["metadata"]["version_number"] == 1
    assert item["metadata"]["triggered_keywords"] == ["dragon", "northern gate"]
    assert item["metadata"]["token_count"] == item["token_estimate"]
    assert result.context_badge_summary["worldbook_count"] == 1
    assert result.context_badge_summary["worldbook_used"] is True

    public_record = ContextBuilderService(settings).get_record(result.record_id)
    persisted = [item for item in public_record["items"] if item["source_type"] == "worldbook"]
    assert len(persisted) == 1
    assert persisted[0]["metadata"]["content_hash"] == entry["active_version"]["content_hash"]


def test_versions_are_immutable_and_disable_removes_future_context_without_rewriting_old_ctx(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    room = create_room(client, "Version Room")
    entry = create_entry(client, owner_type="room", owner_id=room["id"], keywords=["ember"])
    model = create_core(settings, upstream="world01-version")
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="versions")

    before = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        space_id=room["id"],
        query="ember",
    )
    old_item = next(item for item in before.items_included if item["source_type"] == "worldbook")

    version_proposal = client.post(
        f"/api/worldbook/entries/{entry['id']}/versions",
        headers={"X-Idempotency-Key": "world01-add-v2"},
        json={
            "title": "Dragon law revised",
            "trigger_keywords": ["ember", "ash"],
            "content_text": "The ember gate opens only at dawn.",
            "priority": 250,
            "token_budget": 256,
            "metadata": {"revision": 2},
        },
    )
    updated = apply_pending(client, version_proposal, result_key="worldbook_entry")
    assert updated["active_version"]["version_number"] == 2
    assert updated["active_version"]["id"] != old_item["source_version_id"]

    versions = client.get(f"/api/worldbook/entries/{entry['id']}/versions")
    assert versions.status_code == 200, versions.text
    rows = versions.json()["worldbook_versions"]
    assert [row["version_number"] for row in rows] == [2, 1]
    assert rows[1]["id"] == old_item["source_version_id"]

    disable_proposal = client.post(
        f"/api/worldbook/entries/{entry['id']}/enabled",
        headers={"X-Idempotency-Key": "world01-disable"},
        json={"enabled": False},
    )
    disabled = apply_pending(client, disable_proposal, result_key="worldbook_entry")
    assert disabled["enabled"] is False

    after = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        space_id=room["id"],
        query="ember ash",
    )
    assert not [item for item in after.items_included if item["source_type"] == "worldbook"]

    frozen = ContextBuilderService(settings).get_internal_record(before.record_id)
    frozen_item = next(item for item in frozen["items"] if item["source_type"] == "worldbook")
    assert frozen_item["source_version_id"] == old_item["source_version_id"]
    assert "Dragons cannot cross" in frozen_item["content_snapshot"]


def test_entry_token_budget_truncates_deterministically_and_records_the_fact(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    room = create_room(client, "Budget Room")
    create_entry(
        client,
        owner_type="room",
        owner_id=room["id"],
        keywords=["budget"],
        content="X" * 5000,
        token_budget=32,
        idem="world01-budget-entry",
    )
    model = create_core(settings, upstream="world01-budget")
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="budget")
    result = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        space_id=room["id"],
        query="budget",
    )
    item = next(item for item in result.items_included if item["source_type"] == "worldbook")
    assert item["token_estimate"] <= 32
    assert len(item["content_snapshot"]) <= 128
    assert item["metadata"]["content_truncated_to_entry_budget"] is True
    assert item["metadata"]["token_budget"] == 32


def test_room_and_object_rules_resolve_only_inside_persisted_conversation_boundary(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    room_a = create_room(client, "Scope Room A")
    room_b = create_room(client, "Scope Room B")
    object_a = create_space(client, parent_id=room_a["id"], space_type="world", name="World A")
    object_b = create_space(client, parent_id=room_b["id"], space_type="world", name="World B")
    room_entry = create_entry(
        client,
        owner_type="room",
        owner_id=room_a["id"],
        keywords=["scopeword"],
        title="Room A rule",
        idem="world01-room-a-entry",
    )
    object_entry = create_entry(
        client,
        owner_type="object",
        owner_id=object_a["id"],
        keywords=["scopeword"],
        title="Object A rule",
        idem="world01-object-a-entry",
    )
    create_entry(
        client,
        owner_type="object",
        owner_id=object_b["id"],
        keywords=["scopeword"],
        title="Object B forbidden",
        idem="world01-object-b-entry",
    )

    external = create_external(settings, room_id=room_a["id"])
    conversation = ConversationService(settings).create_conversation(space_id=room_a["id"], title="scope")
    with pytest.raises(AppError) as denied:
        build_worldbook_context(
            settings,
            conversation_id=str(conversation["id"]),
            model_id=str(external["id"]),
            space_id=room_b["id"],  # external-model scope rejects a spoofed owner Space
            object_id=object_a["id"],
            query="scopeword",
        )
    assert denied.value.code == "PTA-CONTEXT-0403"

    result = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(external["id"]),
        space_id=room_a["id"],
        object_id=object_a["id"],
        query="scopeword",
    )
    ids = {item["source_id"] for item in result.items_included if item["source_type"] == "worldbook"}
    assert ids == {room_entry["id"], object_entry["id"]}
    status = next(item for item in result.source_statuses if item["source_type"] == "worldbook")
    assert status["allowed"] is True
    assert status["status"] == "resolved"

    crossed = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(external["id"]),
        space_id=room_a["id"],
        object_id=object_b["id"],
        query="scopeword",
    )
    cross_ids = {item["source_id"] for item in crossed.items_included if item["source_type"] == "worldbook"}
    assert cross_ids == {room_entry["id"]}


def test_project_worldbook_requires_conversation_link_and_freezes_project_owner(tmp_path: Path) -> None:
    settings, client = make_client(tmp_path)
    room = create_room(client, "Project Room")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.projects is not None
        project = uow.projects.create(name="World Project", default_space_id=room["id"])
        uow.commit()
    entry = create_entry(
        client,
        owner_type="project",
        owner_id=project["id"],
        keywords=["projectlore"],
        title="Project lore",
        idem="world01-project-entry",
    )
    model = create_core(settings, upstream="world01-project")
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="project")

    without_link = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        space_id=room["id"],
        query="projectlore",
        project_id=str(project["id"]),
    )
    assert not [item for item in without_link.items_included if item["source_type"] == "worldbook"]

    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.project_conversation_links is not None
        uow.project_conversation_links.link(project_id=str(project["id"]), conversation_id=str(conversation["id"]))
        uow.commit()
    linked = build_worldbook_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        space_id=room["id"],
        query="projectlore",
        project_id=str(project["id"]),
    )
    item = next(item for item in linked.items_included if item["source_type"] == "worldbook")
    assert item["source_id"] == entry["id"]
    assert item["metadata"]["owner_type"] == "project"
    assert item["metadata"]["owner_id"] == project["id"]
