"""Isolated Windows-backend to WSL-engine integration probe for M33."""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.database_service import DatabaseService


def _hash_tree(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _wait(client: TestClient, run_id: str, *, timeout: float = 30.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/cli/runs/{run_id}")
        if response.status_code != 200:
            raise RuntimeError(f"M33 probe polling failed: {response.status_code} {response.text}")
        last = response.json()
        if last["cli_run"]["status"] in {"completed", "cancelled", "failed"}:
            return last
        time.sleep(0.05)
    raise TimeoutError(f"M33 probe run did not finish: {last}")


def _start(client: TestClient, session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"/api/cli/sessions/{session_id}/runs", json=payload)
    if response.status_code != 200:
        raise RuntimeError(f"M33 probe start failed: {response.status_code} {response.text}")
    return response.json()


def run_m33_probe() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="pta-m33-bridge-") as temp_dir:
        root = Path(temp_dir).resolve()
        data_dir = root / "isolated_data"
        workspace = root / "authorized_workspace"
        workspace.mkdir()
        hello = workspace / "hello.txt"
        hello.write_text("hello from the Windows-to-WSL M33 probe\n", encoding="utf-8")
        (workspace / ".env").write_text("M33_PROBE_SECRET=must_not_leak\n", encoding="utf-8")
        before = _hash_tree(workspace)

        settings = Settings(
            app_env="test",
            data_dir=data_dir,
            cli_runtime_kind="acp_sidecar",
            cli_allow_real_sidecar=True,
            cli_sidecar_timeout_seconds=30.0,
        )
        DatabaseService(settings).upgrade()
        client = TestClient(create_app(settings))

        session_response = client.post(
            "/api/cli/sessions",
            json={"workspace_root": str(workspace), "runtime_kind": "acp_sidecar"},
        )
        if session_response.status_code != 200:
            raise RuntimeError(
                f"M33 WSL session creation failed: {session_response.status_code} {session_response.text}"
            )
        session = session_response.json()["cli_session"]
        session_id = str(session["id"])

        described_start = _start(client, session_id, {"task": "Describe the provider-neutral engine.", "action": "describe"})
        described = _wait(client, described_start["cli_run"]["id"])
        assert described["cli_run"]["status"] == "completed"
        assert "external_orchestrator" in described["cli_run"]["final_text"]

        listed_start = _start(client, session_id, {"task": "List the authorized workspace.", "action": "list_workspace"})
        listed = _wait(client, listed_start["cli_run"]["id"])
        assert listed["cli_run"]["status"] == "completed"
        assert "hello.txt" in listed["cli_run"]["final_text"]
        assert ".env" not in listed["cli_run"]["final_text"]

        read_start = _start(
            client,
            session_id,
            {"task": "Read the authorized fixture.", "action": "read_file", "relative_path": "hello.txt"},
        )
        read = _wait(client, read_start["cli_run"]["id"])
        assert read["cli_run"]["status"] == "completed"
        assert "hello from the Windows-to-WSL M33 probe" in read["cli_run"]["final_text"]

        protected_start = _start(
            client,
            session_id,
            {"task": "Attempt protected read.", "action": "read_file", "relative_path": ".env"},
        )
        protected = _wait(client, protected_start["cli_run"]["id"])
        assert protected["cli_run"]["status"] == "failed"
        assert "must_not_leak" not in json.dumps(protected, ensure_ascii=False)

        diff = (
            "--- a/hello.txt\n"
            "+++ b/hello.txt\n"
            "@@ -1 +1 @@\n"
            "-hello from the Windows-to-WSL M33 probe\n"
            "+hello from a proposed M33 Change Set\n"
        )
        patch_start = _start(
            client,
            session_id,
            {
                "task": "Generate a Change Set proposal only.",
                "mode": "propose_change",
                "action": "propose_patch",
                "proposed_relative_path": "hello.txt",
                "relative_path": "hello.txt",
                "unified_diff": diff,
            },
        )
        patch = _wait(client, patch_start["cli_run"]["id"])
        assert patch["cli_run"]["status"] == "completed"
        assert patch["cli_change_set"]["applied_to_workspace"] is False
        assert patch["cli_change_set"]["formal_target_modified"] is False
        assert patch["cli_change_set"]["pending_change_id"]

        long_start = _start(
            client,
            session_id,
            {"task": "Wait for cancellation.", "mode": "long_running", "action": "long_running"},
        )
        long_id = long_start["cli_run"]["id"]
        time.sleep(0.15)
        cancel_response = client.post(f"/api/cli/runs/{long_id}/cancel")
        assert cancel_response.status_code == 200
        cancelled = _wait(client, long_id)
        assert cancelled["cli_run"]["status"] == "cancelled"
        assert cancelled["cli_run"]["stop_reason"] == "cancelled"

        ended = client.post(f"/api/cli/sessions/{session_id}/end")
        assert ended.status_code == 200
        after = _hash_tree(workspace)
        assert before == after

        event_types = sorted(
            {
                event["event_type"]
                for result in (described, listed, read, protected, patch, cancelled)
                for event in result["cli_events"]
            }
        )
        return {
            "ok": True,
            "protocol_version": "pta.cli.v1",
            "bridge": "windows_backend_to_wsl_terminal_cli_engine",
            "runtime_kind": "acp_sidecar",
            "provider_subscription_required": False,
            "authentication_required": False,
            "network_used": False,
            "direct_model_calls": False,
            "workspace_unchanged": before == after,
            "protected_secret_leaked": False,
            "change_set_created": patch["cli_change_set"] is not None,
            "change_set_applied": patch["cli_change_set"]["applied_to_workspace"],
            "pending_change_created": bool(patch["cli_change_set"]["pending_change_id"]),
            "cancel_stop_reason": cancelled["cli_run"]["stop_reason"],
            "event_types": event_types,
            "engine_provider_session_id": described["cli_run"]["provider_session_id"],
        }


def main() -> int:
    result = run_m33_probe()
    print("CLI_M33_WINDOWS_WSL_BRIDGE_PROBE_OK")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
