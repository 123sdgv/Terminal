from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.cli.unified_patch import UnifiedPatchError, apply_single_file_unified_diff
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.services.cli_change_application_service import CliChangeApplicationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.pending_change_service import PendingChangeService


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def settings_for(tmp_path: Path) -> Settings:
    mock = Path(__file__).resolve().parents[1] / "src" / "private_ai_terminal" / "cli" / "m33_engine_mock.py"
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        cli_runtime_kind="acp_sidecar",
        cli_allow_real_sidecar=True,
        cli_sidecar_command=json.dumps([sys.executable, str(mock)]),
        cli_sidecar_timeout_seconds=5.0,
    )
    DatabaseService(settings).upgrade()
    return settings


def client_for(tmp_path: Path) -> tuple[Settings, TestClient]:
    settings = settings_for(tmp_path)
    return settings, TestClient(create_app(settings))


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


def propose(client: TestClient, workspace: Path, path: str, old: str, new: str) -> dict:
    session = create_session(client, workspace)
    diff = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-{old}\n+{new}\n"
    started = client.post(
        f"/api/cli/sessions/{session['id']}/runs",
        json={
            "task": "Propose a reviewable M34 patch",
            "mode": "propose_change",
            "action": "propose_patch",
            "proposed_relative_path": path,
            "relative_path": path,
            "unified_diff": diff,
        },
    )
    assert started.status_code == 200, started.text
    return wait_run(client, started.json()["cli_run"]["id"])


def manual_two_file_change_set(settings: Settings, workspace: Path) -> tuple[str, list[str]]:
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.cli_sessions is not None
        assert uow.cli_runs is not None
        assert uow.cli_change_sets is not None
        assert uow.cli_change_files is not None
        session = uow.cli_sessions.create(
            workspace_root=str(workspace.resolve()),
            runtime_kind="fake",
            caller_space_id=None,
            capability_manifest={"formal_write_mode": "change_set_then_pending_change"},
            metadata={},
        )
        run_id = "m34-manual-run"
        uow.cli_runs.create(
            run_id=run_id,
            session_id=str(session["id"]),
            task="M34 multi-file fixture",
            mode="propose_change",
            runtime_kind="fake",
            status="completed",
            proposed_relative_path="one.txt",
            metadata={},
        )
        change_set_id = "m34-manual-change-set"
        uow.cli_change_sets.create(
            change_set_id=change_set_id,
            run_id=run_id,
            status="proposed",
            unified_diff="multi-file fixture",
            requires_backend_review=True,
            applied_to_workspace=False,
            formal_target_modified=False,
            metadata={"source": "m34-test"},
        )
        file_ids = []
        for name, old, new in (("one.txt", "one old", "one new"), ("two.txt", "two old", "two new")):
            baseline_bytes = (workspace / name).read_bytes()
            item = uow.cli_change_files.create(
                change_set_id=change_set_id,
                relative_path=name,
                operation="modify",
                before_sha256=sha(baseline_bytes),
                after_sha256=None,
                unified_diff=f"--- a/{name}\n+++ b/{name}\n@@ -1 +1 @@\n-{old}\n+{new}\n",
                metadata={},
            )
            file_ids.append(str(item["id"]))
        uow.commit()

    proposed = PendingChangeService(settings).propose_change(
        change_type="cli_change_set",
        target_type="cli_change_sets",
        operation="apply_change",
        target_id=change_set_id,
        actor_type="cli_runtime",
        runtime_role="cli_sidecar",
        idempotency_key=f"cli-change-set:{change_set_id}",
        before={"formal_target_modified": False},
        proposed_after={"change_set_id": change_set_id, "status": "approved_for_apply"},
        apply_payload={"kind": "cli_change_set", "change_set_id": change_set_id},
        metadata={"workspace_root": str(workspace.resolve())},
    )
    pending_id = str(proposed["pending_change"]["id"])
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.cli_change_sets is not None
        uow.cli_change_sets.link_pending_change(change_set_id, pending_id)
        uow.commit()
    return change_set_id, file_ids


def test_m34_unified_patch_is_exact_and_rejects_stale_context() -> None:
    result = apply_single_file_unified_diff(
        relative_path="hello.txt",
        original_bytes=b"old value\n",
        unified_diff="--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-old value\n+new value\n",
    )
    assert result.operation == "modify"
    assert result.after_bytes == b"new value\n"
    assert result.before_sha256 == sha(b"old value\n")
    assert result.after_sha256 == sha(b"new value\n")
    with pytest.raises(UnifiedPatchError, match="removal"):
        apply_single_file_unified_diff(
            relative_path="hello.txt",
            original_bytes=b"changed elsewhere\n",
            unified_diff="--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-old value\n+new value\n",
        )


