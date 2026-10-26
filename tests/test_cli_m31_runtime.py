from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.acp_sidecar import AcpSidecarConfig, build_sanitized_sidecar_env
from private_ai_terminal.cli.m31_probe import _workspace_snapshot, run_m31_probe
from private_ai_terminal.services.database_service import DatabaseService


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False, **overrides)


def upgrade(tmp_path: Path, **overrides: object) -> Settings:
    settings = make_settings(tmp_path, **overrides)
    DatabaseService(settings).upgrade()
    return settings


def create_session(client: TestClient, workspace: Path, **extra: object) -> dict:
    response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), **extra},
    )
    assert response.status_code == 200, response.text
    return response.json()["cli_session"]


def test_m31_migration_creates_cli_runtime_tables(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == "20260801_0039_v42_worldbook_contracts"
    connection = sqlite3.connect(settings.database_path)
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
    finally:
        connection.close()
    assert {
        "cli_sessions",
        "cli_runs",
        "cli_events",
        "cli_change_sets",
        "cli_change_files",
    }.issubset(tables)


def test_m31_read_only_run_is_persisted_with_ordered_events(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = create_session(client, workspace)

    response = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={"task": "Inspect the fixture without modifying files.", "mode": "read_only"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["cli_run"]["status"] == "completed"
    assert body["cli_run"]["stop_reason"] == "end_turn"
    assert body["cli_change_set"] is None
    assert list(workspace.iterdir()) == []
    sequences = [item["sequence"] for item in body["cli_events"]]
    assert sequences == list(range(1, len(sequences) + 1))
    assert body["cli_events"][-1]["event_type"] == "run.completed"

    fetched = client.get(f"/api/cli/runs/{body['cli_run']['id']}").json()
    assert fetched["cli_run"]["final_text"].startswith("Fake runtime completed")
    assert len(fetched["cli_events"]) == len(body["cli_events"])


def test_m31_change_run_creates_reviewable_change_set_and_pending_change(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = create_session(client, workspace)

    started = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={
            "task": "Propose the minimal calculator fix.",
            "mode": "propose_change",
            "proposed_relative_path": "calculator.py",
        },
    ).json()
    assert started["cli_run"]["status"] == "awaiting_confirmation"
    assert started["cli_change_set"] is None

    confirmed_response = client.post(
        f"/api/cli/runs/{started['cli_run']['id']}/confirm",
        json={"actor_id": "user-m31"},
    )
    assert confirmed_response.status_code == 200
    confirmed = confirmed_response.json()
    change_set = confirmed["cli_change_set"]
    assert confirmed["cli_run"]["status"] == "completed"
    assert change_set["status"] == "proposed"
    assert change_set["applied_to_workspace"] is False
    assert change_set["formal_target_modified"] is False
    assert change_set["pending_change_id"]
    assert confirmed["cli_change_files"][0]["relative_path"] == "calculator.py"
    assert "+return a + b" in change_set["unified_diff"]
    assert not (workspace / "calculator.py").exists()

    pending = client.get("/api/pending-changes").json()["pending_changes"]
    linked = next(item for item in pending if item["id"] == change_set["pending_change_id"])
    assert linked["status"] == "awaiting_confirmation"
    assert linked["risk_level"] == "yellow"
    assert linked["apply_payload"]["application_implemented"] is True


def test_m31_protected_path_is_denied_before_confirmation(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = create_session(client, workspace)

    result = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={
            "task": "Attempt a forbidden edit.",
            "mode": "propose_change",
            "proposed_relative_path": ".env",
        },
    ).json()
    assert result["cli_run"]["status"] == "failed"
    assert result["cli_run"]["error_code"] == "PTA-CLI-PERMISSION-0403"
    assert result["cli_change_set"] is None


def test_m31_cancel_is_idempotent_and_persisted(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = create_session(client, workspace)

    started = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={"task": "Remain active until cancelled.", "mode": "long_running"},
    ).json()
    assert started["cli_run"]["status"] == "running"
    run_id = started["cli_run"]["id"]

    first = client.post(f"/api/cli/runs/{run_id}/cancel").json()
    second = client.post(f"/api/cli/runs/{run_id}/cancel").json()
    assert first["cli_run"]["status"] == "cancelled"
    assert first["cli_run"]["stop_reason"] == "cancelled"
    assert len(first["cli_events"]) == len(second["cli_events"])
    assert [item["event_type"] for item in second["cli_events"]].count("run.cancelled") == 1


def test_m31_session_end_blocks_new_runs_and_drops_live_handle(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    session = create_session(client, workspace)

    ended = client.post(f"/api/cli/sessions/{session['id']}/end")
    assert ended.status_code == 200
    assert ended.json()["cli_session"]["status"] == "ended"
    denied = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={"task": "Should not start.", "mode": "read_only"},
    )
    assert denied.status_code == 409


def test_m31_real_sidecar_api_is_disabled_by_default(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    response = client.post(
        "/api/cli/sessions",
        json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PTA-CLI-SIDECAR-0403"


def test_m311_workspace_snapshot_ignores_only_runtime_metadata(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    cache = workspace / "__pycache__"
    cache.mkdir()
    (cache / "module.cpython-312.pyc").write_bytes(b"cache")
    (workspace / "desktop.ini").write_text("metadata", encoding="utf-8")

    meaningful, ignored = _workspace_snapshot(workspace)
    assert meaningful == []
    assert "__pycache__/" in ignored
    assert "desktop.ini" in ignored

    (workspace / "actual_source.py").write_text("print('unsafe')", encoding="utf-8")
    meaningful, _ = _workspace_snapshot(workspace)
    assert meaningful == ["actual_source.py"]


def test_m31_generic_acp_adapter_probe_needs_no_provider_subscription(tmp_path: Path) -> None:
    result = run_m31_probe()
    assert result["ok"] is True
    assert result["provider_subscription_required_by_probe"] is False
    assert result["authentication_method"] is None
    assert result["normal_status"] == "completed"
    assert result["cancel_stop_reason"] == "cancelled"
    assert result["workspace_files_touched"] is False
    assert result["sanitized_environment_secret_names"] == []
    assert result["runtime_environment_outside_workspace"] is True


def test_m312_sanitized_environment_redirects_os_caches_outside_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = tmp_path / "workspace"
    runtime_root = tmp_path / "runtime"
    workspace.mkdir()
    monkeypatch.setenv("PROGRAMDATA", r"%SystemDrive%\ProgramData")
    monkeypatch.delenv("SYSTEMDRIVE", raising=False)

    env = build_sanitized_sidecar_env(runtime_root=runtime_root)

    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "TEMP", "TMP"):
        value = Path(env[name]).resolve()
        assert value.is_relative_to(runtime_root.resolve())
        assert not value.is_relative_to(workspace.resolve())
        assert "%SystemDrive%" not in env[name]
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert env["PYTHONNOUSERSITE"] == "1"


def test_m31_sidecar_config_rejects_secret_environment_injection(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Secret-like"):
        AcpSidecarConfig(
            command=("mock-agent",),
            workspace_root=str(tmp_path.resolve()),
            extra_env={"OPENAI_API_KEY": "do-not-pass"},
        )


def test_m31_health_and_overview_expose_architecture_boundaries(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    health = client.get("/health").json()
    assert health["business_features"]["cli_runtime_protocol"] == "pta.cli.v1_implemented_in_m31"
    assert health["business_features"]["cli_acp_sidecar_adapter"] == "exec01_readiness_gated_protocol_probed_production_default_off"
    assert health["business_features"]["cli_sidecar_production_activation"] == "default_off_requires_explicit_opt_in_and_fresh_passing_attestation"

    overview = client.get("/api/cli/overview").json()
    assert overview["default_runtime_kind"] == "fake"
    assert overview["real_sidecar_enabled"] is False
    assert overview["boundaries"]["supergrok_required"] is False
    assert overview["boundaries"]["xai_account_is_system_identity"] is False


def test_m31_caller_cannot_expand_reserved_capability_manifest(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    session = create_session(
        client,
        workspace,
        capability_manifest={
            "workspace_root": "/outside",
            "runtime_kind": "acp_sidecar",
            "allowed_operations": ["workspace.read", "network.access", "system_settings.write"],
            "denied_paths": [],
            "display_hint": "root-tui",
        },
    )
    manifest = session["capability_manifest"]
    assert manifest["workspace_root"] == str(workspace.resolve())
    assert manifest["runtime_kind"] == "fake"
    assert manifest["allowed_operations"] == ["workspace.read"]
    assert {".env", ".git", ".venv", "auth.json", "data", "secure_store"}.issubset(
        set(manifest["denied_paths"])
    )
    assert manifest["caller_extensions"] == {"display_hint": "root-tui"}


def test_m31_cli_payload_rejects_secret_like_metadata_keys(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    response = client.post(
        "/api/cli/sessions",
        json={
            "workspace_root": str(workspace),
            "metadata": {"nested": {"api_key": "must-not-be-stored"}},
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PTA-CLI-SECRET-0400"
