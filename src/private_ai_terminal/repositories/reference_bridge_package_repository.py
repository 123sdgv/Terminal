"""Repositories for V42 Reference Bridge selection sessions and frozen packages."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class ReferenceBridgePackageRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_session(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        source_conversation_id: str | None,
        target_conversation_id: str,
        source_space_id: str | None,
        target_space_id: str,
        actor_type: str,
        actor_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        session_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO reference_bridge_sessions(
                id, request_id, idempotency_key, source_conversation_id,
                target_conversation_id, source_space_id, target_space_id,
                status, created_by_actor_type, created_by_actor_id,
                created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'selecting', ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                request_id,
                idempotency_key,
                source_conversation_id,
                target_conversation_id,
                source_space_id,
                target_space_id,
                actor_type,
                actor_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_session(session_id)

    def get_session_by_idempotency(self, idempotency_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM reference_bridge_sessions WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        return self._session(row) if row else None

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM reference_bridge_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        return self._session(row) if row else None

    def require_session(self, session_id: str) -> dict[str, Any]:
        item = self.get_session(session_id)
        if item is None:
            raise KeyError(session_id)
        return item

    def list_selecting_for_target(self, target_conversation_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM reference_bridge_sessions
            WHERE target_conversation_id = ? AND status = 'selecting'
            ORDER BY created_at, id
            """,
            (target_conversation_id,),
        ).fetchall()
        return [self._session(row) for row in rows]

    def add_selection(
        self,
        *,
        session_id: str,
        selection_type: str,
        source_id: str,
        source_version_id: str,
        source_conversation_id: str | None,
        source_space_id: str | None,
        source_role: str,
        snapshot_title: str,
        snapshot_text: str,
        snapshot_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        existing = self._connection.execute(
            """
            SELECT * FROM reference_bridge_selections
            WHERE session_id = ? AND selection_type = ? AND source_id = ? AND source_version_id = ?
            """,
            (session_id, selection_type, source_id, source_version_id),
        ).fetchone()
        if existing:
            return self._selection(existing)
        row = self._connection.execute(
            "SELECT COALESCE(MAX(display_order), 0) + 1 AS next_order FROM reference_bridge_selections WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        selection_id = new_id()
        self._connection.execute(
            """
            INSERT INTO reference_bridge_selections(
                id, session_id, selection_type, source_id, source_version_id,
                source_conversation_id, source_space_id, source_role, display_order,
                snapshot_title, snapshot_text, snapshot_hash, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                selection_id,
                session_id,
                selection_type,
                source_id,
                source_version_id,
                source_conversation_id,
                source_space_id,
                source_role,
                int(row["next_order"]),
                snapshot_title,
                snapshot_text,
                snapshot_hash,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require_selection(selection_id)

    def get_selection(self, selection_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM reference_bridge_selections WHERE id = ?",
            (selection_id,),
        ).fetchone()
        return self._selection(row) if row else None

    def require_selection(self, selection_id: str) -> dict[str, Any]:
        item = self.get_selection(selection_id)
        if item is None:
            raise KeyError(selection_id)
        return item

    def list_selections(self, session_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM reference_bridge_selections
            WHERE session_id = ? ORDER BY display_order, id
            """,
            (session_id,),
        ).fetchall()
        return [self._selection(row) for row in rows]

    def remove_selection(self, *, session_id: str, selection_id: str) -> bool:
        cursor = self._connection.execute(
            "DELETE FROM reference_bridge_selections WHERE session_id = ? AND id = ?",
            (session_id, selection_id),
        )
        if cursor.rowcount:
            rows = self._connection.execute(
                "SELECT id FROM reference_bridge_selections WHERE session_id = ? ORDER BY display_order, id",
                (session_id,),
            ).fetchall()
            for index, row in enumerate(rows, start=1):
                self._connection.execute(
                    "UPDATE reference_bridge_selections SET display_order = ? WHERE id = ?",
                    (index, row["id"]),
                )
        return bool(cursor.rowcount)

    def create_package(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        session_id: str,
        target_conversation_id: str,
        target_space_id: str,
        artifact_id: str,
        artifact_version_id: str,
        txt_hash: str,
        selections: list[dict[str, Any]],
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        package_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO reference_bridge_packages(
                id, request_id, idempotency_key, session_id, target_conversation_id,
                target_space_id, artifact_id, artifact_version_id, status, txt_hash,
                item_count, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'frozen', ?, ?, ?, ?)
            """,
            (
                package_id,
                request_id,
                idempotency_key,
                session_id,
                target_conversation_id,
                target_space_id,
                artifact_id,
                artifact_version_id,
                txt_hash,
                len(selections),
                now,
                to_json_text(metadata or {}),
            ),
        )
        for item_order, selection in enumerate(selections, start=1):
            self._connection.execute(
                """
                INSERT INTO reference_bridge_package_items(
                    id, package_id, selection_id, item_order, selection_type,
                    source_id, source_version_id, source_conversation_id,
                    source_space_id, snapshot_hash, char_count, created_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    package_id,
                    selection["id"],
                    item_order,
                    selection["selection_type"],
                    selection["source_id"],
                    selection["source_version_id"],
                    selection.get("source_conversation_id"),
                    selection.get("source_space_id"),
                    selection["snapshot_hash"],
                    len(selection["snapshot_text"]),
                    now,
                    to_json_text({"source_role": selection.get("source_role", "")}),
                ),
            )
        self._connection.execute(
            """
            UPDATE reference_bridge_sessions
            SET status = 'confirmed', confirmed_at = ?, updated_at = ?
            WHERE id = ? AND status = 'selecting'
            """,
            (now, now, session_id),
        )
        return self.require_package(package_id)

    def get_package_by_session(self, session_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM reference_bridge_packages WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return self._package(row) if row else None

    def get_package(self, package_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM reference_bridge_packages WHERE id = ?",
            (package_id,),
        ).fetchone()
        return self._package(row) if row else None

    def require_package(self, package_id: str) -> dict[str, Any]:
        item = self.get_package(package_id)
        if item is None:
            raise KeyError(package_id)
        return item

    def list_package_items(self, package_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM reference_bridge_package_items WHERE package_id = ? ORDER BY item_order, id",
            (package_id,),
        ).fetchall()
        return [self._package_item(row) for row in rows]

    def mark_attached(self, package_id: str) -> dict[str, Any]:
        now = utc_now()
        package = self.require_package(package_id)
        self._connection.execute(
            "UPDATE reference_bridge_packages SET status = 'attached', attached_at = COALESCE(attached_at, ?) WHERE id = ?",
            (now, package_id),
        )
        self._connection.execute(
            "UPDATE reference_bridge_sessions SET status = 'attached', attached_at = COALESCE(attached_at, ?), updated_at = ? WHERE id = ?",
            (now, now, package["session_id"]),
        )
        return self.require_package(package_id)

    def cancel_session(self, session_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE reference_bridge_sessions
            SET status = 'cancelled', cancelled_at = COALESCE(cancelled_at, ?), updated_at = ?
            WHERE id = ? AND status = 'selecting'
            """,
            (now, now, session_id),
        )
        return self.require_session(session_id)

    @staticmethod
    def _session(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

    @staticmethod
    def _selection(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

    @staticmethod
    def _package(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

    @staticmethod
    def _package_item(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
