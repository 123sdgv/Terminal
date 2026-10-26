from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path / "data", cli_runtime_kind="fake")
    DatabaseService(settings).upgrade()
    return settings


def create_core_model(settings: Settings, *, binding: str = "gpt") -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=f"{binding}-m35",
        user_display_name=f"{binding} M35",
        system_identity_type="core_ai",
        core_ai_binding=binding,
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def create_external_model(settings: Settings, *, space_id: str) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="external-m35",
        user_display_name="external M35",
        system_identity_type="room_external_model",
        core_ai_binding=None,
        runtime_role="creative_assistant",
        owner_scope_type="app_room_scoped",
        owner_space_id=space_id,
        allowed_tools=["cli_tool_results"],
    )


def create_root_fixture(tmp_path: Path) -> tuple[Settings, TestClient, dict, dict, Path]:
    settings = make_settings(tmp_path)
    model = create_core_model(settings)
    conversation = ConversationService(settings).create_conversation(
        space_id="space-core-gpt-mainline",
        title="M35 root",
    )
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]),
        role="user",
        content="Inspect the selected project only.",
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello\n", encoding="utf-8")
    return settings, TestClient(create_app(settings)), model, conversation, workspace



def apply_pending(client: TestClient, response, *, result_key: str) -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def enable_trusted_cli(client: TestClient, *, space_id: str, turn_id: str) -> None:
    proposal = client.post(
        f"/api/capabilities/spaces/{space_id}/bindings",
        headers={"X-Idempotency-Key": f"m35-trusted:{space_id}:{turn_id}"},
        json={"capability_key": "cli_runtime", "binding_policy": {"source": "m35-test"}},
    )
    apply_pending(client, proposal, result_key="binding")
    selected = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": space_id, "capability_keys": ["cli_runtime"]},
    )
    assert selected.status_code == 200, selected.text

def create_task(client: TestClient, model: dict, conversation: dict, workspace: Path, **overrides) -> dict:
    payload = {
        "conversation_id": conversation["id"],
        "model_instance_id": model["id"],
        "task_summary": "Inspect the selected project only.",
        "action": "describe",
        "workspace_root": str(workspace),
        "user_confirmed_workspace": True,
        "runtime_kind": "fake",
    }
    payload.update(overrides)
    response = client.post("/api/cli-orchestrator/tasks", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_m35_migration_and_overview(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        close_quietly(connection)
    assert "cli_orchestrator_tasks" in tables
    client = TestClient(create_app(settings))
    overview = client.get("/api/cli-orchestrator/overview")
    assert overview.status_code == 200
    assert overview.json()["runtime_receives_context_content"] is False
    assert overview.json()["result_enters_context_automatically"] is False


def test_root_chat_requires_explicit_workspace_confirmation(tmp_path: Path) -> None:
    _, client, model, conversation, workspace = create_root_fixture(tmp_path)
    response = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Read the workspace.",
            "action": "describe",
            "workspace_root": str(workspace),
            "runtime_kind": "fake",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-M35-ROOT-WORKSPACE-0403"


def test_external_model_cannot_create_cli_orchestrator_task(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.spaces is not None
        room_id = uow.spaces.create(
            parent_id="space-app-room-area",
            space_type="app_room",
            app_type="m35-test-room",
            name="M35 Room",
            metadata={"cli_workspace_root": str((tmp_path / "room-workspace").resolve())},
        )
        uow.commit()
    workspace = tmp_path / "room-workspace"
    workspace.mkdir()
    model = create_external_model(settings, space_id=room_id)
    conversation = ConversationService(settings).create_conversation(space_id=room_id, title="external")
    ConversationService(settings).add_message(conversation_id=str(conversation["id"]), role="user", content="hello")
    client = TestClient(create_app(settings))
    response = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Inspect.",
            "action": "describe",
            "workspace_root": str(workspace),
            "runtime_kind": "fake",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-M35-IDENTITY-0403"


def test_room_workspace_is_fixed_by_room_binding(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    workspace = tmp_path / "room-workspace"
    workspace.mkdir()
    other = tmp_path / "other-workspace"
    other.mkdir()
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.spaces is not None
        room_id = uow.spaces.create(
            parent_id="space-app-room-area",
            space_type="app_room",
            app_type="m35-room",
            name="M35 bound room",
            metadata={"cli_workspace_root": str(workspace.resolve())},
        )
        uow.commit()
    model = create_core_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id=room_id, title="room")
    ConversationService(settings).add_message(conversation_id=str(conversation["id"]), role="user", content="room task")
    client = TestClient(create_app(settings))

    denied = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Inspect other.",
            "action": "describe",
            "workspace_root": str(other),
            "runtime_kind": "fake",
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "PTA-M35-ROOM-WORKSPACE-0403"

    allowed = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Inspect room.",
            "action": "describe",
            "workspace_root": str(workspace),
            "runtime_kind": "fake",
        },
    )
    assert allowed.status_code == 200, allowed.text
    task = allowed.json()["cli_orchestrator_task"]
    assert task["scope_type"] == "room"
    assert task["workspace_binding_source"] == "room_binding"


def test_project_scope_requires_conversation_link_and_project_workspace(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    workspace = tmp_path / "project-workspace"
    workspace.mkdir()
    model = create_core_model(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="project")
    ConversationService(settings).add_message(conversation_id=str(conversation["id"]), role="user", content="project task")
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.projects is not None
        assert uow.project_conversation_links is not None
        project = uow.projects.create(
            name="M35 Project",
            default_space_id="space-app-room-area",
            tool_settings={"cli_workspace_root": str(workspace.resolve())},
        )
        uow.project_conversation_links.link(
            project_id=str(project["id"]),
            conversation_id=str(conversation["id"]),
        )
        uow.commit()
    client = TestClient(create_app(settings))
    response = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "project_id": project["id"],
            "task_summary": "Inspect project.",
            "action": "list_workspace",
            "workspace_root": str(workspace),
            "runtime_kind": "fake",
        },
    )
    assert response.status_code == 200, response.text
    task = response.json()["cli_orchestrator_task"]
    assert task["scope_type"] == "project"
    assert task["project_id"] == project["id"]
    assert task["workspace_binding_source"] == "project_binding"


