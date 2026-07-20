"""M07 pending change and confirmation repositories."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

PENDING_JSON_COLUMNS = {
    "before_json": "before",
    "proposed_after_json": "proposed_after",
    "apply_payload_json": "apply_payload",
    "apply_result_json": "apply_result",
    "metadata_json": "metadata",
}


class PendingChangeRepository:
    """Persists proposed changes separately from their eventual application."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        change_type: str,
        status: str,
        risk_level: str,
        scope_space_id: str | None,
        target_type: str,
        target_id: str | None,
        proposed_by_actor_type: str,
        proposed_by_actor_id: str | None,
        policy_decision_id: str | None,
        idempotency_key: str | None,
        expires_at: str | None,
        before: dict[str, Any] | None,
        proposed_after: dict[str, Any] | None,
        apply_payload: dict[str, Any] | None,
        metadata: dict[str, Any] | None,
    ) -> dict[str, Any]:
        for value in (before or {}, proposed_after or {}, apply_payload or {}, metadata or {}):
            ensure_json_serializable(value)
        now = utc_now()
        pending_id = new_id()
        try:
            self._connection.execute(
                """
                INSERT INTO pending_changes(
                    id, change_type, status, risk_level, scope_space_id, target_type, target_id,
                    proposed_by_actor_type, proposed_by_actor_id, policy_decision_id, idempotency_key,
                    expires_at, before_json, proposed_after_json, apply_payload_json,
                    created_at, updated_at, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pending_id,
                    change_type,
                    status,
                    risk_level,
                    scope_space_id,
                    target_type,
                    target_id,
                    proposed_by_actor_type,
                    proposed_by_actor_id,
                    policy_decision_id,
                    idempotency_key,
                    expires_at,
                    to_json_text(before or {}),
                    to_json_text(proposed_after or {}),
                    to_json_text(apply_payload or {}),
                    now,
                    now,
                    to_json_text(metadata or {}),
                ),
            )
        except sqlite3.IntegrityError:
            existing = self.get_by_idempotency_key(idempotency_key or "")
            if existing is not None:
                return existing
            raise
        return self.require(pending_id)

    def require(self, pending_change_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM pending_changes WHERE id = ?", (pending_change_id,)).fetchone()
        if row is None:
            raise KeyError(pending_change_id)
        return self._row_to_dict(row)

    def get(self, pending_change_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM pending_changes WHERE id = ?", (pending_change_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def get_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        if not idempotency_key:
            return None
        row = self._connection.execute(
            "SELECT * FROM pending_changes WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list(
        self,
        *,
        status: str | None = None,
        scope_space_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if scope_space_id is not None:
            clauses.append("scope_space_id = ?")
            params.append(scope_space_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM pending_changes
            {where}
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_status(
        self,
        pending_change_id: str,
        *,
        status: str,
        confirmation_id: str | None = None,
        apply_result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        ensure_json_serializable(apply_result or {})
        now = utc_now()
        timestamp_columns = {
            "approved": "approved_at",
            "applied": "applied_at",
            "rejected": "rejected_at",
            "expired": "failed_at",
            "failed": "failed_at",
        }
        timestamp_column = timestamp_columns.get(status)
        assignments = ["status = ?", "updated_at = ?", "error_code = ?", "error_message = ?"]
        params: list[Any] = [status, now, error_code, error_message]
        if confirmation_id is not None:
            assignments.append("confirmation_id = ?")
            params.append(confirmation_id)
        if apply_result is not None:
            assignments.append("apply_result_json = ?")
            params.append(to_json_text(apply_result))
        if timestamp_column is not None:
            assignments.append(f"{timestamp_column} = ?")
            params.append(now)
        params.append(pending_change_id)
        self._connection.execute(
            f"UPDATE pending_changes SET {', '.join(assignments)} WHERE id = ?",
            params,
        )

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for column, public_name in PENDING_JSON_COLUMNS.items():
            data[public_name] = from_json_text(data.pop(column))
        return data


class PermissionConfirmationRepository:
    """Stores explicit permission confirmations with expiry and usage state."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        pending_change_id: str,
        policy_decision_id: str | None,
        request_id: str | None,
        actor_type: str,
        actor_id: str | None,
        confirmation_kind: str,
        expires_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        confirmation_id = new_id()
        self._connection.execute(
            """
            INSERT INTO permission_confirmations(
                id, request_id, pending_change_id, policy_decision_id, actor_type, actor_id,
                confirmation_kind, status, confirmed_at, expires_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
            """,
            (
                confirmation_id,
                request_id,
                pending_change_id,
                policy_decision_id,
                actor_type,
                actor_id,
                confirmation_kind,
                utc_now(),
                expires_at,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(confirmation_id)

    def require(self, confirmation_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM permission_confirmations WHERE id = ?", (confirmation_id,)).fetchone()
        if row is None:
            raise KeyError(confirmation_id)
        return self._row_to_dict(row)

    def active_for_pending_change(self, pending_change_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM permission_confirmations
            WHERE pending_change_id = ? AND status = 'active'
            ORDER BY confirmed_at DESC, id DESC
            LIMIT 1
            """,
            (pending_change_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def mark_used(self, confirmation_id: str) -> None:
        self._connection.execute(
            "UPDATE permission_confirmations SET status = 'used', used_at = ? WHERE id = ? AND status = 'active'",
            (utc_now(), confirmation_id),
        )

    def mark_expired_for_pending_change(self, pending_change_id: str) -> None:
        self._connection.execute(
            """
            UPDATE permission_confirmations
            SET status = 'expired'
            WHERE pending_change_id = ? AND status = 'active'
            """,
            (pending_change_id,),
        )

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
