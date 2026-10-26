from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.policy_service import PolicyService
from private_ai_terminal.services.private_notebook_service import PrivateNotebookService
from private_ai_terminal.services.space_service import SpaceService

LATEST_M13 = "20260801_0039_v42_worldbook_contracts"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def create_core_model(settings: Settings, *, core: str, upstream: str | None = None, display: str | None = None) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="openrouter",
        api_base_url="https://openrouter.example/v1",
        api_key_ref="secret-ref",
        upstream_model_id=upstream or f"{core}-sonnet-4.5",
        user_display_name=display or f"{core} sonnet4.5",
        system_identity_type="core_ai",
        core_ai_binding=core,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def create_non_core_model(settings: Settings, *, identity_type: str, upstream: str, display: str) -> dict:
    role = "search_compressor" if identity_type == "compression_worker" else "creative_assistant"
    return ModelInstanceService(settings).create_model_instance(
        provider_name="openrouter",
        api_base_url="https://openrouter.example/v1",
        api_key_ref="secret-ref",
        upstream_model_id=upstream,
        user_display_name=display,
        system_identity_type=identity_type,
        core_ai_binding=None,
        runtime_role=role,
        owner_scope_type="tool_scoped" if identity_type == "compression_worker" else "app_room_scoped",
        owner_space_id=None if identity_type == "compression_worker" else "space-app-room-area",
        is_default_for_binding=False,
    )


def notebook_by_core(settings: Settings, core: str) -> dict:
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.private_notebooks is not None
        uow.private_notebooks.ensure_core_notebooks()
        notebook = uow.private_notebooks.get_notebook_by_core(core)
        uow.commit()
    assert notebook is not None
    return notebook


def page_by_type(settings: Settings, notebook_id: str, page_type: str) -> dict:
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.private_notebooks is not None
        pages = uow.private_notebooks.list_pages(notebook_id)
        uow.commit()
    return next(item for item in pages if item["page_type"] == page_type)