def test_cli_task_context_does_not_forward_messages_notebooks_or_workspace_path(tmp_path: Path) -> None:
    settings, client, model, conversation, workspace = create_root_fixture(tmp_path)
    turn_id = "m35-context-content-turn"
    enable_trusted_cli(client, space_id="space-core-gpt-mainline", turn_id=turn_id)
    result = create_task(client, model, conversation, workspace, turn_id=turn_id)
    task = result["cli_orchestrator_task"]
    runtime = result["cli_runtime"]
    assert task["status"] == "completed"
    assert task["result_context_status"] == "available"
    assert runtime["cli_run"]["metadata"]["context_content_forwarded"] is False
    session = client.get(f"/api/cli/sessions/{task['cli_session_id']}").json()["cli_session"]
    assert session["metadata"]["context_content_forwarded"] is False
    metadata_text = str(session["metadata"])
    assert "Inspect the selected project only." not in metadata_text
    assert "private_notebook" not in metadata_text


def test_private_notebook_and_prior_tool_results_are_rejected_for_cli_task_preparation(tmp_path: Path) -> None:
    _, client, model, conversation, workspace = create_root_fixture(tmp_path)
    response = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Inspect.",
            "action": "describe",
            "workspace_root": str(workspace),
            "user_confirmed_workspace": True,
            "runtime_kind": "fake",
            "requested_sources": ["system_identity", "messages", "private_notebook", "cli_tool_results"],
            "required_sources": ["system_identity", "messages"],
        },
    )
    assert response.status_code == 403
    error = response.json()["error"]
    assert error["code"] == "PTA-M35-CONTEXT-0403"
    assert set(error["details"]["denied_sources"]) == {"cli_tool_results", "private_notebook"}


