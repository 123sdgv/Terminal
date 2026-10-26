"""Persistence for V42 NB-01 Notebook access requests, grants, and read sessions."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text
from private_ai_terminal.repositories.base import ensure_json_serializable


class NotebookAccessRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_request(
        self,
        *,
        requester_actor_id: str,
        requester_session_id_hash: str,
        request_space_id: str,
        request_conversation_id: str | None,
        request_message_id: str | None,
        target_core_ai_binding: str,
        target_notebook_id: str,
        policy_version: str,
        idempotency_key: str,
        requested_at: str,
        expires_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        existing = self.get_request_by_idempotency(
            requester_session_id_hash=requester_session_id_hash,
            idempotency_key=idempotency_key,
        )
        if existing is not None:
            return existing
        active = self.get_active_request(
            requester_session_id_hash=requester_session_id_hash,
            target_core_ai_binding=target_core_ai_binding,
        )
        if active is not None:
            return active
        request_id = new_id()
        try:
            self._connection.execute(
                """
                INSERT INTO notebook_access_requests(
                    id, requester_actor_type, requester_actor_id, requester_session_id_hash,
                    request_space_id, request_conversation_id, request_message_id,
                    target_core_ai_binding, target_notebook_id, status, policy_version,
                    idempotency_key, requested_at, expires_at, updated_at, metadata_json
                ) VALUES (?, 'user', ?, ?, ?, ?, ?, ?, ?, 'requested', ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    requester_actor_id,
                    requester_session_id_hash,
                    request_space_id,
                    request_conversation_id,
                    request_message_id,
                    target_core_ai_binding,
                    target_notebook_id,
                    policy_version,
                    idempotency_key,
                    requested_at,
                    expires_at,
                    requested_at,
                    to_json_text(metadata or {}),
                ),
            )
        except sqlite3.IntegrityError:
            existing = self.get_request_by_idempotency(
                requester_session_id_hash=requester_session_id_hash,
                idempotency_key=idempotency_key,
            )
            if existing is not None:
                return existing
            active = self.get_active_request(
                requester_session_id_hash=requester_session_id_hash,
                target_core_ai_binding=target_core_ai_binding,
            )
            if active is not None:
                return active
            raise
        return self.require_request(request_id)

    def get_active_request(self, *, requester_session_id_hash: str, target_core_ai_binding: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM notebook_access_requests
            WHERE requester_session_id_hash = ?
              AND target_core_ai_binding = ?
              AND status IN ('requested', 'code_issued')
            ORDER BY requested_at, id
            LIMIT 1
            """,
            (requester_session_id_hash, target_core_ai_binding),
        ).fetchone()
        return self._request_row(row) if row is not None else None

    def get_request_by_idempotency(self, *, requester_session_id_hash: str, idempotency_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM notebook_access_requests
            WHERE requester_session_id_hash = ? AND idempotency_key = ?
            """,
            (requester_session_id_hash, idempotency_key),
        ).fetchone()
        return self._request_row(row) if row is not None else None

    def require_request(self, request_id: str) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM notebook_access_requests WHERE id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise KeyError(request_id)
        return self._request_row(row)

    def update_request_decision(
        self,
        request_id: str,
        *,
        status: str,
        model_instance_id: str,
        invocation_id: str | None,
        message_version_id: str | None,
        reason_code: str | None,
        decided_at: str,
    ) -> dict[str, Any]:
        self._connection.execute(
            """
            UPDATE notebook_access_requests
            SET status = ?, decision_model_instance_id = ?, decision_invocation_id = ?,
                decision_message_version_id = ?, decision_reason_code = ?, decided_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, model_instance_id, invocation_id, message_version_id, reason_code, decided_at, decided_at, request_id),
        )
        return self.require_request(request_id)

    def set_request_status(self, request_id: str, *, status: str, updated_at: str) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE notebook_access_requests SET status = ?, updated_at = ? WHERE id = ?",
            (status, updated_at, request_id),
        )
        return self.require_request(request_id)

    def create_grant(
        self,
        *,
        request_id: str,
        target_notebook_id: str,
        target_core_ai_binding: str,
        requester_session_id_hash: str,
        code_hash: str,
        code_salt: str,
        hash_algorithm: str,
        secret_version: str,
        policy_version: str,
        expires_at: str,
        max_attempts: int,
        created_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        grant_id = new_id()
        self._connection.execute(
            """
            INSERT INTO notebook_access_grants(
                id, request_id, target_notebook_id, target_core_ai_binding,
                requester_session_id_hash, code_hash, code_salt, hash_algorithm,
                secret_version, policy_version, expires_at, max_attempts,
                failed_attempts, single_use, status, grant_version,
                created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, 'active', 1, ?, ?, ?)
            """,
            (
                grant_id,
                request_id,
                target_notebook_id,
                target_core_ai_binding,
                requester_session_id_hash,
                code_hash,
                code_salt,
                hash_algorithm,
                secret_version,
                policy_version,
                expires_at,
                max_attempts,
                created_at,
                created_at,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_grant_by_request(request_id)

    def require_grant_by_request(self, request_id: str) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM notebook_access_grants WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise KeyError(request_id)
        return self._grant_row(row)

    def record_failed_attempt(self, grant_id: str, *, updated_at: str) -> dict[str, Any]:
        self._connection.execute(
            """
            UPDATE notebook_access_grants
            SET failed_attempts = failed_attempts + 1,
                status = CASE WHEN failed_attempts + 1 >= max_attempts THEN 'locked' ELSE status END,
                updated_at = ?
            WHERE id = ? AND status = 'active'
            """,
            (updated_at, grant_id),
        )
        return self.require_grant(grant_id)

    def mark_grant_status(self, grant_id: str, *, status: str, updated_at: str) -> dict[str, Any]:
        if status == "consumed":
            self._connection.execute(
                """
                UPDATE notebook_access_grants
                SET status = 'consumed', updated_at = ?,
                    verified_at = COALESCE(verified_at, ?),
                    consumed_at = COALESCE(consumed_at, ?)
                WHERE id = ? AND status = 'active'
                """,
                (updated_at, updated_at, updated_at, grant_id),
            )
        else:
            self._connection.execute(
                "UPDATE notebook_access_grants SET status = ?, updated_at = ? WHERE id = ?",
                (status, updated_at, grant_id),
            )
        return self.require_grant(grant_id)

    def require_grant(self, grant_id: str) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM notebook_access_grants WHERE id = ?",
            (grant_id,),
        ).fetchone()
        if row is None:
            raise KeyError(grant_id)
        return self._grant_row(row)

    def create_read_session(
        self,
        *,
        grant_id: str,
        request_id: str,
        token_hash: str,
        requester_session_id_hash: str,
        target_notebook_id: str,
        target_core_ai_binding: str,
        expires_at: str,
        policy_version: str,
        created_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        session_id = new_id()
        self._connection.execute(
            """
            INSERT INTO notebook_read_sessions(
                id, grant_id, request_id, token_hash, requester_session_id_hash,
                target_notebook_id, target_core_ai_binding, expires_at, status,
                policy_version, created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)
            """,
            (
                session_id,
                grant_id,
                request_id,
                token_hash,
                requester_session_id_hash,
                target_notebook_id,
                target_core_ai_binding,
                expires_at,
                policy_version,
                created_at,
                created_at,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_read_session_by_hash(token_hash)

    def require_read_session_by_hash(self, token_hash: str) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM notebook_read_sessions WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if row is None:
            raise KeyError(token_hash)
        return self._read_session_row(row)

    def touch_read_session(self, session_id: str, *, used_at: str) -> None:
        self._connection.execute(
            "UPDATE notebook_read_sessions SET last_used_at = ?, updated_at = ? WHERE id = ? AND status = 'active'",
            (used_at, used_at, session_id),
        )

    def set_read_session_status(self, session_id: str, *, status: str, updated_at: str) -> None:
        if status == "revoked":
            self._connection.execute(
                "UPDATE notebook_read_sessions SET status = 'revoked', revoked_at = ?, updated_at = ? WHERE id = ?",
                (updated_at, updated_at, session_id),
            )
        else:
            self._connection.execute(
                "UPDATE notebook_read_sessions SET status = ?, updated_at = ? WHERE id = ?",
                (status, updated_at, session_id),
            )

    @staticmethod
    def _request_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

    @staticmethod
    def _grant_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["single_use"] = bool(data["single_use"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

    @staticmethod
    def _read_session_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
