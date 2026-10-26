from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.runtime_registry import CliRuntimeRegistry, GLOBAL_CLI_RUNTIME_REGISTRY
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.services.cli_doctor_service import CliDoctorService
from private_ai_terminal.services.cli_run_service import CliRunService
from private_ai_terminal.services.cli_startup_reconciliation_service import (
    CliStartupReconciliationService,
)
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "data_dir": tmp_path / "data",
        "cli_runtime_kind": "fake",
        "local_session_secret": "cli-final01-local-session-secret-material",
    }
    values.update(overrides)
    settings = Settings(**values)
    DatabaseService(settings).upgrade()
    return settings


def create_root_fixture(tmp_path: Path, **overrides: object) -> tuple[Settings, TestClient, dict, dict, Path]:
    settings = make_settings(tmp_path, **overrides)
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-cli-final01",
        user_display_name="GPT CLI FINAL01",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )
    conversation = ConversationService(settings).create_conversation(
        space_id="space-core-gpt-mainline",
        title="CLI FINAL01",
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


def capture_reflection(client: TestClient) -> dict:
    payload = {
        "title": "Read-file path lesson",
        "lesson": "Inspect the exact requested file before proposing any change.",
        "symptom": "A read_file action used the wrong relative path.",
        "root_cause": "The path was not checked against the selected workspace.",
        "correction": "Use the validated relative path from the selected workspace.",
        "prevention": "Keep the structured read_file action bound to hello.txt.",
        "scope": {
            "space_id": "space-core-gpt-mainline",
            "tool_name": "terminal_cli_engine",
            "path_globs": ["hello.txt"],
        },
        "triggers": [{"kind": "literal", "field": "command", "value": "read_file"}],
        "source_signal": "review",
        "confidence": 0.9,
        "weight": 5,
        "evidence": {"review": "cli-final01"},
    }
    captured = client.post("/api/reflections/candidates", json=payload)
    assert captured.status_code == 200, captured.text
    return captured.json()["reflection_lesson"]


def approve_reflection(client: TestClient) -> dict:
    lesson = capture_reflection(client)
    proposal = client.post(f"/api/reflections/lessons/{lesson['id']}/propose-approve")
    assert proposal.status_code == 200, proposal.text
    pending_id = proposal.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]["reflection_lesson"]


