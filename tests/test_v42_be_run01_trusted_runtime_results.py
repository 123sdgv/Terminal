from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService

CURRENT = "20260801_0039_v42_worldbook_contracts"
SKILL01 = "20260801_0038_v42_skill_contracts"
MEDIA01 = "20260731_0037_v42_trusted_media_provider"
MCP01 = "20260731_0036_v42_trusted_mcp_runner"
SEARCH01 = "20260731_0035_v42_trusted_search_provider"
EXEC01 = "20260731_0034_v42_cli_runtime_readiness"
RUN01 = "20260731_0033_v42_trusted_runtime_results"
BASELINE = "20260731_0032_v42_capability_context_results"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path / "data", cli_runtime_kind="fake")
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="run01-core",
        user_display_name="RUN01 Core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def apply_pending(client: TestClient, response, *, result_key: str) -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def mount_and_select(
    client: TestClient,
    *,
    space_id: str,
    capability_key: str,
    turn_id: str,
) -> None:
    proposal = client.post(
        f"/api/capabilities/spaces/{space_id}/bindings",
        headers={"X-Idempotency-Key": f"run01:{space_id}:{capability_key}"},
        json={"capability_key": capability_key, "binding_policy": {"source": "run01-test"}},
    )
    apply_pending(client, proposal, result_key="binding")
    selected = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": space_id, "capability_keys": [capability_key]},
    )
    assert selected.status_code == 200, selected.text


def test_run01_migration_links_runtime_rows_and_downgrades_cleanly(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == CURRENT
    connection = connect_sqlite(settings.database_path)
    try:
        sandbox_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(python_sandbox_jobs)").fetchall()
        }
        cli_columns = {row["name"] for row in connection.execute("PRAGMA table_info(cli_runs)").fetchall()}
        indexes = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    finally:
        close_quietly(connection)
    assert {"capability_invocation_id", "capability_context_result_id"} <= sandbox_columns
    assert {"capability_invocation_id", "capability_context_result_id"} <= cli_columns
    assert "python_sandbox_jobs_capability_invocation_uidx" in indexes
    assert "cli_runs_capability_result_uidx" in indexes

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == CURRENT
    assert runner.status()["current_version"] == SKILL01
    assert runner.downgrade_latest_for_restore_drill() == SKILL01
    assert runner.status()["current_version"] == MEDIA01
    assert runner.downgrade_latest_for_restore_drill() == MEDIA01
    assert runner.status()["current_version"] == MCP01
    assert runner.downgrade_latest_for_restore_drill() == MCP01
    assert runner.status()["current_version"] == SEARCH01
    assert runner.downgrade_latest_for_restore_drill() == SEARCH01
    assert runner.status()["current_version"] == EXEC01
    assert runner.downgrade_latest_for_restore_drill() == EXEC01
    assert runner.status()["current_version"] == RUN01
    assert runner.downgrade_latest_for_restore_drill() == RUN01
    assert runner.status()["current_version"] == BASELINE
    assert runner.upgrade() == [RUN01, EXEC01, SEARCH01, MCP01, MEDIA01, SKILL01, CURRENT]



def test_run01_overviews_expose_trusted_receipt_boundaries(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))

    sandbox = client.get("/api/python-sandbox/overview")
    assert sandbox.status_code == 200, sandbox.text
    sandbox_boundaries = sandbox.json()["m26_boundaries"]
    assert sandbox_boundaries["trusted_context_receipt"] == "run01_space_turn_model_bound"
    assert sandbox_boundaries["successful_result_auto_granted"] is False
    assert sandbox_boundaries["legacy_execution_context_eligible"] is False

    cli = client.get("/api/cli/overview")
    assert cli.status_code == 200, cli.text
    cli_boundaries = cli.json()["boundaries"]
    assert cli_boundaries["trusted_context_receipt"] == "run01_space_turn_model_bound"
    assert cli_boundaries["successful_result_auto_granted"] is False
    assert cli_boundaries["legacy_execution_context_eligible"] is False

    orchestrator = client.get("/api/cli-orchestrator/overview")
    assert orchestrator.status_code == 200, orchestrator.text
    assert orchestrator.json()["result_receipt"] == "run01_unified_capability_context_result"
    assert orchestrator.json()["legacy_execution_context_eligible"] is False