def test_m34_explicit_review_then_snapshot_apply(tmp_path: Path) -> None:
    settings, client = client_for(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "hello.txt"
    target.write_bytes(b"old value\r\n")
    result = propose(client, workspace, "hello.txt", "old value", "new value")
    change_set_id = result["cli_change_set"]["id"]
    file_id = result["cli_change_files"][0]["id"]

    blocked = client.post(f"/api/cli/change-sets/{change_set_id}/apply", json={"actor_id": "user"})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "PTA-PENDING-1001"
    assert target.read_text(encoding="utf-8") == "old value\n"

    reviewed = client.post(
        f"/api/cli/change-sets/{change_set_id}/review",
        json={"approved_file_ids": [file_id], "actor_id": "user-m34", "confirm": True},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["cli_change_set"]["status"] == "approved"
    assert target.read_text(encoding="utf-8") == "old value\n"

    applied = client.post(f"/api/cli/change-sets/{change_set_id}/apply", json={"actor_id": "user-m34"})
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert target.read_bytes() == b"new value\r\n"
    assert target.read_text(encoding="utf-8") == "new value\n"
    assert body["cli_change_set"]["status"] == "applied"
    assert body["cli_change_set"]["formal_target_modified"] is True
    snapshot_manifest = Path(body["cli_change_set"]["metadata"]["snapshot_manifest"])
    assert snapshot_manifest.is_file()
    manifest = json.loads(snapshot_manifest.read_text(encoding="utf-8"))
    assert manifest["status"] == "applied"
    assert body["cli_change_files"][0]["after_sha256"] == sha(target.read_bytes())

    replay = client.post(f"/api/cli/change-sets/{change_set_id}/apply", json={"actor_id": "user-m34"})
    assert replay.status_code == 200
    assert target.read_text(encoding="utf-8") == "new value\n"


def test_m34_rejects_baseline_conflict_without_overwrite(tmp_path: Path) -> None:
    _, client = client_for(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "hello.txt"
    target.write_text("old value\n", encoding="utf-8")
    result = propose(client, workspace, "hello.txt", "old value", "new value")
    change_set_id = result["cli_change_set"]["id"]
    file_id = result["cli_change_files"][0]["id"]
    reviewed = client.post(
        f"/api/cli/change-sets/{change_set_id}/review",
        json={"approved_file_ids": [file_id], "actor_id": "user", "confirm": True},
    )
    assert reviewed.status_code == 200
    target.write_text("external edit\n", encoding="utf-8")

    applied = client.post(f"/api/cli/change-sets/{change_set_id}/apply", json={"actor_id": "user"})
    assert applied.status_code == 409
    assert applied.json()["error"]["code"] == "PTA-CLI-CHANGE-CONFLICT-1001"
    assert target.read_text(encoding="utf-8") == "external edit\n"


def test_m34_partial_file_approval_applies_only_selected_file(tmp_path: Path) -> None:
    settings, client = client_for(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "one.txt").write_text("one old\n", encoding="utf-8")
    (workspace / "two.txt").write_text("two old\n", encoding="utf-8")
    change_set_id, file_ids = manual_two_file_change_set(settings, workspace)

    reviewed = client.post(
        f"/api/cli/change-sets/{change_set_id}/review",
        json={"approved_file_ids": [file_ids[0]], "actor_id": "user", "confirm": True},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["cli_change_set"]["metadata"]["partial_approval"] is True
    applied = client.post(f"/api/cli/change-sets/{change_set_id}/apply", json={"actor_id": "user"})
    assert applied.status_code == 200, applied.text
    assert (workspace / "one.txt").read_text(encoding="utf-8") == "one new\n"
    assert (workspace / "two.txt").read_text(encoding="utf-8") == "two old\n"
    decisions = {item["id"]: item["metadata"]["review_decision"] for item in applied.json()["cli_change_files"]}
    assert decisions == {file_ids[0]: "approved", file_ids[1]: "rejected"}


def test_m34_failure_rolls_back_already_applied_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, _ = client_for(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    one = workspace / "one.txt"
    two = workspace / "two.txt"
    one.write_text("one old\n", encoding="utf-8")
    two.write_text("two old\n", encoding="utf-8")
    change_set_id, file_ids = manual_two_file_change_set(settings, workspace)
    service = CliChangeApplicationService(settings)
    service.review_change_set(change_set_id, approved_file_ids=file_ids, actor_id="user", confirm=True)

    original = CliChangeApplicationService._apply_entry.__func__
    counter = {"value": 0}

    def fail_second(cls, entry):
        counter["value"] += 1
        if counter["value"] == 2:
            raise RuntimeError("injected write failure")
        return original(cls, entry)

    monkeypatch.setattr(CliChangeApplicationService, "_apply_entry", classmethod(fail_second))
    with pytest.raises(Exception):
        service.apply_change_set(change_set_id, actor_id="user")
    assert one.read_text(encoding="utf-8") == "one old\n"
    assert two.read_text(encoding="utf-8") == "two old\n"


def test_m34_reject_route_never_modifies_workspace(tmp_path: Path) -> None:
    _, client = client_for(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = workspace / "hello.txt"
    target.write_text("old value\n", encoding="utf-8")
    result = propose(client, workspace, "hello.txt", "old value", "new value")
    change_set_id = result["cli_change_set"]["id"]
    rejected = client.post(
        f"/api/cli/change-sets/{change_set_id}/reject",
        json={"actor_id": "user", "reason": "Not desired"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["cli_change_set"]["status"] == "rejected"
    assert target.read_text(encoding="utf-8") == "old value\n"
