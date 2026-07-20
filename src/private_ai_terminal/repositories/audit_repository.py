"""M07 audit log repository built on the append-only logs table."""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

JSON_COLUMNS = {
    "before_json": "before",
    "after_json": "after",
    "input_json": "input",
    "output_json": "output",
    "metadata_json": "metadata",
}


class AuditRepository:
    """Writes and queries normalized audit events."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def insert_event(
        self,
        *,
        log_type: str,
        action_type: str,
        event_name: str = "",
        actor_type: str = "system",
        actor_id: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        scope_space_id: str | None = None,
        related_space_id: str | None = None,
        conversation_id: str | None = None,
        message_id: str | None = None,
        message_version_id: str | None = None,
        branch_id: str | None = None,
        object_id: str | None = None,
        provider: str | None = None,
        risk_level: str = "green",
        decision: str = "not_applicable",
        privacy_level: str = "redacted_snapshot",
        status: str = "success",
        error_code: str | None = None,
        error_message: str | None = None,
        reason: str = "",
        user_confirmed: bool = False,
        confirmed_at: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        payloads = (before or {}, after or {}, input_data or {}, output_data or {}, metadata or {})
        for value in payloads:
            ensure_json_serializable(value)
        snapshot_hash = self._snapshot_hash(payloads)
        log_id = new_id()
        self._connection.execute(
            """
            INSERT INTO logs(
                id, log_type, scope_space_id, related_space_id, conversation_id, message_id,
                message_version_id, branch_id, provider, actor_type, actor_id, action_type,
                target_type, target_id, risk_level, before_json, after_json, input_json,
                output_json, reason, status, error_message, user_confirmed, confirmed_at,
                request_id, created_at, metadata_json, event_name, privacy_level, decision,
                error_code, object_id, idempotency_key, snapshot_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log_id,
                log_type,
                scope_space_id,
                related_space_id,
                conversation_id,
                message_id,
                message_version_id,
                branch_id,
                provider,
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
                error_message,
                int(user_confirmed),
                confirmed_at,
                request_id,
                utc_now(),
                to_json_text(metadata or {}),
                event_name,
                privacy_level,
                decision,
                error_code,
                object_id,
                idempotency_key,
                snapshot_hash,
            ),
        )
        return log_id

    def list_events(
        self,
        *,
        scope_space_id: str | None = None,
        log_type: str | None = None,
        action_type: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        request_id: str | None = None,
        status: str | None = None,
        risk_level: str | None = None,
        privacy_level: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        filters = {
            "scope_space_id": scope_space_id,
            "log_type": log_type,
            "action_type": action_type,
            "target_type": target_type,
            "target_id": target_id,
            "request_id": request_id,
            "status": status,
            "risk_level": risk_level,
            "privacy_level": privacy_level,
        }
        for column, value in filters.items():
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        if created_from is not None:
            clauses.append("created_at >= ?")
            params.append(created_from)
        if created_to is not None:
            clauses.append("created_at <= ?")
            params.append(created_to)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        bounded_limit = max(1, min(limit, 500))
        bounded_offset = max(0, offset)
        rows = self._connection.execute(
            f"""
            SELECT * FROM logs
            {where}
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, bounded_limit, bounded_offset],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def get_event(self, log_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM logs WHERE id = ?", (log_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for column, public_name in JSON_COLUMNS.items():
            data[public_name] = from_json_text(data.pop(column))
        data["user_confirmed"] = bool(data["user_confirmed"])
        return data

    def _snapshot_hash(self, values: tuple[dict[str, Any], ...]) -> str:
        snapshot = to_json_text(list(values)).encode("utf-8")
        return hashlib.sha256(snapshot).hexdigest()