def test_trusted_python_sandbox_freezes_but_does_not_auto_grant_result(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="RUN01 sandbox")
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]), role="user", content="Use only the selected sandbox result."
    )
    turn_id = "run01-sandbox-turn"
    mount_and_select(client, space_id="space-root", capability_key="python_sandbox", turn_id=turn_id)

    created = client.post(
        "/api/python-sandbox/jobs",
        json={
            "conversation_id": conversation["id"],
            "title": "trusted sandbox",
            "script_text": "print('trusted sandbox stdout')\n",
        },
    )
    assert created.status_code == 200, created.text
    job_id = created.json()["python_sandbox_job"]["id"]
    executed = client.post(
        f"/api/python-sandbox/jobs/{job_id}/confirm-run",
        json={
            "space_id": "space-root",
            "turn_id": turn_id,
            "model_instance_id": model["id"],
        },
    )
    assert executed.status_code == 200, executed.text
    payload = executed.json()
    job = payload["python_sandbox_job"]
    invocation = payload["capability_invocation"]
    frozen = payload["capability_context_result"]
    assert payload["receipt_mode"] == "unified"
    assert job["status"] == "succeeded"
    assert job["capability_invocation_id"] == invocation["id"]
    assert job["capability_context_result_id"] == frozen["id"]
    assert invocation["status"] == "succeeded"
    assert frozen["capability_key"] == "python_sandbox"
    assert frozen["context_status"] == "available"
    assert frozen["metadata"]["runtime_result_auto_granted"] is False

    def build(*, sources: tuple[str, ...], metadata: dict, turn: str = turn_id):
        return ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id=f"run01-sandbox-build:{turn}:{','.join(sources)}",
                conversation_id=str(conversation["id"]),
                branch_id=None,
                model_instance_id=str(model["id"]),
                space_id="space-root",
                turn_id=turn,
                requested_sources=("system_identity", "messages", *sources),
                required_sources=("system_identity", "messages"),
                metadata=metadata,
            )
        )

    before = build(sources=("python_sandbox",), metadata={"python_sandbox_job_ids": [job_id]})
    assert not any(item["source_type"] == "python_sandbox" for item in before.items_included)
    no_selection = build(sources=("python_sandbox",), metadata={})
    assert not any(item["source_type"] == "python_sandbox" for item in no_selection.items_included)

    granted = client.post(f"/api/capabilities/results/{frozen['id']}/grant-context")
    assert granted.status_code == 200, granted.text
    alias = build(sources=("python_sandbox",), metadata={"python_sandbox_job_ids": [job_id]})
    alias_items = [item for item in alias.items_included if item["source_type"] == "python_sandbox"]
    assert len(alias_items) == 1
    assert "trusted sandbox stdout" in alias_items[0]["content_snapshot"]
    assert alias_items[0]["metadata"]["compatibility_alias_for"] == "tool_results"
    assert alias_items[0]["metadata"]["context_hash"] == frozen["context_hash"]

    generic = build(sources=("tool_results",), metadata={"capability_result_ids": [frozen["id"]]})
    generic_items = [item for item in generic.items_included if item["source_type"] == "tool_results"]
    assert len(generic_items) == 1
    assert generic_items[0]["metadata"]["capability_key"] == "python_sandbox"

    wrong_turn = build(
        sources=("python_sandbox",),
        metadata={"python_sandbox_job_ids": [job_id]},
        turn="run01-other-turn",
    )
    assert not any(item["source_type"] == "python_sandbox" for item in wrong_turn.items_included)


def test_legacy_python_sandbox_execution_remains_usable_but_untrusted_for_context(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="legacy sandbox")
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]), role="user", content="Legacy result must not enter context."
    )
    job = client.post(
        "/api/python-sandbox/jobs",
        json={
            "conversation_id": conversation["id"],
            "title": "legacy sandbox",
            "script_text": "print('legacy')\n",
        },
    ).json()["python_sandbox_job"]
    executed = client.post(f"/api/python-sandbox/jobs/{job['id']}/confirm-run")
    assert executed.status_code == 200, executed.text
    assert executed.json()["receipt_mode"] == "legacy_untrusted"
    assert executed.json()["capability_invocation"] is None
    assert executed.json()["capability_context_result"] is None

    built = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="run01-legacy-sandbox",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-root",
            turn_id="legacy-turn",
            requested_sources=("system_identity", "messages", "python_sandbox"),
            required_sources=("system_identity", "messages"),
            metadata={"python_sandbox_job_ids": [job["id"]]},
        )
    )
    assert not any(item["source_type"] == "python_sandbox" for item in built.items_included)