def test_cli_result_is_not_in_context_until_explicit_grant(tmp_path: Path) -> None:
    settings, client, model, conversation, workspace = create_root_fixture(tmp_path)
    turn_id = "m35-context-grant-turn"
    enable_trusted_cli(client, space_id="space-core-gpt-mainline", turn_id=turn_id)
    created = create_task(client, model, conversation, workspace, turn_id=turn_id)
    task_id = created["cli_orchestrator_task"]["id"]

    before = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m35-before-grant",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-core-gpt-mainline",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "cli_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"cli_orchestrator_task_ids": [task_id]},
        )
    )
    assert not any(item["source_type"] == "cli_tool_results" for item in before.items_included)

    no_selection = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m35-no-task-selection",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-core-gpt-mainline",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "cli_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={},
        )
    )
    assert not any(item["source_type"] == "cli_tool_results" for item in no_selection.items_included)

    grant = client.post(
        f"/api/cli-orchestrator/tasks/{task_id}/result-context/grant",
        json={"actor_id": "user-m35", "confirm": True},
    )
    assert grant.status_code == 200, grant.text
    assert grant.json()["cli_orchestrator_task"]["result_context_status"] == "granted"

    after = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m35-after-grant",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-core-gpt-mainline",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "cli_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"cli_orchestrator_task_ids": [task_id]},
        )
    )
    cli_items = [item for item in after.items_included if item["source_type"] == "cli_tool_results"]
    assert len(cli_items) == 1
    assert "frozen result from a succeeded, explicitly selected CLI Runtime" in cli_items[0]["content_snapshot"]
    assert cli_items[0]["metadata"]["permission_grant"] is False
    assert after.context_badge_summary["cli_tool_result_count"] == 1


def test_cli_result_cannot_cross_conversation_or_core_ai_identity(tmp_path: Path) -> None:
    settings, client, model, conversation, workspace = create_root_fixture(tmp_path)
    turn_id = "m35-cross-boundary-turn"
    enable_trusted_cli(client, space_id="space-core-gpt-mainline", turn_id=turn_id)
    created = create_task(client, model, conversation, workspace, turn_id=turn_id)
    task_id = created["cli_orchestrator_task"]["id"]
    grant = client.post(
        f"/api/cli-orchestrator/tasks/{task_id}/result-context/grant",
        json={"actor_id": "user", "confirm": True},
    )
    assert grant.status_code == 200

    other_conversation = ConversationService(settings).create_conversation(
        space_id="space-core-gpt-mainline",
        title="other conversation",
    )
    ConversationService(settings).add_message(
        conversation_id=str(other_conversation["id"]), role="user", content="other"
    )
    other_context = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m35-cross-conversation",
            conversation_id=str(other_conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-core-gpt-mainline",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "cli_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"cli_orchestrator_task_ids": [task_id]},
        )
    )
    assert not any(item["source_type"] == "cli_tool_results" for item in other_context.items_included)

    claude = create_core_model(settings, binding="claude")
    wrong_core = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m35-cross-core",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(claude["id"]),
            space_id="space-core-gpt-mainline",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "cli_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"cli_orchestrator_task_ids": [task_id]},
        )
    )
    assert not any(item["source_type"] == "cli_tool_results" for item in wrong_core.items_included)


def test_long_running_task_can_be_cancelled_and_never_becomes_context_available(tmp_path: Path) -> None:
    _, client, model, conversation, workspace = create_root_fixture(tmp_path)
    created = create_task(
        client,
        model,
        conversation,
        workspace,
        task_summary="Wait for cancellation.",
        action="long_running",
    )
    task = created["cli_orchestrator_task"]
    assert task["status"] == "running"
    cancelled = client.post(f"/api/cli-orchestrator/tasks/{task['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    cancelled_task = cancelled.json()["cli_orchestrator_task"]
    assert cancelled_task["status"] == "cancelled"
    assert cancelled_task["result_context_status"] == "blocked"


def test_patch_proposal_remains_under_m34_pending_change_boundary(tmp_path: Path) -> None:
    _, client, model, conversation, workspace = create_root_fixture(tmp_path)
    created = create_task(
        client,
        model,
        conversation,
        workspace,
        task_summary="Propose a patch only.",
        action="propose_patch",
        relative_path="calculator.py",
        unified_diff="--- a/calculator.py\n+++ b/calculator.py\n@@ -1 +1 @@\n-return a - b\n+return a + b\n",
    )
    task = created["cli_orchestrator_task"]
    assert task["status"] == "awaiting_confirmation"
    assert task["change_set_id"] is None

    confirmed = client.post(
        f"/api/cli-orchestrator/tasks/{task['id']}/confirm",
        json={"actor_id": "user-m35"},
    )
    assert confirmed.status_code == 200, confirmed.text
    task = confirmed.json()["cli_orchestrator_task"]
    runtime = confirmed.json()["cli_runtime"]
    assert task["status"] == "completed"
    assert task["change_set_id"] is not None
    assert runtime["cli_change_set"]["pending_change_id"] is not None
    assert runtime["cli_change_set"]["formal_target_modified"] is False