def test_cli_final01_doctor_is_static_and_non_authoritative(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    before = []
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.cli_runtime_readiness is not None
        before = uow.cli_runtime_readiness.list()
        uow.commit()

    report = CliDoctorService(settings).inspect()["cli_doctor"]
    assert report["contract"] == "v42-cli-doctor-v1"
    assert report["authority_grant"] is False
    assert report["formal_write_performed"] is False
    assert report["status"] == "ready"

    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.cli_runtime_readiness is not None
        after = uow.cli_runtime_readiness.list()
        uow.commit()
    assert after == before


def test_cli_final01_active_doctor_probe_does_not_persist_attestation(tmp_path: Path) -> None:
    command = json.dumps([sys.executable, "-c", "raise SystemExit(0)"])
    settings = make_settings(
        tmp_path,
        cli_sidecar_command=command,
        cli_allow_real_sidecar=True,
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    response = client.post(
        "/api/cli/doctor/check",
        json={"workspace_root": str(workspace), "execute_protocol_probe": False},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["authority_grant"] is False
    assert body["formal_write_performed"] is False
    assert body["cli_runtime_readiness"]["id"] is None
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.cli_runtime_readiness is not None
        assert uow.cli_runtime_readiness.list() == []
        uow.commit()


def test_cli_final01_startup_reconciliation_fails_orphaned_runtime_records(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    service = CliRunService(settings)
    session = service.create_session(
        workspace_root=str(workspace),
        request_id="cli-final01-session",
    )["cli_session"]
    run = service.start_run(
        session_id=str(session["id"]),
        task="Stay active until cancelled.",
        mode="long_running",
        request_id="cli-final01-run",
    )["cli_run"]
    assert run["status"] == "running"
    GLOBAL_CLI_RUNTIME_REGISTRY.drop(
        database_path=settings.database_path,
        session_id=str(session["id"]),
    )

    report = CliStartupReconciliationService(settings).reconcile()
    assert report["session_count"] == 1
    assert report["run_count"] == 1
    assert report["authority_grant"] is False

    bundle = service.get_session(str(session["id"]))
    assert bundle["cli_session"]["status"] == "failed"
    assert bundle["cli_session"]["metadata"]["startup_reconciled"] is True
    persisted = service.get_run(str(run["id"]), sync_live=False)["cli_run"]
    assert persisted["status"] == "failed"
    assert persisted["error_code"] == "PTA-CLI-RECOVERY-1001"

    again = CliStartupReconciliationService(settings).reconcile()
    assert again["session_count"] == 0
    assert again["run_count"] == 0


def test_cli_final01_startup_reconciliation_fails_linked_orchestrator_task(tmp_path: Path) -> None:
    settings, client, model, conversation, workspace = create_root_fixture(tmp_path)
    created = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Wait until startup recovery closes this task.",
            "action": "long_running",
            "workspace_root": str(workspace),
            "user_confirmed_workspace": True,
            "runtime_kind": "fake",
        },
    )
    assert created.status_code == 200, created.text
    task = created.json()["cli_orchestrator_task"]
    assert task["status"] == "running"
    GLOBAL_CLI_RUNTIME_REGISTRY.drop(
        database_path=settings.database_path,
        session_id=str(task["cli_session_id"]),
    )

    report = CliStartupReconciliationService(settings).reconcile()
    assert report["session_count"] == 1
    assert report["run_count"] == 1
    assert report["task_count"] == 1
    persisted = client.get(f"/api/cli-orchestrator/tasks/{task['id']}")
    assert persisted.status_code == 200, persisted.text
    recovered = persisted.json()["cli_orchestrator_task"]
    assert recovered["status"] == "failed"
    assert recovered["metadata"]["startup_reconciled"] is True
    assert recovered["metadata"]["recovery_code"] == "PTA-CLI-RECOVERY-1001"


def test_cli_final01_missing_live_handle_exposes_recovery_contract(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    client = TestClient(create_app(settings))
    session_response = client.post("/api/cli/sessions", json={"workspace_root": str(workspace)})
    assert session_response.status_code == 200, session_response.text
    session = session_response.json()["cli_session"]
    GLOBAL_CLI_RUNTIME_REGISTRY.drop(
        database_path=settings.database_path,
        session_id=str(session["id"]),
    )
    response = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={"task": "Inspect.", "mode": "read_only"},
    )
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "PTA-CLI-RUNTIME-1002"
    assert error["recovery"]["recoverable"] is True
    assert error["recovery"]["retry_allowed"] is False
    assert error["recovery"]["next_endpoint"] == "/api/cli/doctor"
    assert error["recovery"]["authority_grant"] is False


def test_cli_final01_inactive_session_points_to_new_session_without_retry(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    client = TestClient(create_app(settings))
    created = client.post("/api/cli/sessions", json={"workspace_root": str(workspace)})
    assert created.status_code == 200, created.text
    session_id = created.json()["cli_session"]["id"]
    assert client.post(f"/api/cli/sessions/{session_id}/end").status_code == 200
    response = client.post(
        f"/api/cli/sessions/{session_id}/runs",
        json={"task": "Inspect.", "mode": "read_only"},
    )
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "PTA-CLI-SESSION-1001"
    assert error["recovery"]["retry_allowed"] is False
    assert error["recovery"]["next_endpoint"] == "/api/cli/sessions"
    assert error["recovery"]["next_method"] == "POST"


def test_cli_final01_readiness_errors_expose_non_authoritative_recovery(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, cli_runtime_kind="acp_sidecar")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    client = TestClient(create_app(settings))
    disabled = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert disabled.status_code == 403
    recovery = disabled.json()["error"]["recovery"]
    assert recovery["recoverable"] is True
    assert recovery["retry_allowed"] is False
    assert recovery["authority_grant"] is False
    assert recovery["next_endpoint"] == "/api/cli/doctor"


def test_cli_final01_missing_production_attestation_points_to_readiness(tmp_path: Path) -> None:
    command = json.dumps([sys.executable, "-c", "raise SystemExit(0)"])
    settings = make_settings(
        tmp_path,
        app_env="production",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_sidecar_production_enabled=True,
        cli_sidecar_command=command,
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    client = TestClient(create_app(settings))
    assert client.get("/").status_code == 200
    response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert response.status_code == 428, response.text
    error = response.json()["error"]
    assert error["code"] == "PTA-CLI-READINESS-0428"
    assert error["recovery"]["next_endpoint"] == "/api/cli/readiness/check"
    assert error["recovery"]["next_method"] == "POST"
    assert error["recovery"]["authority_grant"] is False


def test_cli_final01_reflection_preflight_is_approved_only_and_non_authoritative(tmp_path: Path) -> None:
    settings, client, model, conversation, workspace = create_root_fixture(tmp_path)
    approved = approve_reflection(client)
    response = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Read hello.txt using the selected workspace.",
            "action": "read_file",
            "workspace_root": str(workspace),
            "user_confirmed_workspace": True,
            "runtime_kind": "fake",
            "relative_path": "hello.txt",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    preflight = body["reflection_preflight"]
    assert preflight["matched_lesson_ids"] == [approved["id"]]
    assert preflight["approved_only"] is True
    assert preflight["deterministic"] is True
    assert preflight["permission_grant"] is False
    assert preflight["content_forwarded_to_runtime"] is False
    metadata = body["cli_orchestrator_task"]["metadata"]["reflection_preflight"]
    assert metadata["matched_lesson_ids"] == [approved["id"]]
    assert "matches" not in metadata
    session_id = body["cli_orchestrator_task"]["cli_session_id"]
    session = client.get(f"/api/cli/sessions/{session_id}").json()["cli_session"]
    manifest = session["capability_manifest"]
    assert manifest.get("permission_grant") is not True
    assert "workspace.read" in manifest["allowed_operations"]


def test_cli_final01_candidate_reflection_is_not_injected_into_preflight(tmp_path: Path) -> None:
    _, client, model, conversation, workspace = create_root_fixture(tmp_path)
    candidate = capture_reflection(client)
    assert candidate["lifecycle_status"] == "candidate"
    response = client.post(
        "/api/cli-orchestrator/tasks",
        json={
            "conversation_id": conversation["id"],
            "model_instance_id": model["id"],
            "task_summary": "Read hello.txt using the selected workspace.",
            "action": "read_file",
            "workspace_root": str(workspace),
            "user_confirmed_workspace": True,
            "runtime_kind": "fake",
            "relative_path": "hello.txt",
        },
    )
    assert response.status_code == 200, response.text
    preflight = response.json()["reflection_preflight"]
    assert preflight["matched_lesson_ids"] == []
    assert preflight["permission_grant"] is False


def test_cli_final01_lifespan_reconciles_and_removes_live_handles(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    app = create_app(settings)
    with TestClient(app) as client:
        assert app.state.cli_startup_report["status"] == "reconciled"
        created = client.post("/api/cli/sessions", json={"workspace_root": str(workspace)})
        assert created.status_code == 200, created.text
        assert GLOBAL_CLI_RUNTIME_REGISTRY.count(database_path=settings.database_path) == 1
    assert app.state.cli_shutdown_report == {"attempted": 1, "failed": 0, "remaining": 0}
    assert GLOBAL_CLI_RUNTIME_REGISTRY.count(database_path=settings.database_path) == 0


def test_cli_final01_registry_shutdown_continues_after_one_failure(tmp_path: Path) -> None:
    class DummyRuntime:
        def __init__(self, *, fail: bool) -> None:
            self.fail = fail
            self.stopped = False

        def shutdown(self) -> None:
            self.stopped = True
            if self.fail:
                raise RuntimeError("expected shutdown failure")

    registry = CliRuntimeRegistry()
    database = tmp_path / "runtime.db"
    database_key = str(database.resolve())
    first = DummyRuntime(fail=True)
    second = DummyRuntime(fail=False)
    registry._runtimes[(database_key, "first")] = first
    registry._runtimes[(database_key, "second")] = second

    report = registry.shutdown_all(database_path=database)
    assert report == {"attempted": 2, "failed": 1, "remaining": 0}
    assert first.stopped is True
    assert second.stopped is True


def test_cli_final01_launcher_contract_uses_project_venv_and_no_py_launcher() -> None:
    root = Path(__file__).resolve().parents[1]
    wrapper = (root / "start_backend.ps1").read_text(encoding="utf-8")
    assert ".venv\\Scripts\\python.exe" in wrapper
    assert "py -3" not in wrapper
    assert "private_ai_terminal.cli.launcher" in wrapper
    assert "--reload" not in wrapper