def test_trusted_cli_runtime_freezes_result_and_cancel_closes_receipt(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello\n", encoding="utf-8")
    turn_id = "run01-cli-turn"
    mount_and_select(client, space_id="space-root", capability_key="cli_runtime", turn_id=turn_id)

    session_response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "caller_space_id": "space-root", "runtime_kind": "fake"},
    )
    assert session_response.status_code == 200, session_response.text
    session_id = session_response.json()["cli_session"]["id"]
    completed = client.post(
        f"/api/cli/sessions/{session_id}/runs",
        json={
            "task": "Inspect the workspace without writing.",
            "mode": "read_only",
            "turn_id": turn_id,
            "model_instance_id": model["id"],
        },
    )
    assert completed.status_code == 200, completed.text
    run = completed.json()["cli_run"]
    assert run["status"] == "completed"
    assert run["capability_invocation_id"]
    assert run["capability_context_result_id"]
    result_id = run["capability_context_result_id"]
    result = client.get(f"/api/capabilities/results/{result_id}")
    assert result.status_code == 200, result.text
    frozen = result.json()["capability_context_result"]
    assert frozen["capability_key"] == "cli_runtime"
    assert frozen["context_status"] == "available"
    assert client.post(f"/api/capabilities/results/{result_id}/grant-context").status_code == 200

    long_turn = "run01-cli-cancel-turn"
    selected = client.put(
        f"/api/capabilities/turns/{long_turn}/selection",
        json={"space_id": "space-root", "capability_keys": ["cli_runtime"]},
    )
    assert selected.status_code == 200, selected.text
    running = client.post(
        f"/api/cli/sessions/{session_id}/runs",
        json={
            "task": "Wait for explicit cancellation.",
            "mode": "long_running",
            "turn_id": long_turn,
            "model_instance_id": model["id"],
        },
    )
    assert running.status_code == 200, running.text
    running_run = running.json()["cli_run"]
    assert running_run["status"] == "running"
    invocation_id = running_run["capability_invocation_id"]
    cancelled = client.post(f"/api/cli/runs/{running_run['id']}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    cancelled_run = cancelled.json()["cli_run"]
    assert cancelled_run["status"] == "cancelled"
    assert cancelled_run["capability_context_result_id"] is None
    invocations = client.get(
        "/api/capabilities/invocations", params={"space_id": "space-root", "turn_id": long_turn}
    ).json()["invocations"]
    invocation = next(item for item in invocations if item["id"] == invocation_id)
    assert invocation["status"] == "cancelled"


def test_m35_cli_compatibility_alias_uses_only_linked_unified_result(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(
        space_id="space-core-gpt-mainline", title="RUN01 M35"
    )
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]), role="user", content="Inspect the bounded workspace."
    )
    workspace = tmp_path / "m35-workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello\n", encoding="utf-8")
    turn_id = "run01-m35-turn"
    mount_and_select(
        client,
        space_id="space-core-gpt-mainline",
        capability_key="cli_runtime",
        turn_id=turn_id,
    )
    created = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "turn_id": turn_id,
            "task_summary": "Inspect only.",
            "action": "describe",
            "workspace_root": str(workspace),
            "user_confirmed_workspace": True,
            "runtime_kind": "fake",
        },
    )
    assert created.status_code == 200, created.text
    task = created.json()["cli_orchestrator_task"]
    run = created.json()["cli_runtime"]["cli_run"]
    assert task["status"] == "completed"
    assert task["result_context_status"] == "available"
    assert run["capability_context_result_id"]

    grant = client.post(
        f"/api/cli-orchestrator/tasks/{task['id']}/result-context/grant",
        json={"actor_id": "ignored-client-identity", "confirm": True},
    )
    assert grant.status_code == 200, grant.text
    assert grant.json()["cli_orchestrator_task"]["result_context_status"] == "granted"
    assert grant.json()["capability_context_result"]["context_status"] == "granted"

    built = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="run01-m35-context",
            conversation_id=str(conversation["id"]),
            branch_id=None,
            model_instance_id=str(model["id"]),
            space_id="space-core-gpt-mainline",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "cli_tool_results"),
            required_sources=("system_identity", "messages"),
            metadata={"cli_orchestrator_task_ids": [task["id"]]},
        )
    )
    items = [item for item in built.items_included if item["source_type"] == "cli_tool_results"]
    assert len(items) == 1
    assert items[0]["metadata"]["compatibility_alias_for"] == "tool_results"
    assert items[0]["metadata"]["capability_context_result_id"] == run["capability_context_result_id"]
    assert "CLI runtime result:" in items[0]["content_snapshot"]
