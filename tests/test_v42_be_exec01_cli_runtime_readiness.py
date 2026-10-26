from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.services.cli_runtime_readiness_service import CliRuntimeReadinessService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.domain.errors import AppError

LATEST = "20260801_0039_v42_worldbook_contracts"
SKILL01 = "20260801_0038_v42_skill_contracts"
MEDIA01 = "20260731_0037_v42_trusted_media_provider"
MCP01 = "20260731_0036_v42_trusted_mcp_runner"
SEARCH01 = "20260731_0035_v42_trusted_search_provider"
EXEC01 = "20260731_0034_v42_cli_runtime_readiness"


def stable_test_python() -> str:
    """Return the project venv interpreter when Windows uses a Store alias."""

    project_root = Path(__file__).resolve().parents[1]
    override = os.environ.get("PTA_TEST_PYTHON_EXECUTABLE", "").strip()
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override))
    if os.name == "nt":
        candidates.extend(
            [
                project_root / ".venv" / "Scripts" / "python.exe",
                project_root / ".venv" / "Scripts" / "python3.exe",
            ]
        )
    else:
        candidates.extend(
            [
                project_root / ".venv" / "bin" / "python",
                project_root / ".venv" / "bin" / "python3",
            ]
        )
    candidates.append(Path(sys.executable))
    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate.resolve())
        except OSError:
            continue
    return sys.executable


def mock_command() -> str:
    mock = Path(__file__).resolve().parents[1] / "src" / "private_ai_terminal" / "cli" / "m33_engine_mock.py"
    return json.dumps([stable_test_python(), str(mock)])


def settings_for(
    tmp_path: Path,
    *,
    app_env: str = "test",
    production_enabled: bool = False,
    allow_explicit_in_production: bool = False,
    timeout: float = 5.0,
) -> Settings:
    settings = Settings(
        app_env=app_env,
        data_dir=tmp_path / "data",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_sidecar_production_enabled=production_enabled,
        cli_allow_explicit_sidecar_in_production=allow_explicit_in_production,
        cli_sidecar_command=mock_command(),
        cli_sidecar_timeout_seconds=timeout,
        cli_readiness_probe_timeout_seconds=timeout,
    )
    DatabaseService(settings).upgrade()
    return settings


