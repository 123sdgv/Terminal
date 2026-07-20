"""M07 policy decision repository."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class PolicyDecisionRepository:
    """Persists every policy decision for later audit."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        request_id: str | None,
        actor_type: str,
        actor_id: str | None,
        model_instance_id: str | None,
        system_identity_type: str | None,
        core_ai_binding: str | None,
        runtime_role: str | None,
        resource_type: str,
        resource_id: str | None,
        operation: str,
        scope_space_id: str | None,
        risk_level: str,
        decision: str,
        reason: str,
        requires_confirmation: bool,
        is_red_zone: bool,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        decision_id = new_id()
        self._connection.execute(
            """
            INSERT INTO policy_decisions(
                id, request_id, actor_type, actor_id, model_instance_id, system_identity_type,
                core_ai_binding, runtime_role, resource_type, resource_id, operation,
                scope_space_id, risk_level, decision, reason, requires_confirmation,
                is_red_zone, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                decision_id,
                request_id,
                actor_type,
                actor_id,
                model_instance_id,
                system_identity_type,
                core_ai_binding,
                runtime_role,
                resource_type,
                resource_id,
                operation,
                scope_space_id,
                risk_level,
                decision,
                reason,
                int(requires_confirmation),
                int(is_red_zone),
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require(decision_id)

    def require(self, decision_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM policy_decisions WHERE id = ?", (decision_id,)).fetchone()
        if row is None:
            raise KeyError(decision_id)
        return self._row_to_dict(row)

    def get(self, decision_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM policy_decisions WHERE id = ?", (decision_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list_recent(self, *, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM policy_decisions ORDER BY created_at DESC, id DESC LIMIT ?",
            (max(1, min(limit, 500)),),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["requires_confirmation"] = bool(data["requires_confirmation"])
        data["is_red_zone"] = bool(data["is_red_zone"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
