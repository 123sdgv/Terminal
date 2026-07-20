"""Append-only repository for audit log skeleton rows."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class LogRepository:
    """Inserts structured audit records; update and delete are intentionally absent."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def insert(
        self,
        *,
        log_type: str,
        action_type: str,
        actor_type: str = "system",
        actor_id: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        risk_level: str = "green",
        status: str = "success",
        reason: str = "",
        request_id: str | None = None,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        for value in (before or {}, after or {}, input_data or {}, output_data or {}, metadata or {}):
            ensure_json_serializable(value)
        log_id = new_id()
        self._connection.execute(
            """
            INSERT INTO logs(
                id, log_type, actor_type, actor_id, action_type, target_type, target_id, risk_level,
                before_json, after_json, input_json, output_json, reason, status,
                request_id, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log_id,
                log_type,
                actor_type,
                actor_id,
                action_type,
                target_type,
                target_id,
                risk_level,
                to_json_text(before or {}),
                to_json_text(after or {}),
                to_json_text(input_data or {}),
                to_json_text(output_data or {}),
                reason,
                status,
                request_id,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return log_id
