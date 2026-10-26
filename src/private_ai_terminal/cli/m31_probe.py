"""M31.2 persistence and generic ACP adapter probe.

The probe treats interpreter/OS cache files as runtime metadata, while any
meaningful file or directory created in the authorized workspace still fails
the safety assertion.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from private_ai_terminal.cli.acp_sidecar import AcpSidecarClient, AcpSidecarConfig, build_sanitized_sidecar_env
from private_ai_terminal.cli.contracts import CliRunMode, CliRunRequest
from private_ai_terminal.cli.policy import DefaultCliPermissionKernel

_IGNORED_FILE_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
_IGNORED_DIR_NAMES = {"__pycache__", ".pytest_cache"}
_IGNORED_SUFFIXES = {".pyc", ".pyo"}


def _is_ignored_runtime_artifact(relative: Path) -> bool:
    return (
        any(part in _IGNORED_DIR_NAMES for part in relative.parts)
        or relative.name in _IGNORED_FILE_NAMES
        or relative.suffix.lower() in _IGNORED_SUFFIXES
    )


def _workspace_snapshot(workspace: Path) -> tuple[list[str], list[str]]:
    meaningful: list[str] = []
    ignored: list[str] = []
    for item in workspace.rglob("*"):
        relative = item.relative_to(workspace)
        rendered = relative.as_posix() + ("/" if item.is_dir() else "")
        if _is_ignored_runtime_artifact(relative):
            ignored.append(rendered)
        else:
            meaningful.append(rendered)
    return sorted(meaningful), sorted(ignored)


def _remove_ignored_runtime_artifacts(workspace: Path) -> None:
    for name in _IGNORED_DIR_NAMES:
        for directory in workspace.rglob(name):
            if directory.is_dir():
                shutil.rmtree(directory, ignore_errors=True)
    for item in list(workspace.rglob("*")):
        if item.is_file():
            relative = item.relative_to(workspace)
            if _is_ignored_runtime_artifact(relative):
                try:
                    item.unlink()
                except FileNotFoundError:
                    pass


def _assert_workspace_clean(workspace: Path, *, stage: str) -> list[str]:
    meaningful, ignored = _workspace_snapshot(workspace)
    assert not meaningful, f"Mock ACP probe touched meaningful workspace entries after {stage}: {meaningful}"
    _remove_ignored_runtime_artifacts(workspace)
    remaining, _ = _workspace_snapshot(workspace)
    assert not remaining, f"Workspace cleanup left meaningful entries after {stage}: {remaining}"
    return ignored


def run_m31_probe() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="pta-m31-acp-") as temp_dir:
        root = Path(temp_dir).resolve()
        workspace = root / "workspace"
        workspace.mkdir()
        command = (sys.executable, str(Path(__file__).with_name("mock_sidecar.py")))
        kernel = DefaultCliPermissionKernel(str(workspace))

        normal = AcpSidecarClient(
            AcpSidecarConfig(
                command=command,
                workspace_root=str(workspace),
                request_timeout_seconds=10,
            ),
            kernel.decide,
        ).execute(
            CliRunRequest(
                task="Run the generic ACP adapter mock probe.",
                workspace_root=str(workspace),
                mode=CliRunMode.READ_ONLY,
            )
        )
        assert normal.status == "completed"
        assert normal.initialize_ok and normal.authenticate_ok and normal.session_new_ok and normal.prompt_ok
        assert normal.selected_auth_method is None
        assert normal.final_text == "mock sidecar ok"
        ignored_runtime_artifacts = _assert_workspace_clean(workspace, stage="normal run")

        cancel_event = threading.Event()
        timer = threading.Thread(target=lambda: (time.sleep(0.15), cancel_event.set()), daemon=True)
        timer.start()
        cancelled = AcpSidecarClient(
            AcpSidecarConfig(
                command=command,
                workspace_root=str(workspace),
                request_timeout_seconds=10,
            ),
            kernel.decide,
        ).execute(
            CliRunRequest(
                task="CANCEL_TEST",
                workspace_root=str(workspace),
                mode=CliRunMode.LONG_RUNNING,
            ),
            cancel_event=cancel_event,
        )
        assert cancelled.status == "cancelled"
        assert cancelled.stop_reason == "cancelled"
        assert not cancelled.forced_kill
        ignored_runtime_artifacts.extend(_assert_workspace_clean(workspace, stage="cancel run"))

        environment_root = root / "environment_probe"
        safe_env = build_sanitized_sidecar_env(runtime_root=environment_root)
        leaked = [
            name
            for name in safe_env
            if any(fragment in name.upper() for fragment in ("TOKEN", "SECRET", "PASSWORD", "API_KEY"))
        ]
        assert not leaked
        meaningful, _ = _workspace_snapshot(workspace)

        return {
            "ok": True,
            "protocol_version": "pta.cli.v1",
            "runtime_adapter": "generic_acp_stdio",
            "provider_subscription_required_by_probe": False,
            "authentication_method": normal.selected_auth_method,
            "normal_status": normal.status,
            "cancel_status": cancelled.status,
            "cancel_stop_reason": cancelled.stop_reason,
            "workspace_files_touched": bool(meaningful),
            "ignored_runtime_artifacts": sorted(set(ignored_runtime_artifacts)),
            "normal_event_types": [item["event_type"] for item in normal.events],
            "sanitized_environment_secret_names": leaked,
            "runtime_environment_root": str(environment_root),
            "runtime_environment_outside_workspace": not environment_root.is_relative_to(workspace),
        }


def main() -> int:
    result = run_m31_probe()
    print("CLI_M31_ACP_ADAPTER_PROBE_OK")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
