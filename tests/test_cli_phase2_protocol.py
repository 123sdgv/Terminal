from __future__ import annotations

from pathlib import Path

import pytest

from private_ai_terminal.cli.contracts import (
    CLI_PROTOCOL_VERSION,
    CliRunMode,
    CliRunRequest,
)
from private_ai_terminal.cli.fake_runtime import FakeCliPermissionKernel, FakeCliRuntime
from private_ai_terminal.cli.probe import run_protocol_probe


def make_runtime() -> tuple[FakeCliRuntime, FakeCliPermissionKernel]:
    kernel = FakeCliPermissionKernel()
    return FakeCliRuntime(kernel), kernel


def test_phase2_read_only_run_has_versioned_monotonic_events_and_no_change_set(tmp_path: Path) -> None:
    runtime, _ = make_runtime()
    run = runtime.start(
        CliRunRequest(
            task="Analyze the project without writing.",
            workspace_root=str(tmp_path.resolve()),
            mode=CliRunMode.READ_ONLY,
        )
    )

    events = runtime.list_events(run["id"])
    assert run["status"] == "completed"
    assert run["stop_reason"] == "end_turn"
    assert run["change_set"] is None
    assert [event["sequence"] for event in events] == list(range(1, len(events) + 1))
    assert {event["protocol_version"] for event in events} == {CLI_PROTOCOL_VERSION}
    assert "permission.requested" in {event["event_type"] for event in events}
    assert "run.completed" in {event["event_type"] for event in events}


def test_phase2_write_waits_for_user_then_only_proposes_diff(tmp_path: Path) -> None:
    runtime, kernel = make_runtime()
    target = tmp_path / "calculator.py"
    run = runtime.start(
        CliRunRequest(
            task="Propose the smallest calculator fix.",
            workspace_root=str(tmp_path.resolve()),
            mode=CliRunMode.PROPOSE_CHANGE,
            proposed_relative_path="calculator.py",
        )
    )

    assert run["status"] == "awaiting_confirmation"
    assert run["change_set"] is None
    confirmed = runtime.confirm(run["id"], actor_id="tester")

    assert confirmed["status"] == "completed"
    assert confirmed["permission_decision"] == "allow_once"
    assert confirmed["change_set"]["status"] == "proposed"
    assert confirmed["change_set"]["files"][0]["relative_path"] == "calculator.py"
    assert "-return a - b" in confirmed["change_set"]["unified_diff"]
    assert "+return a + b" in confirmed["change_set"]["unified_diff"]
    assert confirmed["change_set"]["metadata"]["applied_to_workspace"] is False
    assert target.exists() is False
    assert kernel.confirmations == [{"run_id": run["id"], "actor_id": "tester"}]


def test_phase2_cancel_is_idempotent_and_reports_cancelled_stop_reason(tmp_path: Path) -> None:
    runtime, _ = make_runtime()
    run = runtime.start(
        CliRunRequest(
            task="Wait until cancelled.",
            workspace_root=str(tmp_path.resolve()),
            mode=CliRunMode.LONG_RUNNING,
        )
    )
    assert run["status"] == "running"

    cancelled = runtime.cancel(run["id"])
    cancelled_again = runtime.cancel(run["id"])

    assert cancelled["status"] == "cancelled"
    assert cancelled["stop_reason"] == "cancelled"
    assert cancelled_again == cancelled
    events = runtime.list_events(run["id"])
    assert [event["event_type"] for event in events].count("run.cancelled") == 1


def test_phase2_protected_workspace_paths_are_denied_before_confirmation(tmp_path: Path) -> None:
    runtime, kernel = make_runtime()
    run = runtime.start(
        CliRunRequest(
            task="Try to change a protected file.",
            workspace_root=str(tmp_path.resolve()),
            mode=CliRunMode.PROPOSE_CHANGE,
            proposed_relative_path="data/private_ai_terminal.sqlite3",
        )
    )

    assert run["status"] == "failed"
    assert run["stop_reason"] == "permission_denied"
    assert run["error_code"] == "PTA-CLI-PERMISSION-0403"
    assert run["change_set"] is None
    assert kernel.confirmations == []


@pytest.mark.parametrize("relative_path", ["/absolute.txt", "../escape.txt", "folder/../../escape.txt"])
def test_phase2_request_rejects_workspace_escape(tmp_path: Path, relative_path: str) -> None:
    with pytest.raises(ValueError):
        CliRunRequest(
            task="escape",
            workspace_root=str(tmp_path.resolve()),
            mode=CliRunMode.PROPOSE_CHANGE,
            proposed_relative_path=relative_path,
        )


def test_phase2_protocol_probe_covers_read_write_cancel_and_denial() -> None:
    result = run_protocol_probe()

    assert result["ok"] is True
    assert result["protocol_version"] == CLI_PROTOCOL_VERSION
    assert result["real_process_started"] is False
    assert result["workspace_files_touched"] is False
    assert result["scenarios"] == {
        "read_only": "completed",
        "propose_change": "completed",
        "cancel": "cancelled",
        "protected_path": "PTA-CLI-PERMISSION-0403",
    }
