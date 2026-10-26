"""Persistence for V42 EXEC-01 CLI runtime readiness attestations."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class CliRuntimeReadinessRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        workspace_root: str,
        transport: str,
        status: str,
        activation_allowed: bool,
        config_sha256: str,
        launch_plan_sha256: str,
        checks: list[dict[str, Any]],
        expires_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(checks)
        ensure_json_serializable(metadata or {})
        report_id = new_id()
        self._connection.execute(
            """
            INSERT INTO cli_runtime_readiness_reports(
                id, workspace_root, runtime_kind, transport, status,
                activation_allowed, config_sha256, launch_plan_sha256,
                checks_json, created_at, expires_at, metadata_json
            )
            VALUES (?, ?, 'acp_sidecar', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                workspace_root,
                transport,
                status,
                1 if activation_allowed else 0,
                config_sha256,
                launch_plan_sha256,
                to_json_text(checks),
                utc_now(),
                expires_at,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(report_id)

    def get(self, report_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM cli_runtime_readiness_reports WHERE id = ?",
            (report_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, report_id: str) -> dict[str, Any]:
        item = self.get(report_id)
        if item is None:
            raise KeyError(report_id)
        return item

    def latest_matching(self, *, workspace_root: str, config_sha256: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM cli_runtime_readiness_reports
            WHERE workspace_root = ? AND config_sha256 = ?
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """,
            (workspace_root, config_sha256),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list(self, *, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM cli_runtime_readiness_reports
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (max(1, min(limit, 500)), max(0, offset)),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["activation_allowed"] = bool(data["activation_allowed"])
        data["checks"] = from_json_text(data.pop("checks_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
