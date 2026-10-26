"""Run an isolated M34 review/snapshot/apply/conflict probe."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.database_service import DatabaseService


def wait_run(client: TestClient, run_id: str) -> dict:
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        body = client.get(f"/api/cli/runs/{run_id}").json()
        if body["cli_run"]["status"] in {"completed", "cancelled", "failed"}:
            return body
        time.sleep(0.03)
    raise RuntimeError("M34 probe run timed out.")


def propose(client: TestClient, session_id: str, *, old: str, new: str) -> dict:
    diff = f"--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-{old}\n+{new}\n"
    response = client.post(
        f"/api/cli/sessions/{session_id}/runs",
        json={
            "task": "M34 isolated patch proposal",
            "mode": "propose_change",
            "action": "propose_patch",
            "relative_path": "hello.txt",
            "proposed_relative_path": "hello.txt",
            "unified_diff": diff,
        },
    )
    response.raise_for_status()
    return wait_run(client, response.json()["cli_run"]["id"])


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pta-m34-probe-") as raw:
        root = Path(raw)
        workspace = root / "workspace"
        workspace.mkdir()
        target = workspace / "hello.txt"
        target.write_text("old value\n", encoding="utf-8")
        mock = Path(__file__).resolve().parents[1] / "src" / "private_ai_terminal" / "cli" / "m33_engine_mock.py"
        settings = Settings(
            app_env="test",
            data_dir=root / "data",
            cli_runtime_kind="acp_sidecar",
            cli_allow_real_sidecar=True,
            cli_sidecar_command=json.dumps([sys.executable, str(mock)]),
            cli_sidecar_timeout_seconds=5.0,
        )
        DatabaseService(settings).upgrade()
        client = TestClient(create_app(settings))
        session_response = client.post(
            "/api/cli/sessions",
            json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
        )
        session_response.raise_for_status()
        session_id = session_response.json()["cli_session"]["id"]

        proposal = propose(client, session_id, old="old value", new="new value")
        change_set_id = proposal["cli_change_set"]["id"]
        file_id = proposal["cli_change_files"][0]["id"]
        assert target.read_text(encoding="utf-8") == "old value\n"

        review = client.post(
            f"/api/cli/change-sets/{change_set_id}/review",
            json={"approved_file_ids": [file_id], "actor_id": "probe-user", "confirm": True},
        )
        review.raise_for_status()
        assert target.read_text(encoding="utf-8") == "old value\n"

        applied = client.post(
            f"/api/cli/change-sets/{change_set_id}/apply",
            json={"actor_id": "probe-user"},
        )
        applied.raise_for_status()
        body = applied.json()
        assert target.read_text(encoding="utf-8") == "new value\n"
        snapshot_manifest = Path(body["cli_change_set"]["metadata"]["snapshot_manifest"])
        assert snapshot_manifest.is_file()

        conflict = propose(client, session_id, old="new value", new="third value")
        conflict_id = conflict["cli_change_set"]["id"]
        conflict_file_id = conflict["cli_change_files"][0]["id"]
        confirm = client.post(
            f"/api/cli/change-sets/{conflict_id}/review",
            json={"approved_file_ids": [conflict_file_id], "actor_id": "probe-user", "confirm": True},
        )
        confirm.raise_for_status()
        target.write_text("external edit\n", encoding="utf-8")
        conflict_apply = client.post(
            f"/api/cli/change-sets/{conflict_id}/apply",
            json={"actor_id": "probe-user"},
        )
        assert conflict_apply.status_code == 409
        assert conflict_apply.json()["error"]["code"] == "PTA-CLI-CHANGE-CONFLICT-1001"
        assert target.read_text(encoding="utf-8") == "external edit\n"

        result = {
            "ok": True,
            "protocol_version": "pta.cli.v1",
            "formal_apply_framework": "cli_change_set.m34",
            "explicit_review_required": True,
            "snapshot_created": True,
            "baseline_conflict_rejected": True,
            "provider_subscription_required": False,
            "network_used": False,
            "production_database_migrated": False,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        print("M34_PROBE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
