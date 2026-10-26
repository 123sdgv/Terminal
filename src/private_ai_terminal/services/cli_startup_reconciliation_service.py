"""Fail-closed reconciliation for durable CLI records after backend restart."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.cli.runtime_registry import GLOBAL_CLI_RUNTIME_REGISTRY
from private_ai_terminal.services.database_service import DatabaseService

_RECONCILE_CODE = "PTA-CLI-RECOVERY-1001"
_TRANSIENT_RUNS = {"created", "starting", "running", "awaiting_confirmation"}
_TRANSIENT_TASKS = {"preparing", "running", "awaiting_confirmation"}


def _collect_pages(fetch: Callable[[int], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = fetch(offset)
        items.extend(page)
        if len(page) < 500:
            return items
        offset += len(page)


class CliStartupReconciliationService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def reconcile(self) -> dict[str, Any]:
        database = DatabaseService(self._settings).status()
        if not database.get("database_exists") or not database.get("is_latest"):
            return {
                "status": "skipped",
                "reason": "database_not_ready",
                "database": database,
                "authority_grant": False,
            }
        now = utc_now()
        session_ids: list[str] = []
        run_ids: list[str] = []
        task_ids: list[str] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.cli_sessions is not None
            assert uow.cli_runs is not None
            assert uow.cli_orchestrator_tasks is not None
            assert uow.audit_logs is not None
            active_sessions = _collect_pages(
                lambda offset: uow.cli_sessions.list(status="active", limit=500, offset=offset)
            )
            for session in active_sessions:
                session_id = str(session["id"])
                if GLOBAL_CLI_RUNTIME_REGISTRY.get(
                    database_path=self._settings.database_path, session_id=session_id
                ) is not None:
                    continue
                session_ids.append(session_id)
                uow.cli_sessions.update_status_and_metadata(
                    str(session["id"]),
                    status="failed",
                    end=True,
                    metadata={
                        "startup_reconciled": True,
                        "recovery_reason": "backend_restart_live_handle_lost",
                        "recovery_code": _RECONCILE_CODE,
                        "reconciled_at": now,
                        "previous_status": session["status"],
                    },
                )
            transient_runs = []
            for status in sorted(_TRANSIENT_RUNS):
                transient_runs.extend(
                    _collect_pages(
                        lambda offset, status=status: uow.cli_runs.list(
                            status=status, limit=500, offset=offset
                        )
                    )
                )
            affected_sessions = set(session_ids)
            for run in transient_runs:
                if str(run.get("session_id") or "") not in affected_sessions:
                    continue
                run_ids.append(str(run["id"]))
                uow.cli_runs.update_status_and_metadata(
                    str(run["id"]),
                    status="failed",
                    stop_reason="backend_restart",
                    error_code=_RECONCILE_CODE,
                    error_message="The backend restarted and the live CLI runtime handle was lost.",
                    metadata={
                        "startup_reconciled": True,
                        "recovery_reason": "backend_restart_live_handle_lost",
                        "recovery_code": _RECONCILE_CODE,
                        "reconciled_at": now,
                        "previous_status": run["status"],
                    },
                )
            transient_tasks = []
            for status in sorted(_TRANSIENT_TASKS):
                transient_tasks.extend(
                    _collect_pages(
                        lambda offset, status=status: uow.cli_orchestrator_tasks.list(
                            status=status, limit=500, offset=offset
                        )
                    )
                )
            affected_runs = set(run_ids)
            for task in transient_tasks:
                if str(task.get("cli_session_id") or "") not in affected_sessions and str(
                    task.get("cli_run_id") or ""
                ) not in affected_runs:
                    continue
                task_ids.append(str(task["id"]))
                uow.cli_orchestrator_tasks.update_runtime_links(
                    str(task["id"]),
                    status="failed",
                    metadata={
                        "startup_reconciled": True,
                        "recovery_reason": "backend_restart_live_handle_lost",
                        "recovery_code": _RECONCILE_CODE,
                        "reconciled_at": now,
                        "previous_status": task["status"],
                    },
                )
            if session_ids or run_ids or task_ids:
                uow.audit_logs.insert_event(
                    log_type="tool_log",
                    action_type="cli.startup.reconcile",
                    event_name="cli.startup.reconciled.v1",
                    actor_type="system",
                    target_type="cli_runtime",
                    risk_level="green",
                    decision="allow",
                    privacy_level="redacted_snapshot",
                    status="success",
                    reason="Durable transient CLI records were failed closed after backend restart.",
                    output_data={
                        "session_count": len(session_ids),
                        "run_count": len(run_ids),
                        "task_count": len(task_ids),
                    },
                    metadata={"authority_grant": False, "formal_workspace_write": False},
                )
            uow.commit()
        return {
            "status": "reconciled",
            "session_count": len(session_ids),
            "run_count": len(run_ids),
            "task_count": len(task_ids),
            "authority_grant": False,
        }
