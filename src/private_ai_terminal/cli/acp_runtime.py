"""Live provider-neutral ACP runtime used by the M33 backend bridge."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from private_ai_terminal.cli.acp_sidecar import AcpSidecarClient, AcpSidecarConfig, AcpSidecarResult
from private_ai_terminal.cli.contracts import (
    CLI_PROTOCOL_VERSION,
    CliPermissionDecision,
    CliPermissionRequest,
    CliRunMode,
    CliRunRequest,
    CliRunStatus,
)
from private_ai_terminal.cli.policy import DefaultCliPermissionKernel


@dataclass(slots=True)
class _LiveAcpRun:
    id: str
    request: CliRunRequest
    client: AcpSidecarClient
    cancel_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    result: AcpSidecarResult | None = None
    status: CliRunStatus = CliRunStatus.STARTING
    permission_decision: CliPermissionDecision | None = None
    lock: threading.RLock = field(default_factory=threading.RLock)


class AcpSidecarRuntime:
    """Session-scoped runtime whose individual ACP processes are run-scoped.

    Every run starts a fresh process with a sanitized environment. The durable
    session/run/event/change-set records remain owned by the backend database.
    """

    def __init__(self, config: AcpSidecarConfig, permission_kernel: DefaultCliPermissionKernel) -> None:
        self._config = config
        self._permission_kernel = permission_kernel
        self._runs: dict[str, _LiveAcpRun] = {}
        self._lock = threading.RLock()

    def capabilities(self) -> dict[str, Any]:
        return {
            "protocol_version": CLI_PROTOCOL_VERSION,
            "runtime_kind": "acp_sidecar",
            "real_process_started": False,
            "provider_subscription_required": False,
            "authentication_required": False,
            "direct_model_calls": False,
            "backend_controls_permissions": True,
            "workspace_files_applied": False,
            "supports": {
                "describe": True,
                "list_workspace": True,
                "read_file": True,
                "propose_patch": True,
                "cancel": True,
                "timeout": True,
                "structured_events": True,
                "single_use_permissions": True,
                "change_sets": True,
            },
        }

    def start(self, request: CliRunRequest) -> dict[str, Any]:
        if request.orchestrator is None:
            raise ValueError("The M33 ACP runtime requires a validated external-orchestrator action.")
        run_id = uuid4().hex
        holder: dict[str, _LiveAcpRun] = {}

        def decide(permission: CliPermissionRequest) -> CliPermissionDecision:
            record = holder["record"]
            decision = self._permission_kernel.decide(permission)
            # Generating a patch proposal is not a formal write. The resulting
            # Change Set still enters Pending Changes and cannot be applied in M33.
            if (
                decision == CliPermissionDecision.CONFIRM
                and permission.operation == "workspace.patch"
                and record.request.mode == CliRunMode.PROPOSE_CHANGE
            ):
                decision = CliPermissionDecision.ALLOW_ONCE
            with record.lock:
                record.permission_decision = decision
            return decision

        client = AcpSidecarClient(self._config, decide)
        record = _LiveAcpRun(id=run_id, request=request, client=client)
        holder["record"] = record
        with self._lock:
            self._runs[run_id] = record

        thread = threading.Thread(
            target=self._execute,
            args=(record,),
            name=f"pta-cli-acp-{run_id[:8]}",
            daemon=True,
        )
        record.thread = thread
        thread.start()
        return self.get_run(run_id)

    def _execute(self, record: _LiveAcpRun) -> None:
        with record.lock:
            record.status = CliRunStatus.RUNNING
        result = record.client.execute(
            record.request,
            cancel_event=record.cancel_event,
            run_id=record.id,
        )
        with record.lock:
            record.result = result
            try:
                record.status = CliRunStatus(result.status)
            except ValueError:
                record.status = CliRunStatus.FAILED

    def confirm(self, run_id: str, *, actor_id: str | None = None) -> dict[str, Any]:
        self._require(run_id)
        raise ValueError(
            "M33 does not apply formal Change Sets. Review and approval remain in Pending Changes."
        )

    def reject(self, run_id: str, *, actor_id: str | None = None) -> dict[str, Any]:
        record = self._require(run_id)
        record.cancel_event.set()
        record.client.request_cancel()
        self._wait_for_terminal(record, timeout=2.0)
        return self.get_run(run_id)

    def cancel(self, run_id: str) -> dict[str, Any]:
        record = self._require(run_id)
        with record.lock:
            if record.result is not None:
                return self.get_run(run_id)
        record.cancel_event.set()
        record.client.request_cancel()
        self._wait_for_terminal(record, timeout=3.0)
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any]:
        record = self._require(run_id)
        with record.lock:
            result = record.result
            status = record.status
            permission_decision = record.permission_decision
        if result is not None:
            return self._result_snapshot(record, result)
        return {
            "id": record.id,
            "protocol_version": CLI_PROTOCOL_VERSION,
            "runtime_kind": "acp_sidecar",
            "status": status.value,
            "stop_reason": None,
            "permission_decision": permission_decision.value if permission_decision else None,
            "request": self._request_snapshot(record.request),
            "final_text": record.client.current_text(),
            "error_code": None,
            "error_message": None,
            "provider_session_id": None,
            "process_exit_code": None,
            "forced_kill": False,
            "process_group_isolated": False,
            "process_tree_cleanup_attempted": False,
            "stderr_lines": [],
            "change_set": None,
        }

    def list_events(self, run_id: str) -> list[dict[str, Any]]:
        record = self._require(run_id)
        with record.lock:
            if record.result is not None:
                return list(record.result.events)
        return record.client.current_events()

    def shutdown(self) -> None:
        with self._lock:
            records = list(self._runs.values())
        for record in records:
            with record.lock:
                if record.result is not None:
                    continue
            record.cancel_event.set()
            record.client.request_cancel()
        deadline = time.monotonic() + 3.0
        for record in records:
            remaining = max(0.0, deadline - time.monotonic())
            thread = record.thread
            if thread is not None:
                thread.join(timeout=remaining)

    def _wait_for_terminal(self, record: _LiveAcpRun, *, timeout: float) -> None:
        thread = record.thread
        if thread is not None:
            thread.join(timeout=timeout)

    def _require(self, run_id: str) -> _LiveAcpRun:
        with self._lock:
            try:
                return self._runs[run_id]
            except KeyError as exc:
                raise KeyError(run_id) from exc

    def _result_snapshot(self, record: _LiveAcpRun, result: AcpSidecarResult) -> dict[str, Any]:
        return {
            "id": result.run_id,
            "protocol_version": CLI_PROTOCOL_VERSION,
            "runtime_kind": "acp_sidecar",
            "status": result.status,
            "stop_reason": result.stop_reason,
            "permission_decision": (
                record.permission_decision.value if record.permission_decision else None
            ),
            "request": self._request_snapshot(record.request),
            "final_text": result.final_text,
            "error_code": result.error_code,
            "error_message": result.error_message,
            "provider_session_id": result.provider_session_id,
            "process_exit_code": result.process_exit_code,
            "forced_kill": result.forced_kill,
            "process_group_isolated": result.process_group_isolated,
            "process_tree_cleanup_attempted": result.process_tree_cleanup_attempted,
            "stderr_lines": list(result.stderr_lines),
            "change_set": result.change_set,
        }

    def _request_snapshot(self, request: CliRunRequest) -> dict[str, Any]:
        metadata = dict(request.metadata)
        if request.orchestrator is not None:
            metadata["orchestrator_action"] = request.orchestrator.to_dict()
        return {
            "task": request.task,
            "workspace_root": request.workspace_root,
            "mode": request.mode.value,
            "proposed_relative_path": request.proposed_relative_path,
            "metadata": metadata,
        }
