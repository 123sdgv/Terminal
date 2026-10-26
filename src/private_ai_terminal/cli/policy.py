"""Backend-owned CLI permission policy helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from private_ai_terminal.cli.contracts import (
    CliPermissionDecision,
    CliPermissionRequest,
)

PROTECTED_PATH_PARTS = {
    ".env",
    ".git",
    ".venv",
    "auth.json",
    "credentials.json",
    "data",
    "private_ai_terminal.sqlite3",
    "secure_store",
}


@dataclass(slots=True)
class DefaultCliPermissionKernel:
    """Conservative first-version policy.

    The runtime can receive one-off read grants. Writes and commands require an
    explicit user confirmation. Protected paths are always denied.
    """

    workspace_root: str
    permission_log: list[CliPermissionRequest] = field(default_factory=list)
    confirmations: list[dict[str, str | None]] = field(default_factory=list)

    def decide(self, request: CliPermissionRequest) -> CliPermissionDecision:
        self.permission_log.append(request)
        if Path(request.workspace_root).resolve() != Path(self.workspace_root).resolve():
            return CliPermissionDecision.DENY
        if request.relative_path and is_protected_path(request.relative_path):
            return CliPermissionDecision.DENY
        if request.operation in {"workspace.read", "workspace.list", "workspace.search"}:
            return CliPermissionDecision.ALLOW_ONCE
        if request.operation in {
            "workspace.write",
            "workspace.patch",
            "command.execute",
            "dependency.install",
            "network.access",
        }:
            return CliPermissionDecision.CONFIRM
        return CliPermissionDecision.DENY

    def confirm(self, request: CliPermissionRequest, *, actor_id: str | None = None) -> CliPermissionDecision:
        self.confirmations.append({"run_id": request.run_id, "actor_id": actor_id})
        if Path(request.workspace_root).resolve() != Path(self.workspace_root).resolve():
            return CliPermissionDecision.DENY
        if request.relative_path and is_protected_path(request.relative_path):
            return CliPermissionDecision.DENY
        return CliPermissionDecision.ALLOW_ONCE


def is_protected_path(relative_path: str) -> bool:
    normalized = relative_path.replace("\\", "/").lower()
    parts = PurePosixPath(normalized).parts
    return any(part in PROTECTED_PATH_PARTS for part in parts)
