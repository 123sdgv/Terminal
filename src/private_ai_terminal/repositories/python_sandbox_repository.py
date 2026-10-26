"""Repositories for M26 Python sandbox jobs and generated file metadata."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class PythonSandboxJobRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        title: str,
        script_text: str,
        input_file_ids: list[str] | None = None,
        timeout_seconds: int = 10,
        requested_by: str = "user",
        status: str = "pending_confirmation",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        job_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO python_sandbox_jobs(
                id, project_id, conversation_id, title, requested_by, status, script_text,
                input_file_ids_json, timeout_seconds, working_dir_ref, stdout_text, stderr_text,
                exit_code, safety_scan_json, started_at, finished_at, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', '', NULL, '{}', NULL, NULL, ?, ?, ?)
            """,
            (
                job_id,
                project_id,
                conversation_id,
                title.strip(),
                requested_by,
                status,
                script_text,
                to_json_text(input_file_ids or []),
                timeout_seconds,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(job_id)

    def get(self, job_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM python_sandbox_jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, job_id: str) -> dict[str, Any]:
        item = self.get(job_id)
        if item is None:
            raise KeyError(job_id)
        return item

    def list(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if conversation_id is not None:
            clauses.append("conversation_id = ?")
            params.append(conversation_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM python_sandbox_jobs
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def mark_running(self, job_id: str, *, working_dir_ref: str, safety_scan: dict[str, Any]) -> dict[str, Any]:
        ensure_json_serializable(safety_scan)
        now = utc_now()
        self._connection.execute(
            """
            UPDATE python_sandbox_jobs
            SET status = 'running', working_dir_ref = ?, safety_scan_json = ?, started_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (working_dir_ref, to_json_text(safety_scan), now, now, job_id),
        )
        return self.require(job_id)

    def mark_finished(
        self,
        job_id: str,
        *,
        status: str,
        stdout_text: str,
        stderr_text: str,
        exit_code: int | None,
        safety_scan: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        assignments = [
            "status = ?",
            "stdout_text = ?",
            "stderr_text = ?",
            "exit_code = ?",
            "finished_at = ?",
            "updated_at = ?",
        ]
        params: list[Any] = [status, stdout_text, stderr_text, exit_code, now, now]
        if safety_scan is not None:
            ensure_json_serializable(safety_scan)
            assignments.append("safety_scan_json = ?")
            params.append(to_json_text(safety_scan))
        params.append(job_id)
        self._connection.execute(
            f"UPDATE python_sandbox_jobs SET {', '.join(assignments)} WHERE id = ?",
            params,
        )
        return self.require(job_id)


    def link_capability_receipt(
        self,
        job_id: str,
        *,
        invocation_id: str,
        context_result_id: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE python_sandbox_jobs
            SET capability_invocation_id = ?,
                capability_context_result_id = COALESCE(?, capability_context_result_id),
                updated_at = ?
            WHERE id = ?
            """,
            (invocation_id, context_result_id, now, job_id),
        )
        return self.require(job_id)

    def link_context_result(self, job_id: str, context_result_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE python_sandbox_jobs
            SET capability_context_result_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (context_result_id, now, job_id),
        )
        return self.require(job_id)

    def reject(self, job_id: str, *, reason: str = "") -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE python_sandbox_jobs
            SET status = 'rejected', stderr_text = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (reason, now, now, job_id),
        )
        return self.require(job_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["input_file_ids"] = from_json_text(data.pop("input_file_ids_json"))
        data["safety_scan"] = from_json_text(data.pop("safety_scan_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class PythonSandboxFileRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        job_id: str,
        project_file_id: str | None,
        file_role: str,
        display_name: str,
        relative_path: str = "",
        mime_type: str = "",
        size_bytes: int = 0,
        checksum_sha256: str = "",
        content_preview: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        file_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO python_sandbox_files(
                id, job_id, project_file_id, file_role, display_name, relative_path,
                mime_type, size_bytes, checksum_sha256, content_preview, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                job_id,
                project_file_id,
                file_role,
                display_name.strip(),
                relative_path,
                mime_type,
                size_bytes,
                checksum_sha256,
                content_preview,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(file_id)

    def require(self, file_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM python_sandbox_files WHERE id = ?", (file_id,)).fetchone()
        if row is None:
            raise KeyError(file_id)
        return self._row_to_dict(row)

    def list_by_job(self, job_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM python_sandbox_files
            WHERE job_id = ?
            ORDER BY file_role, display_name, id
            """,
            (job_id,),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
