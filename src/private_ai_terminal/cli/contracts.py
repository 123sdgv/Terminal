"""Versioned contracts for a controlled CLI sidecar runtime."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

CLI_PROTOCOL_VERSION = "pta.cli.v1"
CLI_ORCHESTRATOR_PROTOCOL_VERSION = "pta.cli.orchestrator.v1"


class CliRuntimeKind(StrEnum):
    FAKE = "fake"
    ACP_SIDECAR = "acp_sidecar"


class CliRunMode(StrEnum):
    READ_ONLY = "read_only"
    PROPOSE_CHANGE = "propose_change"
    LONG_RUNNING = "long_running"


class CliRunStatus(StrEnum):
    CREATED = "created"
    STARTING = "starting"
    RUNNING = "running"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class CliStopReason(StrEnum):
    END_TURN = "end_turn"
    CANCELLED = "cancelled"
    PERMISSION_DENIED = "permission_denied"
    TIMEOUT = "timeout"
    PROCESS_EXITED = "process_exited"
    ERROR = "error"


class CliPermissionDecision(StrEnum):
    ALLOW_ONCE = "allow_once"
    CONFIRM = "confirm"
    DENY = "deny"


class CliEventType(StrEnum):
    CAPABILITY_SNAPSHOT = "capability.snapshot"
    PROCESS_STARTED = "process.started"
    PROCESS_EXITED = "process.exited"
    RUNTIME_CHECKPOINT = "runtime.checkpoint"
    RUN_STARTED = "run.started"
    PERMISSION_REQUESTED = "permission.requested"
    PERMISSION_AWAITING_USER = "permission.awaiting_user"
    PERMISSION_RESOLVED = "permission.resolved"
    TOOL_CALL_STARTED = "tool_call.started"
    TOOL_CALL_UPDATED = "tool_call.updated"
    AGENT_THOUGHT_DELTA = "agent.thought.delta"
    AGENT_MESSAGE_DELTA = "agent.message.delta"
    CHANGE_SET_PROPOSED = "change_set.proposed"
    RUN_COMPLETED = "run.completed"
    RUN_CANCELLED = "run.cancelled"
    RUN_FAILED = "run.failed"


class CliOrchestratorAction(StrEnum):
    DESCRIBE = "describe"
    LIST_WORKSPACE = "list_workspace"
    READ_FILE = "read_file"
    PROPOSE_PATCH = "propose_patch"
    LONG_RUNNING = "long_running"


@dataclass(frozen=True, slots=True)
class CliOrchestratorRequest:
    """Provider-neutral instruction supplied by the Private AI orchestrator.

    The sidecar receives this structured envelope instead of a user-authored prompt.
    It contains no provider credentials, memory, Core AI identity, or Room data.
    """

    action: CliOrchestratorAction
    relative_path: str | None = None
    unified_diff: str | None = None
    max_entries: int | None = None
    max_bytes: int | None = None

    def __post_init__(self) -> None:
        if self.action == CliOrchestratorAction.LIST_WORKSPACE:
            value = 200 if self.max_entries is None else self.max_entries
            if value < 1 or value > 5_000:
                raise ValueError("CLI max_entries must be between 1 and 5000.")
        if self.action == CliOrchestratorAction.READ_FILE:
            self._validate_relative_path(required=True)
            value = 65_536 if self.max_bytes is None else self.max_bytes
            if value < 1 or value > 1_048_576:
                raise ValueError("CLI max_bytes must be between 1 and 1048576.")
        if self.action == CliOrchestratorAction.PROPOSE_PATCH:
            self._validate_relative_path(required=True)
            diff = self.unified_diff or ""
            if not diff or len(diff.encode("utf-8")) > 1_048_576:
                raise ValueError("CLI unified_diff must contain 1..=1048576 UTF-8 bytes.")
        if self.action in {CliOrchestratorAction.DESCRIBE, CliOrchestratorAction.LONG_RUNNING}:
            if self.relative_path is not None or self.unified_diff is not None:
                raise ValueError("This CLI orchestrator action does not accept a path or diff.")

    def _validate_relative_path(self, *, required: bool) -> None:
        raw = self.relative_path
        if raw is None:
            if required:
                raise ValueError("CLI relative_path is required for this action.")
            return
        normalized = raw.replace("\\", "/")
        path = PurePosixPath(normalized)
        if not normalized or path.is_absolute() or ".." in path.parts:
            raise ValueError("CLI relative_path must stay inside the authorized workspace.")

    def to_prompt(self, *, request_id: str) -> str:
        if not request_id.strip() or len(request_id) > 128:
            raise ValueError("CLI orchestrator request_id must contain 1..=128 characters.")
        payload: dict[str, Any] = {
            "protocol_version": CLI_ORCHESTRATOR_PROTOCOL_VERSION,
            "request_id": request_id,
            "action": self.action.value,
        }
        if self.max_entries is not None:
            payload["max_entries"] = self.max_entries
        if self.relative_path is not None:
            payload["relative_path"] = self.relative_path.replace("\\", "/")
        if self.max_bytes is not None:
            payload["max_bytes"] = self.max_bytes
        if self.unified_diff is not None:
            payload["unified_diff"] = self.unified_diff
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.value,
            "relative_path": self.relative_path,
            "unified_diff": self.unified_diff,
            "max_entries": self.max_entries,
            "max_bytes": self.max_bytes,
        }


@dataclass(frozen=True, slots=True)
class CliRunRequest:
    task: str
    workspace_root: str
    mode: CliRunMode = CliRunMode.READ_ONLY
    proposed_relative_path: str = "example.txt"
    metadata: dict[str, Any] = field(default_factory=dict)
    orchestrator: CliOrchestratorRequest | None = None

    def __post_init__(self) -> None:
        if not self.task.strip():
            raise ValueError("CLI task must not be empty.")
        root = Path(self.workspace_root)
        if not root.is_absolute():
            raise ValueError("CLI workspace_root must be an absolute path.")
        normalized = self.proposed_relative_path.replace("\\", "/")
        relative = PurePosixPath(normalized)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("CLI proposed_relative_path must stay inside the workspace.")
        if not relative.parts:
            raise ValueError("CLI proposed_relative_path must not be empty.")
        if self.orchestrator is not None:
            if self.orchestrator.action == CliOrchestratorAction.PROPOSE_PATCH and self.mode != CliRunMode.PROPOSE_CHANGE:
                raise ValueError("CLI propose_patch requires propose_change mode.")
            if self.orchestrator.action == CliOrchestratorAction.LONG_RUNNING and self.mode != CliRunMode.LONG_RUNNING:
                raise ValueError("CLI long_running action requires long_running mode.")


@dataclass(frozen=True, slots=True)
class CliSessionRequest:
    workspace_root: str
    caller_space_id: str | None = None
    runtime_kind: CliRuntimeKind = CliRuntimeKind.FAKE
    capability_manifest: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        root = Path(self.workspace_root)
        if not root.is_absolute():
            raise ValueError("CLI session workspace_root must be an absolute path.")


@dataclass(frozen=True, slots=True)
class CliPermissionRequest:
    run_id: str
    resource_type: str
    operation: str
    workspace_root: str
    relative_path: str | None = None
    reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class CliChangeFile:
    relative_path: str
    operation: str
    before_sha256: str | None
    after_sha256: str | None
    unified_diff: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class CliChangeSet:
    id: str
    run_id: str
    status: str
    files: tuple[CliChangeFile, ...]
    unified_diff: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["files"] = [item.to_dict() for item in self.files]
        return data


@dataclass(frozen=True, slots=True)
class CliEvent:
    protocol_version: str
    run_id: str
    sequence: int
    event_type: CliEventType
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol_version": self.protocol_version,
            "run_id": self.run_id,
            "sequence": self.sequence,
            "event_type": self.event_type.value,
            "payload": self.payload,
        }


class CliPermissionKernel(Protocol):
    """Backend-owned permission boundary used by every CLI runtime."""

    def decide(self, request: CliPermissionRequest) -> CliPermissionDecision:
        """Classify a requested operation without trusting the sidecar."""

    def confirm(self, request: CliPermissionRequest, *, actor_id: str | None = None) -> CliPermissionDecision:
        """Resolve an explicit user confirmation as a single-use grant."""


class CliRuntime(Protocol):
    """Small runtime abstraction shared by fake and ACP sidecar implementations."""

    def capabilities(self) -> dict[str, Any]:
        """Return a non-secret capability snapshot."""

    def start(self, request: CliRunRequest) -> dict[str, Any]:
        """Start a run and return its current state."""

    def confirm(self, run_id: str, *, actor_id: str | None = None) -> dict[str, Any]:
        """Confirm the single pending permission for a run."""

    def reject(self, run_id: str, *, actor_id: str | None = None) -> dict[str, Any]:
        """Reject the pending permission for a run."""

    def cancel(self, run_id: str) -> dict[str, Any]:
        """Cancel a run idempotently."""

    def get_run(self, run_id: str) -> dict[str, Any]:
        """Return a serializable run snapshot."""

    def list_events(self, run_id: str) -> list[dict[str, Any]]:
        """Return normalized protocol events in sequence order."""
