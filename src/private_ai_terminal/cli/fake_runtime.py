"""Deterministic fake CLI runtime used before the real sidecar is connected."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from private_ai_terminal.cli.contracts import (
    CLI_PROTOCOL_VERSION,
    CliChangeFile,
    CliChangeSet,
    CliEvent,
    CliEventType,
    CliPermissionDecision,
    CliPermissionKernel,
    CliPermissionRequest,
    CliRunMode,
    CliRunRequest,
    CliRunStatus,
    CliStopReason,
)
from private_ai_terminal.cli.policy import is_protected_path


@dataclass(slots=True)
class _FakeRunRecord:
    id: str
    request: CliRunRequest
    status: CliRunStatus = CliRunStatus.CREATED
    stop_reason: CliStopReason | None = None
    permission_request: CliPermissionRequest | None = None
    permission_decision: CliPermissionDecision | None = None
    events: list[CliEvent] = field(default_factory=list)
    change_set: CliChangeSet | None = None
    final_text: str = ""
    error_code: str | None = None


class FakeCliPermissionKernel:
    """Small policy test double; production decisions remain backend-owned."""

    def __init__(self) -> None:
        self.permission_log: list[CliPermissionRequest] = []
        self.confirmations: list[dict[str, str | None]] = []

    def decide(self, request: CliPermissionRequest) -> CliPermissionDecision:
        self.permission_log.append(request)
        if request.relative_path and is_protected_path(request.relative_path):
            return CliPermissionDecision.DENY
        if request.operation == "workspace.read":
            return CliPermissionDecision.ALLOW_ONCE
        if request.operation in {"workspace.write", "command.execute"}:
            return CliPermissionDecision.CONFIRM
        return CliPermissionDecision.DENY

    def confirm(self, request: CliPermissionRequest, *, actor_id: str | None = None) -> CliPermissionDecision:
        self.confirmations.append({"run_id": request.run_id, "actor_id": actor_id})
        if request.relative_path and is_protected_path(request.relative_path):
            return CliPermissionDecision.DENY
        return CliPermissionDecision.ALLOW_ONCE


class FakeCliRuntime:
    """In-memory runtime that exercises lifecycle, permission, diff, and cancel contracts.

    It never starts a subprocess and never reads or writes workspace files.
    """

    def __init__(self, permission_kernel: CliPermissionKernel) -> None:
        self._permission_kernel = permission_kernel
        self._runs: dict[str, _FakeRunRecord] = {}

    def capabilities(self) -> dict[str, Any]:
        return {
            "protocol_version": CLI_PROTOCOL_VERSION,
            "runtime_kind": "fake",
            "real_process_started": False,
            "workspace_files_touched": False,
            "supports": {
                "read_only": True,
                "propose_change": True,
                "cancel": True,
                "structured_events": True,
                "single_use_permissions": True,
                "change_sets": True,
            },
        }

    def start(self, request: CliRunRequest) -> dict[str, Any]:
        run_id = uuid4().hex
        record = _FakeRunRecord(id=run_id, request=request)
        self._runs[run_id] = record
        record.status = CliRunStatus.RUNNING
        self._emit(record, CliEventType.CAPABILITY_SNAPSHOT, self.capabilities())
        self._emit(
            record,
            CliEventType.RUN_STARTED,
            {
                "mode": request.mode.value,
                "task": request.task,
                "workspace_root": request.workspace_root,
            },
        )

        operation = "workspace.write" if request.mode == CliRunMode.PROPOSE_CHANGE else "workspace.read"
        relative_path = request.proposed_relative_path if request.mode == CliRunMode.PROPOSE_CHANGE else None
        permission_request = CliPermissionRequest(
            run_id=run_id,
            resource_type="cli_workspace",
            operation=operation,
            workspace_root=request.workspace_root,
            relative_path=relative_path,
            reason="The runtime must receive a backend decision before using a tool.",
            metadata={"mode": request.mode.value},
        )
        record.permission_request = permission_request
        self._emit(record, CliEventType.PERMISSION_REQUESTED, permission_request.to_dict())

        decision = self._permission_kernel.decide(permission_request)
        record.permission_decision = decision
        if decision == CliPermissionDecision.DENY:
            self._finish_denied(record)
        elif decision == CliPermissionDecision.CONFIRM:
            record.status = CliRunStatus.AWAITING_CONFIRMATION
            self._emit(
                record,
                CliEventType.PERMISSION_AWAITING_USER,
                {"decision": decision.value, "operation": operation},
            )
        elif request.mode == CliRunMode.LONG_RUNNING:
            self._emit(record, CliEventType.PERMISSION_RESOLVED, {"decision": decision.value})
            self._emit(
                record,
                CliEventType.AGENT_THOUGHT_DELTA,
                {"text": "Fake long-running task is active and can be cancelled."},
            )
        else:
            self._emit(record, CliEventType.PERMISSION_RESOLVED, {"decision": decision.value})
            self._complete_read_only(record)
        return self.get_run(run_id)

    def confirm(self, run_id: str, *, actor_id: str | None = None) -> dict[str, Any]:
        record = self._require(run_id)
        if record.status == CliRunStatus.COMPLETED:
            return self.get_run(run_id)
        if record.status != CliRunStatus.AWAITING_CONFIRMATION or record.permission_request is None:
            raise ValueError("CLI run is not awaiting confirmation.")
        decision = self._permission_kernel.confirm(record.permission_request, actor_id=actor_id)
        record.permission_decision = decision
        self._emit(
            record,
            CliEventType.PERMISSION_RESOLVED,
            {"decision": decision.value, "actor_id": actor_id},
        )
        if decision == CliPermissionDecision.DENY:
            self._finish_denied(record)
        elif record.request.mode == CliRunMode.PROPOSE_CHANGE:
            self._complete_proposed_change(record)
        else:
            self._complete_read_only(record)
        return self.get_run(run_id)

    def reject(self, run_id: str, *, actor_id: str | None = None) -> dict[str, Any]:
        record = self._require(run_id)
        if record.status in {CliRunStatus.CANCELLED, CliRunStatus.COMPLETED, CliRunStatus.FAILED}:
            return self.get_run(run_id)
        record.status = CliRunStatus.CANCELLED
        record.stop_reason = CliStopReason.PERMISSION_DENIED
        record.permission_decision = CliPermissionDecision.DENY
        self._emit(
            record,
            CliEventType.PERMISSION_RESOLVED,
            {"decision": CliPermissionDecision.DENY.value, "actor_id": actor_id},
        )
        self._emit(
            record,
            CliEventType.RUN_CANCELLED,
            {"stop_reason": record.stop_reason.value},
        )
        return self.get_run(run_id)

    def cancel(self, run_id: str) -> dict[str, Any]:
        record = self._require(run_id)
        if record.status in {CliRunStatus.CANCELLED, CliRunStatus.COMPLETED, CliRunStatus.FAILED}:
            return self.get_run(run_id)
        record.status = CliRunStatus.CANCELLED
        record.stop_reason = CliStopReason.CANCELLED
        self._emit(
            record,
            CliEventType.RUN_CANCELLED,
            {"stop_reason": CliStopReason.CANCELLED.value},
        )
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any]:
        record = self._require(run_id)
        return {
            "id": record.id,
            "protocol_version": CLI_PROTOCOL_VERSION,
            "runtime_kind": "fake",
            "status": record.status.value,
            "stop_reason": record.stop_reason.value if record.stop_reason else None,
            "permission_decision": record.permission_decision.value if record.permission_decision else None,
            "request": {
                "task": record.request.task,
                "workspace_root": record.request.workspace_root,
                "mode": record.request.mode.value,
                "proposed_relative_path": record.request.proposed_relative_path,
                "metadata": record.request.metadata,
            },
            "final_text": record.final_text,
            "error_code": record.error_code,
            "change_set": record.change_set.to_dict() if record.change_set else None,
            "event_count": len(record.events),
        }

    def list_events(self, run_id: str) -> list[dict[str, Any]]:
        record = self._require(run_id)
        return [event.to_dict() for event in record.events]

    def _complete_read_only(self, record: _FakeRunRecord) -> None:
        record.final_text = "Fake runtime completed a read-only analysis without touching workspace files."
        self._emit(record, CliEventType.AGENT_MESSAGE_DELTA, {"text": record.final_text})
        record.status = CliRunStatus.COMPLETED
        record.stop_reason = CliStopReason.END_TURN
        self._emit(record, CliEventType.RUN_COMPLETED, {"stop_reason": record.stop_reason.value})

    def _complete_proposed_change(self, record: _FakeRunRecord) -> None:
        relative_path = record.request.proposed_relative_path.replace("\\", "/")
        old_line = "return a - b"
        new_line = "return a + b"
        unified_diff = (
            f"--- a/{relative_path}\n"
            f"+++ b/{relative_path}\n"
            "@@ -1 +1 @@\n"
            f"-{old_line}\n"
            f"+{new_line}\n"
        )
        change_file = CliChangeFile(
            relative_path=relative_path,
            operation="modify",
            before_sha256=hashlib.sha256((old_line + "\n").encode("utf-8")).hexdigest(),
            after_sha256=hashlib.sha256((new_line + "\n").encode("utf-8")).hexdigest(),
            unified_diff=unified_diff,
        )
        change_set = CliChangeSet(
            id=uuid4().hex,
            run_id=record.id,
            status="proposed",
            files=(change_file,),
            unified_diff=unified_diff,
            metadata={
                "requires_backend_review": True,
                "applied_to_workspace": False,
                "formal_target_modified": False,
            },
        )
        record.change_set = change_set
        self._emit(record, CliEventType.CHANGE_SET_PROPOSED, change_set.to_dict())
        record.final_text = "Fake runtime proposed one reviewable change set; no file was modified."
        self._emit(record, CliEventType.AGENT_MESSAGE_DELTA, {"text": record.final_text})
        record.status = CliRunStatus.COMPLETED
        record.stop_reason = CliStopReason.END_TURN
        self._emit(record, CliEventType.RUN_COMPLETED, {"stop_reason": record.stop_reason.value})

    def _finish_denied(self, record: _FakeRunRecord) -> None:
        record.status = CliRunStatus.FAILED
        record.stop_reason = CliStopReason.PERMISSION_DENIED
        record.error_code = "PTA-CLI-PERMISSION-0403"
        self._emit(
            record,
            CliEventType.PERMISSION_RESOLVED,
            {"decision": CliPermissionDecision.DENY.value},
        )
        self._emit(
            record,
            CliEventType.RUN_FAILED,
            {
                "stop_reason": record.stop_reason.value,
                "error_code": record.error_code,
            },
        )

    def _emit(self, record: _FakeRunRecord, event_type: CliEventType, payload: dict[str, Any]) -> None:
        record.events.append(
            CliEvent(
                protocol_version=CLI_PROTOCOL_VERSION,
                run_id=record.id,
                sequence=len(record.events) + 1,
                event_type=event_type,
                payload=payload,
            )
        )

    def _require(self, run_id: str) -> _FakeRunRecord:
        try:
            return self._runs[run_id]
        except KeyError as exc:
            raise KeyError(f"Unknown CLI run: {run_id}") from exc