def authenticate(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200


def wait_run(client: TestClient, run_id: str, *, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/cli/runs/{run_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["cli_run"]["status"] in {"completed", "cancelled", "failed"}:
            return last
        time.sleep(0.03)
    raise AssertionError(f"run did not finish: {last}")


def test_exec01_migration_is_latest_and_reversible(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {
            str(row["name"])
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        columns = {
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(cli_sessions)")
        }
    finally:
        connection.close()
    assert "cli_runtime_readiness_reports" in tables
    assert "readiness_report_id" in columns

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == LATEST
    assert runner.status()["current_version"] == SKILL01
    assert runner.upgrade() == [LATEST]


def test_exec01_protocol_probe_creates_redacted_hash_bound_report(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    report = CliRuntimeReadinessService(settings).evaluate(
        workspace,
        execute_protocol_probe=True,
    )["cli_runtime_readiness"]

    assert report["status"] == "ready"
    assert report["activation_allowed"] is True
    assert report["transport"] == "explicit_command"
    assert len(report["config_sha256"]) == 64
    assert len(report["launch_plan_sha256"]) == 64
    checks = {item["key"]: item for item in report["checks"]}
    assert checks["protocol.describe_probe"]["passed"] is True
    assert checks["protocol.describe_probe"]["detail"]["provider_mode"] == "external_orchestrator"
    assert checks["protocol.describe_probe"]["detail"]["direct_model_calls"] is False
    assert checks["protocol.describe_probe"]["detail"]["process_group_isolated"] is True
    serialized = json.dumps(report, ensure_ascii=False)
    assert str(Path(json.loads(settings.cli_sidecar_command)[1]).resolve()) not in serialized
    assert "API_KEY" not in serialized
    assert report["metadata"]["report_is_authority_grant"] is False


def test_exec01_nonproduction_session_binds_static_readiness_and_checkpoints(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert response.status_code == 200, response.text
    session = response.json()["cli_session"]
    assert session["readiness_report_id"]
    assert session["capability_manifest"]["runtime_readiness"]["report_id"] == session["readiness_report_id"]
    assert session["capability_manifest"]["runtime_readiness"]["authority_grant"] is False

    started = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={"task": "Describe readiness-bound runtime", "action": "describe"},
    )
    assert started.status_code == 200, started.text
    result = wait_run(client, started.json()["cli_run"]["id"])
    assert result["cli_run"]["status"] == "completed"
    checkpoints = [
        event for event in result["cli_events"] if event["event_type"] == "runtime.checkpoint"
    ]
    assert [item["payload"]["phase"] for item in checkpoints] == [
        "initialize_complete",
        "session_created",
    ]
    started_event = next(item for item in result["cli_events"] if item["event_type"] == "process.started")
    assert started_event["payload"]["process_group_isolated"] is True
    assert started_event["payload"]["cleanup_strategy"] == "process_tree_then_direct_process"


def test_exec01_production_requires_opt_in_and_fresh_passing_attestation(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    disabled = settings_for(
        tmp_path / "disabled",
        app_env="production",
        production_enabled=False,
        allow_explicit_in_production=True,
    )
    disabled_client = TestClient(create_app(disabled))
    authenticate(disabled_client)
    response = disabled_client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-CLI-PRODUCTION-0403"

    enabled = settings_for(
        tmp_path / "enabled",
        app_env="production",
        production_enabled=True,
        allow_explicit_in_production=True,
    )
    enabled_client = TestClient(create_app(enabled))
    authenticate(enabled_client)
    missing = enabled_client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert missing.status_code == 428
    assert missing.json()["error"]["code"] == "PTA-CLI-READINESS-0428"

    checked = enabled_client.post(
        "/api/cli/readiness/check",
        json={"workspace_root": str(workspace), "execute_protocol_probe": True},
    )
    assert checked.status_code == 200, checked.text
    report = checked.json()["cli_runtime_readiness"]
    assert report["status"] == "ready"
    assert report["activation_allowed"] is True

    created = enabled_client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert created.status_code == 200, created.text
    assert created.json()["cli_session"]["readiness_report_id"] == report["id"]


def test_exec01_production_blocks_arbitrary_explicit_command_source(tmp_path: Path) -> None:
    settings = settings_for(
        tmp_path,
        app_env="production",
        production_enabled=True,
        allow_explicit_in_production=False,
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    report = CliRuntimeReadinessService(settings).evaluate(
        workspace,
        execute_protocol_probe=False,
    )["cli_runtime_readiness"]
    assert report["status"] == "blocked"
    checks = {item["key"]: item for item in report["checks"]}
    assert checks["launch.explicit_command_policy"]["passed"] is False

    client = TestClient(create_app(settings))
    authenticate(client)
    response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PTA-CLI-READINESS-0409"


def test_exec01_configuration_change_invalidates_old_attestation(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    settings = settings_for(
        tmp_path,
        app_env="production",
        production_enabled=True,
        allow_explicit_in_production=True,
        timeout=5.0,
    )
    service = CliRuntimeReadinessService(settings)
    original = service.evaluate(workspace, execute_protocol_probe=True)["cli_runtime_readiness"]
    assert original["activation_allowed"] is True

    changed = Settings(
        app_env="production",
        data_dir=settings.data_dir,
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_sidecar_production_enabled=True,
        cli_allow_explicit_sidecar_in_production=True,
        cli_sidecar_command=mock_command(),
        cli_sidecar_timeout_seconds=6.0,
        cli_readiness_probe_timeout_seconds=5.0,
    )
    client = TestClient(create_app(changed))
    authenticate(client)
    response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert response.status_code == 428
    assert response.json()["error"]["code"] == "PTA-CLI-READINESS-0428"


def test_exec01_timeout_attempts_process_tree_cleanup(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, timeout=0.2)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    plan_report = CliRuntimeReadinessService(settings).evaluate(
        workspace,
        execute_protocol_probe=False,
    )["cli_runtime_readiness"]
    assert plan_report["activation_allowed"] is True

    client = TestClient(create_app(settings))
    session = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    ).json()["cli_session"]
    started = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={"task": "Wait until bounded timeout", "mode": "long_running", "action": "long_running"},
    )
    result = wait_run(client, started.json()["cli_run"]["id"])
    assert result["cli_run"]["status"] == "failed"
    exited = next(item for item in result["cli_events"] if item["event_type"] == "process.exited")
    assert exited["payload"]["process_group_isolated"] is True
    assert exited["payload"]["process_tree_cleanup_attempted"] is True


def test_exec01_command_source_change_invalidates_attestation(tmp_path: Path) -> None:
    source = Path(json.loads(mock_command())[1])
    copied = tmp_path / "engine_mock.py"
    copied.write_bytes(source.read_bytes())
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    settings = Settings(
        app_env="production",
        data_dir=tmp_path / "data",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_sidecar_production_enabled=True,
        cli_allow_explicit_sidecar_in_production=True,
        cli_sidecar_command=json.dumps([stable_test_python(), str(copied)]),
        cli_sidecar_timeout_seconds=5.0,
        cli_readiness_probe_timeout_seconds=5.0,
    )
    DatabaseService(settings).upgrade()
    service = CliRuntimeReadinessService(settings)
    report = service.evaluate(workspace, execute_protocol_probe=True)["cli_runtime_readiness"]
    assert report["status"] == "ready"

    copied.write_text(copied.read_text(encoding="utf-8") + "\n# changed after attestation\n", encoding="utf-8")
    with pytest.raises(AppError) as error:
        service.require_activation(workspace)
    assert error.value.code == "PTA-CLI-READINESS-0412"
