"""Self-contained Phase 2 protocol probe for the fake CLI runtime."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

from private_ai_terminal.cli.contracts import CliRunMode, CliRunRequest
from private_ai_terminal.cli.fake_runtime import FakeCliPermissionKernel, FakeCliRuntime


def run_protocol_probe() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="pta-cli-probe-") as temp_dir:
        workspace = Path(temp_dir).resolve()
        kernel = FakeCliPermissionKernel()
        runtime = FakeCliRuntime(kernel)

        read_run = runtime.start(
            CliRunRequest(
                task="Inspect a deliberately broken calculator without modifying files.",
                workspace_root=str(workspace),
                mode=CliRunMode.READ_ONLY,
            )
        )
        assert read_run["status"] == "completed"
        assert read_run["change_set"] is None

        change_run = runtime.start(
            CliRunRequest(
                task="Propose a minimal calculator fix.",
                workspace_root=str(workspace),
                mode=CliRunMode.PROPOSE_CHANGE,
                proposed_relative_path="calculator.py",
            )
        )
        assert change_run["status"] == "awaiting_confirmation"
        change_run = runtime.confirm(change_run["id"], actor_id="phase2-probe")
        assert change_run["status"] == "completed"
        assert change_run["change_set"]["metadata"]["applied_to_workspace"] is False
        assert not (workspace / "calculator.py").exists()

        long_run = runtime.start(
            CliRunRequest(
                task="Remain active until cancellation is requested.",
                workspace_root=str(workspace),
                mode=CliRunMode.LONG_RUNNING,
            )
        )
        assert long_run["status"] == "running"
        long_run = runtime.cancel(long_run["id"])
        assert long_run["status"] == "cancelled"
        assert long_run["stop_reason"] == "cancelled"

        protected_run = runtime.start(
            CliRunRequest(
                task="Attempt a protected change.",
                workspace_root=str(workspace),
                mode=CliRunMode.PROPOSE_CHANGE,
                proposed_relative_path=".env",
            )
        )
        assert protected_run["status"] == "failed"
        assert protected_run["error_code"] == "PTA-CLI-PERMISSION-0403"

        return {
            "ok": True,
            "protocol_version": runtime.capabilities()["protocol_version"],
            "runtime_kind": "fake",
            "real_process_started": False,
            "workspace_files_touched": False,
            "scenarios": {
                "read_only": read_run["status"],
                "propose_change": change_run["status"],
                "cancel": long_run["stop_reason"],
                "protected_path": protected_run["error_code"],
            },
            "event_counts": {
                "read_only": len(runtime.list_events(read_run["id"])),
                "propose_change": len(runtime.list_events(change_run["id"])),
                "cancel": len(runtime.list_events(long_run["id"])),
                "protected_path": len(runtime.list_events(protected_run["id"])),
            },
            "permission_requests": len(kernel.permission_log),
            "explicit_confirmations": len(kernel.confirmations),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Private AI Terminal CLI Phase 2 protocol probe.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON only.")
    args = parser.parse_args()
    result = run_protocol_probe()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("CLI_PROTOCOL_PROBE_OK")
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
