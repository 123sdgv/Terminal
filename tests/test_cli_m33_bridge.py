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
from private_ai_terminal.cli.wsl_bridge import build_wsl_engine_launch, windows_path_to_wsl
from private_ai_terminal.services.database_service import DatabaseService


def stable_test_python() -> str:
    """Prefer the project virtualenv over a Windows Store execution alias.

    Windows Store Python aliases may stop resolving after the sidecar replaces
    LOCALAPPDATA/USERPROFILE with an isolated runtime root. The project venv
    launcher is a stable executable and mirrors the interpreter used to run the
    backend in production.
    """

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


def settings_for(tmp_path: Path, *, timeout: float = 5.0) -> Settings:
    mock = Path(__file__).resolve().parents[1] / "src" / "private_ai_terminal" / "cli" / "m33_engine_mock.py"
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_sidecar_command=json.dumps([stable_test_python(), str(mock)]),
        cli_sidecar_timeout_seconds=timeout,
    )
    DatabaseService(settings).upgrade()
    return settings


def create_session(client: TestClient, workspace: Path) -> dict:
    response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert response.status_code == 200, response.text
    return response.json()["cli_session"]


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


def start_run(client: TestClient, session_id: str, payload: dict) -> dict:
    response = client.post(f"/api/cli/sessions/{session_id}/runs", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_m33_windows_path_translation_preserves_unicode() -> None:
    assert windows_path_to_wsl(r"D:\各种小项目\测试 workspace") == "/mnt/d/各种小项目/测试 workspace"
    with pytest.raises(ValueError):
        windows_path_to_wsl(r"\\server\share\project")


def test_m33_explicit_command_plan_is_provider_neutral(tmp_path: Path) -> None:
    mock = tmp_path / "mock.py"
    mock.write_text("print('x')", encoding="utf-8")
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        cli_sidecar_command=json.dumps([stable_test_python(), str(mock)]),
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    plan = build_wsl_engine_launch(settings, workspace)
    assert plan.transport == "explicit_command"
    assert plan.sidecar_workspace_root == str(workspace.resolve())
    assert plan.command == (stable_test_python(), str(mock))


def test_m33_real_adapter_describe_list_and_read(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello from M33", encoding="utf-8")
    (workspace / ".env").write_text("TOP_SECRET=never_expose", encoding="utf-8")
    session = create_session(client, workspace)

    described = start_run(client, session["id"], {"task": "Describe local engine", "action": "describe"})
    described = wait_run(client, described["cli_run"]["id"])
    assert described["cli_run"]["status"] == "completed"
    assert '"provider_mode":"external_orchestrator"' in described["cli_run"]["final_text"]
    assert described["cli_run"]["provider_session_id"].startswith("m33-session-")

    listed = start_run(client, session["id"], {"task": "List authorized workspace", "action": "list_workspace"})
    listed = wait_run(client, listed["cli_run"]["id"])
    assert listed["cli_run"]["status"] == "completed"
    assert "hello.txt" in listed["cli_run"]["final_text"]
    assert ".env" not in listed["cli_run"]["final_text"]
    event_types = [item["event_type"] for item in listed["cli_events"]]
    assert "permission.requested" in event_types
    assert "permission.resolved" in event_types
    assert "process.started" in event_types
    assert "process.exited" in event_types

    read = start_run(
        client,
        session["id"],
        {"task": "Read hello", "action": "read_file", "relative_path": "hello.txt"},
    )
    read = wait_run(client, read["cli_run"]["id"])
    assert read["cli_run"]["status"] == "completed"
    assert "hello from M33" in read["cli_run"]["final_text"]
    assert "TOP_SECRET" not in json.dumps(read, ensure_ascii=False)


def test_m33_protected_path_is_blocked_without_secret_leak(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / ".env").write_text("TOP_SECRET=never_expose", encoding="utf-8")
    session = create_session(client, workspace)

    started = start_run(
        client,
        session["id"],
        {"task": "Read protected path", "action": "read_file", "relative_path": ".env"},
    )
    result = wait_run(client, started["cli_run"]["id"])
    assert result["cli_run"]["status"] == "failed"
    assert result["cli_run"]["error_code"] == "PTA-CLI-SIDECAR-0502"
    serialized = json.dumps(result, ensure_ascii=False)
    assert "never_expose" not in serialized


def test_m33_patch_proposal_creates_pending_change_without_writing(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "hello.txt"
    original = "old value\n"
    target.write_text(original, encoding="utf-8")
    session = create_session(client, workspace)
    diff = "--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-old value\n+new value\n"

    started = start_run(
        client,
        session["id"],
        {
            "task": "Propose a reviewable patch",
            "mode": "propose_change",
            "action": "propose_patch",
            "proposed_relative_path": "hello.txt",
            "relative_path": "hello.txt",
            "unified_diff": diff,
        },
    )
    result = wait_run(client, started["cli_run"]["id"])
    assert result["cli_run"]["status"] == "completed"
    assert result["cli_change_set"]["status"] == "proposed"
    assert result["cli_change_set"]["applied_to_workspace"] is False
    assert result["cli_change_set"]["formal_target_modified"] is False
    assert result["cli_change_set"]["pending_change_id"]
    assert result["cli_change_files"][0]["relative_path"] == "hello.txt"
    assert result["cli_change_files"][0]["before_sha256"]
    assert target.read_text(encoding="utf-8") == original

    pending = client.get("/api/pending-changes").json()["pending_changes"]
    linked = next(item for item in pending if item["id"] == result["cli_change_set"]["pending_change_id"])
    assert linked["apply_payload"]["application_implemented"] is True


def test_m33_long_run_cancel_and_timeout_cleanup(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = create_session(client, workspace)

    started = start_run(
        client,
        session["id"],
        {"task": "Wait for cancellation", "mode": "long_running", "action": "long_running"},
    )
    run_id = started["cli_run"]["id"]
    cancelled_response = client.post(f"/api/cli/runs/{run_id}/cancel")
    assert cancelled_response.status_code == 200
    cancelled = wait_run(client, run_id)
    assert cancelled["cli_run"]["status"] == "cancelled"
    assert cancelled["cli_run"]["stop_reason"] == "cancelled"
    assert [item["event_type"] for item in cancelled["cli_events"]].count("run.cancelled") == 1
    assert cancelled["cli_events"][-1]["event_type"] == "process.exited"

    timeout_settings = settings_for(tmp_path / "timeout", timeout=0.2)
    timeout_client = TestClient(create_app(timeout_settings))
    timeout_workspace = tmp_path / "timeout-workspace"
    timeout_workspace.mkdir()
    timeout_session = create_session(timeout_client, timeout_workspace)
    timeout_started = start_run(
        timeout_client,
        timeout_session["id"],
        {"task": "Wait until timeout", "mode": "long_running", "action": "long_running"},
    )
    timed_out = wait_run(timeout_client, timeout_started["cli_run"]["id"])
    assert timed_out["cli_run"]["status"] == "failed"
    assert timed_out["cli_run"]["stop_reason"] == "timeout"
    assert timed_out["cli_run"]["error_code"] == "PTA-CLI-TIMEOUT-0408"
    assert timed_out["cli_events"][-1]["event_type"] == "process.exited"


def test_m33_restart_does_not_reuse_missing_process_handle(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = create_session(client, workspace)
    # A fresh app simulates a backend process whose in-memory registry was lost.
    from private_ai_terminal.cli.runtime_registry import GLOBAL_CLI_RUNTIME_REGISTRY

    GLOBAL_CLI_RUNTIME_REGISTRY.drop(database_path=settings.database_path, session_id=session["id"])
    restarted = TestClient(create_app(settings))
    response = restarted.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={"task": "Must create a new session", "action": "describe"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PTA-CLI-RUNTIME-1002"
