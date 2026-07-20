"""Repository for M14 Reference Bridge authorization snapshots."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

JSON_COLUMNS = {
    "source_locator_json": "source_locator",
    "target_locator_json": "target_locator",
    "snapshot_json": "snapshot",
    "allowed_core_ai_bindings_json": "allowed_core_ai_bindings",
    "allowed_model_instance_ids_json": "allowed_model_instance_ids",
    "metadata_json": "metadata",
}


class ReferenceBridgeRepository:
    """Persists bridge permissions without merging the referenced content."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        source_type: str,
        source_id: str | None,
        source_locator: dict[str, Any] | None,
        target_type: str,
        target_id: str | None,
        target_locator: dict[str, Any] | None,
        direction: str,
        granularity: str,
        snapshot: dict[str, Any],
        snapshot_hash: str,
        snapshot_source_version: str | None,
        allowed_core_ai_bindings: list[str] | None,
        allowed_model_instance_ids: list[str] | None,
        lifecycle: str,
        status: str = "active",
        auto_update: bool = False,
        writeback_policy: str = "suggest_only",
        expires_at: str | None = None,
        created_by_actor_type: str = "user",
        created_by_actor_id: str | None = None,
        created_by_model_instance_id: str | None = None,
        created_via_pending_change_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        bridge_id: str | None = None,
    ) -> dict[str, Any]:
        for value in (
            source_locator or {},
            target_locator or {},
            snapshot,
            allowed_core_ai_bindings or [],
            allowed_model_instance_ids or [],
            metadata or {},
        ):
            ensure_json_serializable(value)
        now = utc_now()
        resolved_id = bridge_id or new_id()
        self._connection.execute(
            """
            INSERT INTO reference_bridges(
                id, source_type, source_id, source_locator_json, target_type, target_id,
                target_locator_json, direction, granularity, snapshot_json, snapshot_hash,
                snapshot_created_at, snapshot_source_version, allowed_core_ai_bindings_json,
                allowed_model_instance_ids_json, lifecycle, status, auto_update, writeback_policy,
                expires_at, created_by_actor_type, created_by_actor_id,
                created_by_model_instance_id, created_via_pending_change_id, created_at,
                updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                resolved_id,
                source_type,
                source_id,
                to_json_text(source_locator or {}),
                target_type,
                target_id,
                to_json_text(target_locator or {}),
                direction,
                granularity,
                to_json_text(snapshot),
                snapshot_hash,
                now,
                snapshot_source_version,
                to_json_text(allowed_core_ai_bindings or []),
                to_json_text(allowed_model_instance_ids or []),
                lifecycle,
                status,
                int(auto_update),
                writeback_policy,
                expires_at,
                created_by_actor_type,
                created_by_actor_id,
                created_by_model_instance_id,
                created_via_pending_change_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(resolved_id)

    def get(self, bridge_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM reference_bridges WHERE id = ?", (bridge_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, bridge_id: str) -> dict[str, Any]:
        bridge = self.get(bridge_id)
        if bridge is None:
            raise KeyError(bridge_id)
        return bridge

    def list(
        self,
        *,
        source_type: str | None = None,
        source_id: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        status: str | None = None,
        lifecycle: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        filters = {
            "source_type": source_type,
            "source_id": source_id,
            "target_type": target_type,
            "target_id": target_id,
            "status": status,
            "lifecycle": lifecycle,
        }
        for column, value in filters.items():
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM reference_bridges
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def list_active_for_target(
        self,
        *,
        target_type: str,
        target_id: str | None,
        bridge_ids: list[str] | None = None,
        now: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses = ["status = 'active'", "target_type = ?"]
        params: list[Any] = [target_type]
        if target_id is None:
            clauses.append("target_id IS NULL")
        else:
            clauses.append("target_id = ?")
            params.append(target_id)
        if bridge_ids:
            placeholders = ",".join("?" for _ in bridge_ids)
            clauses.append(f"id IN ({placeholders})")
            params.extend(bridge_ids)
        if now is not None:
            clauses.append("(expires_at IS NULL OR expires_at > ?)")
            params.append(now)
        rows = self._connection.execute(
            f"""
            SELECT * FROM reference_bridges
            WHERE {' AND '.join(clauses)}
            ORDER BY created_at ASC, id ASC
            LIMIT ?
            """,
            [*params, max(1, min(limit, 200))],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def revoke(
        self,
        bridge_id: str,
        *,
        actor_type: str = "user",
        actor_id: str | None = None,
        reason: str = "",
    ) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE reference_bridges
            SET status = 'revoked', revoked_at = COALESCE(revoked_at, ?),
                revoked_by_actor_type = ?, revoked_by_actor_id = ?, revoke_reason = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now, actor_type, actor_id, reason, now, bridge_id),
        )
        return self.require(bridge_id)

    def mark_expired(self, bridge_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            "UPDATE reference_bridges SET status = 'expired', updated_at = ? WHERE id = ? AND status = 'active'",
            (now, bridge_id),
        )
        return self.require(bridge_id)

    def refresh_snapshot(
        self,
        bridge_id: str,
        *,
        snapshot: dict[str, Any],
        snapshot_hash: str,
        snapshot_source_version: str | None,
    ) -> dict[str, Any]:
        ensure_json_serializable(snapshot)
        now = utc_now()
        self._connection.execute(
            """
            UPDATE reference_bridges
            SET snapshot_json = ?, snapshot_hash = ?, snapshot_created_at = ?,
                snapshot_source_version = ?, updated_at = ?
            WHERE id = ?
            """,
            (to_json_text(snapshot), snapshot_hash, now, snapshot_source_version, now, bridge_id),
        )
        return self.require(bridge_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for column, public_name in JSON_COLUMNS.items():
            data[public_name] = from_json_text(data.pop(column))
        data["auto_update"] = bool(data["auto_update"])
        return data
