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
    "verification_snapshot_json": "verification_snapshot",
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
        idempotency_scope: str = "legacy-global",
        request_fingerprint: str = "",
        item_mode: str = "single",
        expires_at: str | None = None,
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
                    idempotency_scope, request_fingerprint, item_mode, expires_at,
                    before_json, proposed_after_json, apply_payload_json,
                    created_at, updated_at, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    idempotency_scope,
                    request_fingerprint,
                    item_mode,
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
            existing = self.get_by_idempotency_key(idempotency_key or "", idempotency_scope=idempotency_scope)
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

    def get_by_idempotency_key(self, idempotency_key: str, *, idempotency_scope: str = "legacy-global") -> dict[str, Any] | None:
        if not idempotency_key:
            return None
        row = self._connection.execute(
            "SELECT * FROM pending_changes WHERE idempotency_scope = ? AND idempotency_key = ?",
            (idempotency_scope, idempotency_key),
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

    def transition_status(
        self,
        pending_change_id: str,
        *,
        expected_statuses: set[str],
        status: str,
        confirmation_id: str | None = None,
        increment_attempts: bool = False,
    ) -> bool:
        if not expected_statuses:
            return False
        placeholders = ", ".join("?" for _ in expected_statuses)
        assignments = ["status = ?", "updated_at = ?", "state_version = state_version + 1"]
        params: list[Any] = [status, utc_now()]
        if confirmation_id is not None:
            assignments.append("confirmation_id = ?")
            params.append(confirmation_id)
        if increment_attempts:
            assignments.append("execution_attempts = execution_attempts + 1")
        params.extend([pending_change_id, *sorted(expected_statuses)])
        cursor = self._connection.execute(
            f"UPDATE pending_changes SET {', '.join(assignments)} WHERE id = ? AND status IN ({placeholders})",
            params,
        )
        return cursor.rowcount == 1

    def set_verification(
        self,
        pending_change_id: str,
        *,
        status: str,
        snapshot: dict[str, Any],
        snapshot_hash: str,
        reviewed_by_actor_id: str | None,
    ) -> None:
        ensure_json_serializable(snapshot)
        now = utc_now()
        self._connection.execute(
            """
            UPDATE pending_changes
            SET verification_status = ?, verification_snapshot_json = ?,
                verification_snapshot_hash = ?, reviewed_at = ?, reviewed_by_actor_id = ?,
                updated_at = ?, state_version = state_version + 1
            WHERE id = ?
            """,
            (status, to_json_text(snapshot), snapshot_hash, now, reviewed_by_actor_id, now, pending_change_id),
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

    def revoke_for_pending_change(self, pending_change_id: str) -> None:
        self._connection.execute(
            "UPDATE permission_confirmations SET status = 'revoked' WHERE pending_change_id = ? AND status = 'active'",
            (pending_change_id,),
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


class PendingActionItemRepository:
    """Persists item-level decisions and results for partial approval."""

    JSON_COLUMNS = {
        "before_json": "before",
        "proposed_after_json": "proposed_after",
        "apply_payload_json": "apply_payload",
        "apply_result_json": "apply_result",
        "metadata_json": "metadata",
    }

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_many(self, pending_change_id: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        now = utc_now()
        for index, item in enumerate(items):
            for value in (
                item.get("before") or {},
                item.get("proposed_after") or {},
                item.get("apply_payload") or {},
                item.get("metadata") or {},
            ):
                ensure_json_serializable(value)
            self._connection.execute(
                """
                INSERT INTO pending_action_items(
                    id, pending_change_id, item_key, item_index, action_type,
                    target_type, target_id, status, is_required,
                    before_json, proposed_after_json, apply_payload_json,
                    created_at, updated_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    pending_change_id,
                    str(item["item_key"]),
                    index,
                    str(item["action_type"]),
                    str(item.get("target_type") or "unknown"),
                    item.get("target_id"),
                    int(bool(item.get("is_required", False))),
                    to_json_text(item.get("before") or {}),
                    to_json_text(item.get("proposed_after") or {}),
                    to_json_text(item.get("apply_payload") or {}),
                    now,
                    now,
                    to_json_text(item.get("metadata") or {}),
                ),
            )
        return self.list_for_pending(pending_change_id)

    def list_for_pending(self, pending_change_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM pending_action_items WHERE pending_change_id = ? ORDER BY item_index, id",
            (pending_change_id,),
        ).fetchall()
        return [self._row(row) for row in rows]

    def require_by_key(self, pending_change_id: str, item_key: str) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM pending_action_items WHERE pending_change_id = ? AND item_key = ?",
            (pending_change_id, item_key),
        ).fetchone()
        if row is None:
            raise KeyError(item_key)
        return self._row(row)

    def set_decisions(
        self,
        pending_change_id: str,
        *,
        approved_keys: set[str],
        rejected_keys: set[str],
        allow_redecision: bool = False,
    ) -> None:
        now = utc_now()
        allowed = "('pending', 'approved')" if allow_redecision else "('pending')"
        for item_key in approved_keys:
            self._connection.execute(
                f"UPDATE pending_action_items SET status = 'approved', updated_at = ? "
                f"WHERE pending_change_id = ? AND item_key = ? AND status IN {allowed}",
                (now, pending_change_id, item_key),
            )
        for item_key in rejected_keys:
            self._connection.execute(
                f"UPDATE pending_action_items SET status = 'rejected', updated_at = ? "
                f"WHERE pending_change_id = ? AND item_key = ? AND status IN {allowed}",
                (now, pending_change_id, item_key),
            )

    def set_status(
        self,
        item_id: str,
        *,
        status: str,
        apply_result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        ensure_json_serializable(apply_result or {})
        now = utc_now()
        assignments = ["status = ?", "updated_at = ?", "error_code = ?", "error_message = ?"]
        params: list[Any] = [status, now, error_code, error_message]
        if apply_result is not None:
            assignments.append("apply_result_json = ?")
            params.append(to_json_text(apply_result))
        if status == "applied":
            assignments.append("applied_at = ?")
            params.append(now)
        params.append(item_id)
        self._connection.execute(
            f"UPDATE pending_action_items SET {', '.join(assignments)} WHERE id = ?",
            params,
        )

    def reset_applying_to_approved(self, pending_change_id: str) -> None:
        self._connection.execute(
            "UPDATE pending_action_items SET status = 'approved', updated_at = ? WHERE pending_change_id = ? AND status = 'applying'",
            (utc_now(), pending_change_id),
        )

    def counts(self, pending_change_id: str) -> dict[str, int]:
        counts = {key: 0 for key in ("pending", "approved", "rejected", "applying", "applied", "failed", "skipped")}
        rows = self._connection.execute(
            "SELECT status, COUNT(*) AS count FROM pending_action_items WHERE pending_change_id = ? GROUP BY status",
            (pending_change_id,),
        ).fetchall()
        for row in rows:
            counts[str(row["status"])] = int(row["count"])
        counts["total"] = sum(counts.values())
        return counts

    def _row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for column, public_name in self.JSON_COLUMNS.items():
            data[public_name] = from_json_text(data.pop(column))
        data["is_required"] = bool(data["is_required"])
        return data


class PermissionConfirmationItemRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_decisions(
        self,
        *,
        confirmation_id: str,
        pending_change_id: str,
        approved_items: list[dict[str, Any]],
        rejected_items: list[dict[str, Any]],
        reason: str = "",
    ) -> None:
        now = utc_now()
        for item in approved_items:
            self._connection.execute(
                """
                INSERT INTO permission_confirmation_items(
                    id, confirmation_id, pending_change_id, pending_action_item_id, decision, reason, created_at
                ) VALUES (?, ?, ?, ?, 'approve', ?, ?)
                """,
                (new_id(), confirmation_id, pending_change_id, item["id"], reason, now),
            )
        for item in rejected_items:
            self._connection.execute(
                """
                INSERT INTO permission_confirmation_items(
                    id, confirmation_id, pending_change_id, pending_action_item_id, decision, reason, created_at
                ) VALUES (?, ?, ?, ?, 'reject', ?, ?)
                """,
                (new_id(), confirmation_id, pending_change_id, item["id"], reason, now),
            )

    def list_for_confirmation(self, confirmation_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM permission_confirmation_items WHERE confirmation_id = ? ORDER BY created_at, id",
            (confirmation_id,),
        ).fetchall()
        return [dict(row) for row in rows]


class PendingExecutionReviewRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        pending_change_id: str,
        status: str,
        counts: dict[str, int],
        result_snapshot: dict[str, Any],
        result_snapshot_hash: str,
        reviewed_by_actor_type: str,
        reviewed_by_actor_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(result_snapshot)
        ensure_json_serializable(metadata or {})
        row = self._connection.execute(
            "SELECT COALESCE(MAX(review_version), 0) + 1 AS next_version FROM pending_execution_reviews WHERE pending_change_id = ?",
            (pending_change_id,),
        ).fetchone()
        review_version = int(row["next_version"])
        review_id = new_id()
        self._connection.execute(
            """
            INSERT INTO pending_execution_reviews(
                id, pending_change_id, review_version, status, expected_item_count,
                approved_item_count, rejected_item_count, applied_item_count,
                failed_item_count, skipped_item_count, result_snapshot_json,
                result_snapshot_hash, reviewed_by_actor_type, reviewed_by_actor_id,
                reviewed_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_id,
                pending_change_id,
                review_version,
                status,
                int(counts.get("total", 0)),
                int(counts.get("approved", 0) + counts.get("applying", 0) + counts.get("applied", 0) + counts.get("failed", 0)),
                int(counts.get("rejected", 0)),
                int(counts.get("applied", 0)),
                int(counts.get("failed", 0)),
                int(counts.get("skipped", 0)),
                to_json_text(result_snapshot),
                result_snapshot_hash,
                reviewed_by_actor_type,
                reviewed_by_actor_id,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require(review_id)

    def require(self, review_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM pending_execution_reviews WHERE id = ?", (review_id,)).fetchone()
        if row is None:
            raise KeyError(review_id)
        return self._row(row)

    def latest_for_pending(self, pending_change_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM pending_execution_reviews WHERE pending_change_id = ? ORDER BY review_version DESC LIMIT 1",
            (pending_change_id,),
        ).fetchone()
        return self._row(row) if row is not None else None

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["result_snapshot"] = from_json_text(data.pop("result_snapshot_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class WriteCommandReceiptRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def get(self, *, idempotency_scope: str, idempotency_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM write_command_receipts WHERE idempotency_scope = ? AND idempotency_key = ?",
            (idempotency_scope, idempotency_key),
        ).fetchone()
        return self._row(row) if row is not None else None

    def create(
        self,
        *,
        idempotency_scope: str,
        idempotency_key: str,
        request_fingerprint: str,
        operation: str,
        pending_change_id: str,
        status: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        receipt_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO write_command_receipts(
                id, idempotency_scope, idempotency_key, request_fingerprint, operation,
                pending_change_id, status, created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                receipt_id,
                idempotency_scope,
                idempotency_key,
                request_fingerprint,
                operation,
                pending_change_id,
                status,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(receipt_id)

    def require(self, receipt_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM write_command_receipts WHERE id = ?", (receipt_id,)).fetchone()
        if row is None:
            raise KeyError(receipt_id)
        return self._row(row)

    def update_status(
        self,
        *,
        pending_change_id: str,
        status: str,
        response: dict[str, Any] | None = None,
        response_hash: str | None = None,
    ) -> None:
        ensure_json_serializable(response or {})
        self._connection.execute(
            """
            UPDATE write_command_receipts
            SET status = ?, response_json = ?, response_hash = ?, updated_at = ?
            WHERE pending_change_id = ?
            """,
            (status, to_json_text(response or {}), response_hash, utc_now(), pending_change_id),
        )

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["response"] = from_json_text(data.pop("response_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
class PendingExternalExecutionRepository:
    """Tracks one authorized external side effect for a pending change."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_prepared(
        self,
        *,
        pending_change_id: str,
        operation: str,
        request_payload: dict[str, Any],
        request_payload_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(request_payload)
        ensure_json_serializable(metadata or {})
        execution_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO pending_external_executions(
                id, pending_change_id, operation, status, request_payload_json,
                request_payload_hash, created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, 'prepared', ?, ?, ?, ?, ?)
            """,
            (
                execution_id,
                pending_change_id,
                operation,
                to_json_text(request_payload),
                request_payload_hash,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(execution_id)

    def get_for_pending(self, pending_change_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM pending_external_executions WHERE pending_change_id = ?",
            (pending_change_id,),
        ).fetchone()
        return self._row(row) if row is not None else None

    def require(self, execution_id: str) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM pending_external_executions WHERE id = ?",
            (execution_id,),
        ).fetchone()
        if row is None:
            raise KeyError(execution_id)
        return self._row(row)

    def transition_to_executing(self, pending_change_id: str) -> bool:
        now = utc_now()
        cursor = self._connection.execute(
            """
            UPDATE pending_external_executions
            SET status = 'executing', execution_attempts = execution_attempts + 1,
                started_at = ?, updated_at = ?, error_code = NULL, error_message = NULL
            WHERE pending_change_id = ? AND status = 'prepared'
            """,
            (now, now, pending_change_id),
        )
        return cursor.rowcount == 1

    def set_succeeded(
        self,
        *,
        pending_change_id: str,
        result: dict[str, Any],
        result_hash: str,
    ) -> None:
        ensure_json_serializable(result)
        now = utc_now()
        self._connection.execute(
            """
            UPDATE pending_external_executions
            SET status = 'succeeded', result_json = ?, result_hash = ?,
                finished_at = ?, updated_at = ?, error_code = NULL, error_message = NULL
            WHERE pending_change_id = ? AND status = 'executing'
            """,
            (to_json_text(result), result_hash, now, now, pending_change_id),
        )

    def set_failed(
        self,
        *,
        pending_change_id: str,
        error_code: str,
        error_message: str,
        result: dict[str, Any] | None = None,
        result_hash: str | None = None,
    ) -> None:
        ensure_json_serializable(result or {})
        now = utc_now()
        self._connection.execute(
            """
            UPDATE pending_external_executions
            SET status = 'failed', result_json = ?, result_hash = ?, error_code = ?,
                error_message = ?, finished_at = ?, updated_at = ?
            WHERE pending_change_id = ? AND status = 'executing'
            """,
            (to_json_text(result or {}), result_hash, error_code, error_message, now, now, pending_change_id),
        )

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["request_payload"] = from_json_text(data.pop("request_payload_json"))
        data["result"] = from_json_text(data.pop("result_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