def test_m13_migration_creates_one_private_notebook_per_core_ai(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST_M13

    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        notebooks = connection.execute("SELECT core_ai_type, id, root_page_id FROM private_notebooks ORDER BY core_ai_type").fetchall()
        pages = connection.execute("SELECT core_ai_type, COUNT(*) AS page_count FROM private_notebooks n JOIN private_notebook_pages p ON p.notebook_id = n.id GROUP BY core_ai_type ORDER BY core_ai_type").fetchall()
    finally:
        close_quietly(connection)

    assert {
        "private_notebooks",
        "private_notebook_databases",
        "private_notebook_pages",
        "private_notebook_blocks",
        "private_notebook_decorations",
    }.issubset(tables)
    assert [row["core_ai_type"] for row in notebooks] == ["claude", "gemini", "gpt", "grok"]
    assert all(row["root_page_id"].endswith("-home") for row in notebooks)
    assert {row["page_count"] for row in pages} == {3}


def test_stage2_notebook_listing_repairs_only_missing_core_containers(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    connection = connect_sqlite(settings.database_path)
    try:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute("DELETE FROM private_notebook_decorations")
        connection.execute("DELETE FROM private_notebook_blocks")
        connection.execute("DELETE FROM private_notebook_pages")
        connection.execute("DELETE FROM private_notebook_databases")
        connection.execute("DELETE FROM private_notebooks")
        connection.commit()
    finally:
        close_quietly(connection)

    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.private_notebooks is not None
        uow.private_notebooks.ensure_core_notebooks()
        notebooks = uow.private_notebooks.list_notebooks()
        page_lists = [uow.private_notebooks.list_pages(str(item["id"])) for item in notebooks]
        uow.commit()

    assert [item["core_ai_type"] for item in notebooks] == ["gemini", "claude", "grok", "gpt"]
    assert all(item["root_page_id"] is None for item in notebooks)
    assert all(pages == [] for pages in page_lists)


def test_m13_identity_binding_not_names_decides_notebook_access(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PrivateNotebookService(settings)
    claude_core = create_core_model(
        settings,
        core="claude",
        upstream="claude-sonnet-4.5",
        display="claude sonnet4.5",
    )
    gpt_core = create_core_model(settings, core="gpt", upstream="gpt-5.5", display="gpt thinking")
    claude_haiku_external = create_non_core_model(
        settings,
        identity_type="room_external_model",
        upstream="claude-4.5-haiku",
        display="Claude 4.5 Haiku",
    )
    claude_haiku_compressor = create_non_core_model(
        settings,
        identity_type="compression_worker",
        upstream="claude-4.5-haiku",
        display="Claude 4.5 Haiku 总结整理",
    )

    claude_notebook = notebook_by_core(settings, "claude")
    gpt_notebook = notebook_by_core(settings, "gpt")

    assert service.get_notebook(
        notebook_id=claude_notebook["id"],
        actor_type="core_ai",
        model_instance_id=claude_core["id"],
    )["private_notebook"]["core_ai_type"] == "claude"

    with pytest.raises(AppError) as other_core_error:
        service.get_notebook(
            notebook_id=gpt_notebook["id"],
            actor_type="core_ai",
            model_instance_id=claude_core["id"],
        )
    assert other_core_error.value.code == "PTA-NOTEBOOK-0403"

    with pytest.raises(AppError):
        service.get_notebook(
            notebook_id=claude_notebook["id"],
            actor_type="core_ai",
            model_instance_id=gpt_core["id"],
        )
    with pytest.raises(AppError):
        service.get_notebook(
            notebook_id=claude_notebook["id"],
            actor_type="room_external_model",
            model_instance_id=claude_haiku_external["id"],
        )
    with pytest.raises(AppError):
        service.get_notebook(
            notebook_id=claude_notebook["id"],
            actor_type="compression_worker",
            model_instance_id=claude_haiku_compressor["id"],
        )


def test_m13_public_notebook_api_is_fail_closed_until_verified_grant_exists(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    claude_external = create_non_core_model(
        settings,
        identity_type="room_external_model",
        upstream="openrouter/claude-haiku-with-claude-in-name",
        display="Claude 核心整理员 但不是 core_ai",
    )
    claude_core = create_core_model(settings, core="claude")
    claude_notebook = notebook_by_core(settings, "claude")

    allowed = client.get(
        f"/api/private-notebooks/{claude_notebook['id']}",
        params={"actor_type": "core_ai", "model_instance_id": claude_core["id"]},
    )
    denied = client.get(
        f"/api/private-notebooks/{claude_notebook['id']}",
        params={"actor_type": "room_external_model", "model_instance_id": claude_external["id"]},
    )

    assert allowed.status_code == 403
    assert denied.status_code == 403
    assert allowed.json()["error"]["code"] == "PTA-NOTEBOOK-ACCESS-0403"
    assert denied.json()["error"]["code"] == "PTA-NOTEBOOK-ACCESS-0403"


def test_m13_green_decoration_auto_applies_and_logs_separately(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PrivateNotebookService(settings)
    gpt_model = create_core_model(settings, core="gpt")
    gpt_notebook = notebook_by_core(settings, "gpt")
    page = page_by_type(settings, gpt_notebook["id"], "home")

    result = service.update_page_decoration(
        page_id=page["id"],
        icon="🧭",
        actor_type="core_ai",
        model_instance_id=gpt_model["id"],
    )

    assert result["page"]["icon"] == "🧭"
    connection = connect_sqlite(settings.database_path)
    try:
        pending_count = connection.execute("SELECT COUNT(*) FROM pending_changes").fetchone()[0]
        decoration_logs = connection.execute(
            "SELECT log_type, action_type FROM logs WHERE log_type = 'notebook_decoration_edit'"
        ).fetchall()
    finally:
        close_quietly(connection)
    assert pending_count == 0
    assert any(row["action_type"] == "private_notebook.decoration.update" for row in decoration_logs)


def test_m13_important_page_delete_is_core_ai_autonomous_without_generic_pending(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PrivateNotebookService(settings)
    gpt_model = create_core_model(settings, core="gpt")
    gpt_notebook = notebook_by_core(settings, "gpt")
    home = page_by_type(settings, gpt_notebook["id"], "home")

    applied = service.delete_page_autonomously(
        page_id=home["id"],
        model_instance_id=gpt_model["id"],
        reason="M13 NB-01 autonomy test",
    )

    assert applied["page"]["status"] == "archived"
    connection = connect_sqlite(settings.database_path)
    try:
        pending_count = connection.execute("SELECT COUNT(*) FROM pending_changes").fetchone()[0]
    finally:
        close_quietly(connection)
    assert pending_count == 0

def test_m13_promote_to_public_core_creates_candidate_not_active(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PrivateNotebookService(settings)
    pending = PendingChangeService(settings)
    claude_model = create_core_model(settings, core="claude")
    claude_notebook = notebook_by_core(settings, "claude")
    table_page = page_by_type(settings, claude_notebook["id"], "table")

    proposal = service.propose_promote_to_public_core(
        page_id=table_page["id"],
        title="Notebook promoted candidate",
        summary="New candidate summary",
        content="New public candidate body",
        actor_type="core_ai",
        model_instance_id=claude_model["id"],
    )
    pending.confirm_change(pending_change_id=proposal["pending_change"]["id"])
    applied = pending.apply_change(pending_change_id=proposal["pending_change"]["id"])
    promoted_id = applied["pending_change"]["apply_result"]["promoted_memory_card_id"]
    card = MemoryService(settings).get_card(promoted_id)

    assert card["owner_scope"] == "public_core"
    assert card["status"] == "candidate"
    assert card["visibility"] == "public_core_shell"


def test_m13_context_builder_injects_only_own_notebook_summary_references(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core_model(settings, core="claude")
    room = SpaceService(settings).create_space(
        parent_id="space-app-room-area",
        space_type="app_room",
        name="M13 context room",
        default_memory_mode=3,
    )
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="M13 context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="Notebook 首页")

    skipped = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m13-notebook-skipped",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=model["id"],
            requested_sources=("system_identity", "messages", "private_notebook"),
            required_sources=("system_identity", "messages"),
            metadata={"memory_mode": 2},
        )
    )
    assert skipped.context_badge_summary["private_notebook_count"] == 0

    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m13-notebook-included",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=model["id"],
            requested_sources=("system_identity", "messages", "private_notebook"),
            required_sources=("system_identity", "messages"),
            metadata={"memory_mode": 3, "private_notebook_query": "首页"},
        )
    )
    notebook_items = [item for item in result.items_included if item["source_type"] == "private_notebook"]
    assert result.context_badge_summary["private_notebook_count"] == 1
    assert len(notebook_items) == 1
    metadata = notebook_items[0]["metadata"]
    assert metadata["owner_core_ai_type"] == "claude"
    assert metadata["send_granularity"] == "page_summary_with_block_references"
    assert metadata["full_notebook_sent"] is False
    assert metadata["full_page_content_sent"] is False

    connection = connect_sqlite(settings.database_path)
    try:
        rows = connection.execute(
            "SELECT source_type, source_id, metadata_json FROM context_build_record_items WHERE context_build_record_id = ? AND source_type = 'private_notebook'",
            (result.record_id,),
        ).fetchall()
    finally:
        close_quietly(connection)
    assert len(rows) == 1


def test_m13_context_builder_denies_external_notebook_source_even_if_name_contains_claude(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    external = create_non_core_model(
        settings,
        identity_type="room_external_model",
        upstream="claude-4.5-haiku",
        display="Claude 4.5 Haiku",
    )
    room = SpaceService(settings).create_space(
        parent_id="space-app-room-area",
        space_type="app_room",
        name="M13 external context room",
        default_memory_mode=3,
    )
    conversation = ConversationService(settings).create_conversation(space_id=room["id"], title="M13 external context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="Notebook 首页")

    with pytest.raises(AppError) as error:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m13-external-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=external["id"],
                requested_sources=("system_identity", "messages", "private_notebook"),
                required_sources=("system_identity", "messages"),
                metadata={"memory_mode": 3},
            )
        )
    assert error.value.code == "PTA-CONTEXT-0403"


def test_m13_policy_distinguishes_green_yellow_and_cross_core_red(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    policy = PolicyService(settings)

    own_read = policy.decide(
        resource_type="private_notebook",
        operation="private_notebook.read",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        metadata={"resource_core_ai_type": "gpt"},
    )
    cross_read = policy.decide(
        resource_type="private_notebook",
        operation="private_notebook.read",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        metadata={"resource_core_ai_type": "claude"},
    )
    decoration = policy.decide(
        resource_type="private_notebook",
        operation="private_notebook.decoration.update",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        metadata={"resource_core_ai_type": "gpt"},
    )
    delete_important = policy.decide(
        resource_type="private_notebook",
        operation="private_notebook.page.delete_important",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        metadata={"resource_core_ai_type": "gpt"},
    )

    assert own_read["decision"] == "allow"
    assert cross_read["decision"] == "deny"
    assert decoration["decision"] == "allow"
    assert decoration["risk_level"] == "green"
    assert delete_important["decision"] == "confirm"
    assert delete_important["risk_level"] == "yellow"
