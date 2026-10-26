"""Repositories for M31 controlled CLI runtime persistence."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class CliSessionRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        workspace_root: str,
        runtime_kind: str,
        caller_space_id: str | None = None,
        capability_manifest: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        readiness_report_id: str | None = None,
        status: str = "active",
    ) -> dict[str, Any]:
        ensure_json_serializable(capability_manifest or {})
        ensure_json_serializable(metadata or {})
        session_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO cli_sessions(
                id, caller_space_id, workspace_root, runtime_kind, status,
                capability_manifest_json, created_at, updated_at, ended_at, metadata_json, readiness_report_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
            """,
            (
                session_id,
                caller_space_id,
                workspace_root,
                runtime_kind,
                status,
                to_json_text(capability_manifest or {}),
                now,
                now,
                to_json_text(metadata or {}),
                readiness_report_id,
            ),
        )
        return self.require(session_id)

    def get(self, session_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM cli_sessions WHERE id = ?", (session_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, session_id: str) -> dict[str, Any]:
        item = self.get(session_id)
        if item is None:
            raise KeyError(session_id)
        return item

    def list(
        self,
        *,
        caller_space_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if caller_space_id is not None:
            clauses.append("caller_space_id = ?")
            params.append(caller_space_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM cli_sessions
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def end(self, session_id: str, *, status: str = "ended") -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            "UPDATE cli_sessions SET status = ?, ended_at = ?, updated_at = ? WHERE id = ?",
            (status, now, now, session_id),
        )
        return self.require(session_id)

    def update_status_and_metadata(
        self,
        session_id: str,
        *,
        status: str,
        metadata: dict[str, Any],
        end: bool = False,
    ) -> dict[str, Any]:
        current = self.require(session_id)
        merged = {**(current.get("metadata") or {}), **metadata}
        ensure_json_serializable(merged)
        now = utc_now()
        ended_at = now if end else current.get("ended_at")
        self._connection.execute(
            """
            UPDATE cli_sessions
            SET status = ?, metadata_json = ?, ended_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, to_json_text(merged), ended_at, now, session_id),
        )
        return self.require(session_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["capability_manifest"] = from_json_text(data.pop("capability_manifest_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class CliRunRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        run_id: str,
        session_id: str,
        task: str,
        mode: str,
        runtime_kind: str,
        status: str,
        proposed_relative_path: str,
        capability_invocation_id: str | None = None,
        capability_context_result_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        started_at = now if status not in {"created", "starting"} else None
        self._connection.execute(
            """
            INSERT INTO cli_runs(
                id, session_id, task, mode, runtime_kind, status, stop_reason,
                permission_decision, proposed_relative_path, provider_session_id,
                final_text, error_code, error_message, change_set_id,
                capability_invocation_id, capability_context_result_id,
                created_at, started_at, finished_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, NULL, '', NULL, NULL, NULL, ?, ?, ?, ?, NULL, ?, ?)
            """,
            (
                run_id,
                session_id,
                task,
                mode,
                runtime_kind,
                status,
                proposed_relative_path,
                capability_invocation_id,
                capability_context_result_id,
                now,
                started_at,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(run_id)

    def get(self, run_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM cli_runs WHERE id = ?", (run_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, run_id: str) -> dict[str, Any]:
        item = self.get(run_id)
        if item is None:
            raise KeyError(run_id)
        return item

    def list(
        self,
        *,
        session_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM cli_runs
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def update_snapshot(
        self,
        run_id: str,
        *,
        status: str,
        stop_reason: str | None,
        permission_decision: str | None,
        final_text: str,
        error_code: str | None,
        error_message: str | None = None,
        provider_session_id: str | None = None,
        change_set_id: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        finished_at = now if status in {"completed", "cancelled", "failed"} else None
        self._connection.execute(
            """
            UPDATE cli_runs
            SET status = ?, stop_reason = ?, permission_decision = ?, final_text = ?,
                error_code = ?, error_message = ?, provider_session_id = COALESCE(?, provider_session_id),
                change_set_id = COALESCE(?, change_set_id),
                started_at = COALESCE(started_at, ?), finished_at = COALESCE(?, finished_at), updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                stop_reason,
                permission_decision,
                final_text,
                error_code,
                error_message,
                provider_session_id,
                change_set_id,
                now,
                finished_at,
                now,
                run_id,
            ),
        )
        return self.require(run_id)

    def link_capability_receipt(
        self,
        run_id: str,
        *,
        invocation_id: str,
        context_result_id: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE cli_runs
            SET capability_invocation_id = ?,
                capability_context_result_id = COALESCE(?, capability_context_result_id),
                updated_at = ?
            WHERE id = ?
            """,
            (invocation_id, context_result_id, now, run_id),
        )
        return self.require(run_id)

    def link_context_result(self, run_id: str, context_result_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE cli_runs
            SET capability_context_result_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (context_result_id, now, run_id),
        )
        return self.require(run_id)

    def update_status_and_metadata(
        self,
        run_id: str,
        *,
        status: str,
        stop_reason: str | None,
        error_code: str | None,
        error_message: str | None,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        current = self.require(run_id)
        merged = {**(current.get("metadata") or {}), **metadata}
        ensure_json_serializable(merged)
        now = utc_now()
        finished_at = now if status in {"completed", "cancelled", "failed"} else current.get("finished_at")
        self._connection.execute(
            """
            UPDATE cli_runs
            SET status = ?, stop_reason = ?, error_code = ?, error_message = ?,
                metadata_json = ?, finished_at = COALESCE(?, finished_at), updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                stop_reason,
                error_code,
                error_message,
                to_json_text(merged),
                finished_at,
                now,
                run_id,
            ),
        )
        return self.require(run_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class CliEventRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def append(
        self,
        *,
        run_id: str,
        sequence: int,
        protocol_version: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        ensure_json_serializable(payload)
        event_id = new_id()
        self._connection.execute(
            """
            INSERT INTO cli_events(id, run_id, sequence, protocol_version, event_type, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, run_id, sequence, protocol_version, event_type, to_json_text(payload), utc_now()),
        )
        return self.require(event_id)

    def require(self, event_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM cli_events WHERE id = ?", (event_id,)).fetchone()
        if row is None:
            raise KeyError(event_id)
        return self._row_to_dict(row)

    def list_by_run(self, run_id: str, *, after_sequence: int = 0, limit: int = 1000) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM cli_events
            WHERE run_id = ? AND sequence > ?
            ORDER BY sequence ASC
            LIMIT ?
            """,
            (run_id, max(0, after_sequence), max(1, min(limit, 5000))),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def delete_by_run(self, run_id: str) -> None:
        self._connection.execute("DELETE FROM cli_events WHERE run_id = ?", (run_id,))

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["payload"] = from_json_text(data.pop("payload_json"))
        return data


class CliChangeSetRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        change_set_id: str,
        run_id: str,
        status: str,
        unified_diff: str,
        requires_backend_review: bool,
        applied_to_workspace: bool,
        formal_target_modified: bool,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO cli_change_sets(
                id, run_id, status, unified_diff, requires_backend_review,
                applied_to_workspace, formal_target_modified, pending_change_id,
                created_at, updated_at, confirmed_at, applied_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, NULL, NULL, ?)
            """,
            (
                change_set_id,
                run_id,
                status,
                unified_diff,
                int(requires_backend_review),
                int(applied_to_workspace),
                int(formal_target_modified),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(change_set_id)

    def get(self, change_set_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM cli_change_sets WHERE id = ?", (change_set_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def get_by_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM cli_change_sets WHERE run_id = ?", (run_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, change_set_id: str) -> dict[str, Any]:
        item = self.get(change_set_id)
        if item is None:
            raise KeyError(change_set_id)
        return item

    def link_pending_change(self, change_set_id: str, pending_change_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            "UPDATE cli_change_sets SET pending_change_id = ?, updated_at = ? WHERE id = ?",
            (pending_change_id, now, change_set_id),
        )
        return self.require(change_set_id)

    def update_state(
        self,
        change_set_id: str,
        *,
        status: str | None = None,
        applied_to_workspace: bool | None = None,
        formal_target_modified: bool | None = None,
        metadata: dict[str, Any] | None = None,
        confirmed: bool = False,
        applied: bool = False,
    ) -> dict[str, Any]:
        current = self.require(change_set_id)
        assignments = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        if status is not None:
            assignments.append("status = ?")
            params.append(status)
        if applied_to_workspace is not None:
            assignments.append("applied_to_workspace = ?")
            params.append(int(applied_to_workspace))
        if formal_target_modified is not None:
            assignments.append("formal_target_modified = ?")
            params.append(int(formal_target_modified))
        if metadata is not None:
            merged = {**(current.get("metadata") or {}), **metadata}
            ensure_json_serializable(merged)
            assignments.append("metadata_json = ?")
            params.append(to_json_text(merged))
        if confirmed:
            assignments.append("confirmed_at = COALESCE(confirmed_at, ?)")
            params.append(utc_now())
        if applied:
            assignments.append("applied_at = COALESCE(applied_at, ?)")
            params.append(utc_now())
        params.append(change_set_id)
        self._connection.execute(
            f"UPDATE cli_change_sets SET {', '.join(assignments)} WHERE id = ?",
            params,
        )
        return self.require(change_set_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["requires_backend_review"] = bool(data["requires_backend_review"])
        data["applied_to_workspace"] = bool(data["applied_to_workspace"])
        data["formal_target_modified"] = bool(data["formal_target_modified"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class CliChangeFileRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        change_set_id: str,
        relative_path: str,
        operation: str,
        before_sha256: str | None,
        after_sha256: str | None,
        unified_diff: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        file_id = new_id()
        self._connection.execute(
            """
            INSERT INTO cli_change_files(
                id, change_set_id, relative_path, operation, before_sha256,
                after_sha256, unified_diff, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                change_set_id,
                relative_path,
                operation,
                before_sha256,
                after_sha256,
                unified_diff,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require(file_id)

    def require(self, file_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM cli_change_files WHERE id = ?", (file_id,)).fetchone()
        if row is None:
            raise KeyError(file_id)
        return self._row_to_dict(row)

    def list_by_change_set(self, change_set_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM cli_change_files
            WHERE change_set_id = ?
            ORDER BY relative_path, id
            """,
            (change_set_id,),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def update_metadata(
        self,
        file_id: str,
        *,
        metadata: dict[str, Any],
        after_sha256: str | None = None,
    ) -> dict[str, Any]:
        current = self.require(file_id)
        merged = {**(current.get("metadata") or {}), **metadata}
        ensure_json_serializable(merged)
        if after_sha256 is None:
            self._connection.execute(
                "UPDATE cli_change_files SET metadata_json = ? WHERE id = ?",
                (to_json_text(merged), file_id),
            )
        else:
            self._connection.execute(
                "UPDATE cli_change_files SET metadata_json = ?, after_sha256 = ? WHERE id = ?",
                (to_json_text(merged), after_sha256, file_id),
            )
        return self.require(file_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
