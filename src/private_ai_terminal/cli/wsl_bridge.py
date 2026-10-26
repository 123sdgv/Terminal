"""Windows-to-WSL launcher for the provider-neutral terminal CLI engine.

The bridge owns only process launch and path translation. It does not own Core AI
identity, provider credentials, memory, Room policy, or formal file application.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from private_ai_terminal.api.config import Settings

_SAFE_WSL_NAME = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_DEFAULT_WSL_PATH = "/home/administrator/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


@dataclass(frozen=True, slots=True)
class WslEngineLaunchPlan:
    command: tuple[str, ...]
    host_workspace_root: str
    sidecar_workspace_root: str
    distribution: str | None
    user: str | None
    engine_path: str
    transport: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "transport": self.transport,
            "distribution": self.distribution,
            "user": self.user,
            "engine_path": (
                Path(self.engine_path).name if self.transport == "explicit_command" else self.engine_path
            ),
            "host_workspace_root": self.host_workspace_root,
            "sidecar_workspace_root": self.sidecar_workspace_root,
            "command_executable": Path(self.command[0]).name,
            "command_argument_count": max(0, len(self.command) - 1),
            "command_source": (
                "settings_explicit_json" if self.transport == "explicit_command" else "managed_wsl_engine"
            ),
            "credential_inheritance": "blocked",
            "process_transport": "stdio_no_shell",
        }


def windows_path_to_wsl(raw: str | Path) -> str:
    """Translate a local drive path without invoking a shell or `wslpath`.

    This handles the local-drive workspaces used by the Windows backend and keeps
    Unicode path segments intact. UNC, device, and already-WSL paths are rejected
    instead of guessed.
    """

    text = str(raw)
    if text.startswith("/"):
        path = PurePosixPath(text)
        if not path.is_absolute():
            raise ValueError("WSL workspace path must be absolute.")
        return str(path)

    path = PureWindowsPath(text)
    drive = path.drive
    if not drive or not re.fullmatch(r"[A-Za-z]:", drive):
        raise ValueError("Only local Windows drive-letter workspaces can be bridged to WSL in M33.")
    parts = path.parts[1:]
    suffix = "/".join(part.replace("\\", "/") for part in parts)
    prefix = f"/mnt/{drive[0].lower()}"
    return prefix if not suffix else f"{prefix}/{suffix}"


def _parse_explicit_command(raw: str) -> tuple[str, ...]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("PTA_CLI_SIDECAR_COMMAND must be a JSON array of command arguments.") from exc
    if not isinstance(value, list) or not value or not all(isinstance(item, str) and item for item in value):
        raise ValueError("PTA_CLI_SIDECAR_COMMAND must be a non-empty JSON string array.")
    return tuple(value)


def build_wsl_engine_launch(settings: Settings, workspace_root: str | Path) -> WslEngineLaunchPlan:
    host_root = str(Path(workspace_root).resolve())
    if settings.cli_sidecar_command.strip():
        command = _parse_explicit_command(settings.cli_sidecar_command)
        return WslEngineLaunchPlan(
            command=command,
            host_workspace_root=host_root,
            sidecar_workspace_root=host_root,
            distribution=None,
            user=None,
            engine_path=command[-1],
            transport="explicit_command",
        )

    if os.name != "nt":
        raise RuntimeError("The default M33 WSL bridge can only launch from the Windows backend.")

    distribution = settings.cli_wsl_distribution.strip()
    user = settings.cli_wsl_user.strip()
    engine_path = settings.cli_wsl_engine_path.strip()
    if not _SAFE_WSL_NAME.fullmatch(distribution):
        raise ValueError("PTA_CLI_WSL_DISTRIBUTION contains unsupported characters.")
    if not _SAFE_WSL_NAME.fullmatch(user):
        raise ValueError("PTA_CLI_WSL_USER contains unsupported characters.")
    engine = PurePosixPath(engine_path)
    if not engine.is_absolute() or ".." in engine.parts:
        raise ValueError("PTA_CLI_WSL_ENGINE_PATH must be an absolute safe WSL path.")

    wsl = shutil.which("wsl.exe") or shutil.which("wsl")
    if not wsl:
        system_root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
        candidate = Path(system_root or r"C:\Windows") / "System32" / "wsl.exe"
        if candidate.is_file():
            wsl = str(candidate)
    if not wsl:
        raise RuntimeError("wsl.exe was not found on the Windows host.")

    sidecar_root = windows_path_to_wsl(host_root)
    command = (
        wsl,
        "-d",
        distribution,
        "-u",
        user,
        "--",
        "/usr/bin/env",
        f"HOME=/home/{user}",
        f"USER={user}",
        f"LOGNAME={user}",
        f"PATH={settings.cli_wsl_path or _DEFAULT_WSL_PATH}",
        "PTA_ENGINE_PROVIDER_MODE=external_orchestrator",
        "PTA_ENGINE_DIRECT_MODEL_CALLS=0",
        "PTA_ENGINE_UPSTREAM_AUTH=0",
        "PTA_ENGINE_TELEMETRY=0",
        "PTA_ENGINE_AUTO_UPDATE=0",
        "PTA_ENGINE_CLOUD_SESSIONS=0",
        "/usr/bin/setsid",
        "--wait",
        engine_path,
    )
    return WslEngineLaunchPlan(
        command=command,
        host_workspace_root=host_root,
        sidecar_workspace_root=sidecar_root,
        distribution=distribution,
        user=user,
        engine_path=engine_path,
        transport="wsl_stdio",
    )
