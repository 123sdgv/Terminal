"""Persistence for M35 Chat Orchestrator controlled CLI tasks."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class CliOrchestratorTaskRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        request_id: str,
        conversation_id: str,
        branch_id: str,
        trigger_message_id: str | None,
        model_instance_id: str,
        core_ai_binding: str,
        context_build_record_id: str,
        context_plan_hash: str,
        context_snapshot_hash: str,
        context_resolved_hash: str,
        caller_space_id: str,
        project_id: str | None,
        scope_type: str,
        workspace_root: str,
        workspace_binding_source: str,
        runtime_kind: str,
        action: str,
        mode: str,
        task_summary: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        task_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO cli_orchestrator_tasks(
                id, request_id, conversation_id, branch_id, trigger_message_id,
                model_instance_id, core_ai_binding, context_build_record_id,
                context_plan_hash, context_snapshot_hash, context_resolved_hash,
                caller_space_id, project_id, scope_type, workspace_root,
                workspace_binding_source, runtime_kind, action, mode, task_summary,
                status, cli_session_id, cli_run_id, change_set_id,
                result_context_status, result_context_granted_at,
                result_context_granted_by, created_at, updated_at, finished_at,
                metadata_json
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                'preparing', NULL, NULL, NULL, 'blocked', NULL, NULL, ?, ?, NULL, ?
            )
            """,
            (
                task_id,
                request_id,
                conversation_id,
                branch_id,
                trigger_message_id,
                model_instance_id,
                core_ai_binding,
                context_build_record_id,
                context_plan_hash,
                context_snapshot_hash,
                context_resolved_hash,
                caller_space_id,
                project_id,
                scope_type,
                workspace_root,
                workspace_binding_source,
                runtime_kind,
                action,
                mode,
                task_summary,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(task_id)

    def get(self, task_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM cli_orchestrator_tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, task_id: str) -> dict[str, Any]:
        item = self.get(task_id)
        if item is None:
            raise KeyError(task_id)
        return item

    def list(
        self,
        *,
        conversation_id: str | None = None,
        caller_space_id: str | None = None,
        project_id: str | None = None,
        status: str | None = None,
        result_context_status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("conversation_id", conversation_id),
            ("caller_space_id", caller_space_id),
            ("project_id", project_id),
            ("status", status),
            ("result_context_status", result_context_status),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM cli_orchestrator_tasks
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def update_runtime_links(
        self,
        task_id: str,
        *,
        cli_session_id: str | None = None,
        cli_run_id: str | None = None,
        change_set_id: str | None = None,
        status: str | None = None,
        result_context_status: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = self.require(task_id)
        assignments = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        for column, value in (
            ("cli_session_id", cli_session_id),
            ("cli_run_id", cli_run_id),
            ("change_set_id", change_set_id),
            ("status", status),
            ("result_context_status", result_context_status),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if status in {"completed", "cancelled", "failed"}:
            assignments.append("finished_at = COALESCE(finished_at, ?)")
            params.append(utc_now())
        if metadata is not None:
            merged = {**(current.get("metadata") or {}), **metadata}
            ensure_json_serializable(merged)
            assignments.append("metadata_json = ?")
            params.append(to_json_text(merged))
        params.append(task_id)
        self._connection.execute(
            f"UPDATE cli_orchestrator_tasks SET {', '.join(assignments)} WHERE id = ?",
            params,
        )
        return self.require(task_id)

    def set_context_grant(
        self,
        task_id: str,
        *,
        status: str,
        actor_id: str | None,
    ) -> dict[str, Any]:
        now = utc_now()
        if status == "granted":
            self._connection.execute(
                """
                UPDATE cli_orchestrator_tasks
                SET result_context_status = 'granted', result_context_granted_at = ?,
                    result_context_granted_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, actor_id, now, task_id),
            )
        elif status == "revoked":
            self._connection.execute(
                """
                UPDATE cli_orchestrator_tasks
                SET result_context_status = 'revoked', updated_at = ?
                WHERE id = ?
                """,
                (now, task_id),
            )
        else:
            raise ValueError("Unsupported CLI result context grant status.")
        return self.require(task_id)

    def list_granted_for_context(
        self,
        *,
        conversation_id: str,
        core_ai_binding: str,
        task_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if not task_ids:
            return []
        safe_limit = max(1, min(limit, 20))
        clauses = [
            "conversation_id = ?",
            "core_ai_binding = ?",
            "result_context_status = 'granted'",
            "status = 'completed'",
        ]
        params: list[Any] = [conversation_id, core_ai_binding]
        if task_ids:
            selected = [str(value) for value in task_ids[:20]]
            placeholders = ",".join("?" for _ in selected)
            clauses.append(f"id IN ({placeholders})")
            params.extend(selected)
        rows = self._connection.execute(
            f"""
            SELECT * FROM cli_orchestrator_tasks
            WHERE {' AND '.join(clauses)}
            ORDER BY result_context_granted_at DESC, updated_at DESC
            LIMIT ?
            """,
            [*params, safe_limit],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
