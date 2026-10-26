"""Persistence boundary for versioned WORLD-01 worldbook entries."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class WorldbookRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_entry(
        self,
        *,
        owner_type: str,
        owner_id: str,
        title: str,
        trigger_keywords: list[str],
        content_text: str,
        content_hash: str,
        priority: int,
        token_budget: int,
        actor_type: str,
        actor_id: str | None,
        pending_change_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(trigger_keywords)
        ensure_json_serializable(metadata or {})
        entry_id = new_id()
        version_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO worldbook_entries(
                id, owner_type, owner_id, title, enabled, priority, token_budget,
                active_version_id, created_by_actor_type, created_by_actor_id,
                created_via_pending_change_id, created_at, updated_at, disabled_at,
                metadata_json
            ) VALUES (?, ?, ?, ?, 1, ?, ?, NULL, ?, ?, ?, ?, ?, NULL, ?)
            """,
            (
                entry_id,
                owner_type,
                owner_id,
                title,
                priority,
                token_budget,
                actor_type,
                actor_id,
                pending_change_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            """
            INSERT INTO worldbook_versions(
                id, entry_id, version_number, trigger_keywords_json, content_text,
                content_hash, created_by_actor_type, created_by_actor_id,
                created_via_pending_change_id, created_at, metadata_json
            ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                entry_id,
                to_json_text(trigger_keywords),
                content_text,
                content_hash,
                actor_type,
                actor_id,
                pending_change_id,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            "UPDATE worldbook_entries SET active_version_id = ? WHERE id = ?",
            (version_id, entry_id),
        )
        return self.require_entry(entry_id)

    def add_version(
        self,
        *,
        entry_id: str,
        title: str,
        trigger_keywords: list[str],
        content_text: str,
        content_hash: str,
        priority: int,
        token_budget: int,
        actor_type: str,
        actor_id: str | None,
        pending_change_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(trigger_keywords)
        ensure_json_serializable(metadata or {})
        current = self.require_entry(entry_id)
        next_version = int(current["active_version"]["version_number"]) + 1
        version_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO worldbook_versions(
                id, entry_id, version_number, trigger_keywords_json, content_text,
                content_hash, created_by_actor_type, created_by_actor_id,
                created_via_pending_change_id, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                entry_id,
                next_version,
                to_json_text(trigger_keywords),
                content_text,
                content_hash,
                actor_type,
                actor_id,
                pending_change_id,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            """
            UPDATE worldbook_entries
            SET title = ?, priority = ?, token_budget = ?, active_version_id = ?,
                updated_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (
                title,
                priority,
                token_budget,
                version_id,
                now,
                to_json_text(metadata or current.get("metadata") or {}),
                entry_id,
            ),
        )
        return self.require_entry(entry_id)

    def set_enabled(
        self,
        *,
        entry_id: str,
        enabled: bool,
        pending_change_id: str | None,
    ) -> dict[str, Any]:
        now = utc_now()
        current = self.require_entry(entry_id)
        metadata = dict(current.get("metadata") or {})
        metadata["last_state_pending_change_id"] = pending_change_id
        self._connection.execute(
            """
            UPDATE worldbook_entries
            SET enabled = ?, disabled_at = ?, updated_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (
                int(enabled),
                None if enabled else now,
                now,
                to_json_text(metadata),
                entry_id,
            ),
        )
        return self.require_entry(entry_id)

    def get_entry(self, entry_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            self._entry_select() + " WHERE e.id = ?",
            (entry_id,),
        ).fetchone()
        return self._entry_row(row) if row is not None else None

    def require_entry(self, entry_id: str) -> dict[str, Any]:
        value = self.get_entry(entry_id)
        if value is None:
            raise KeyError(entry_id)
        return value

    def list_entries(
        self,
        *,
        owner_type: str,
        owner_id: str,
        enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        clause = "" if enabled is None else " AND e.enabled = ?"
        params: list[Any] = [owner_type, owner_id]
        if enabled is not None:
            params.append(int(enabled))
        rows = self._connection.execute(
            self._entry_select()
            + f" WHERE e.owner_type = ? AND e.owner_id = ?{clause}"
            + " ORDER BY e.priority DESC, e.title, e.id",
            params,
        ).fetchall()
        return [self._entry_row(row) for row in rows]

    def list_entries_for_owners(
        self,
        *,
        owners: list[tuple[str, str]],
        enabled: bool = True,
    ) -> list[dict[str, Any]]:
        if not owners:
            return []
        conditions = " OR ".join("(e.owner_type = ? AND e.owner_id = ?)" for _ in owners)
        params: list[Any] = []
        for owner_type, owner_id in owners:
            params.extend([owner_type, owner_id])
        if enabled:
            conditions = f"({conditions}) AND e.enabled = 1"
        rows = self._connection.execute(
            self._entry_select()
            + f" WHERE {conditions}"
            + " ORDER BY e.priority DESC, e.title, e.id",
            params,
        ).fetchall()
        return [self._entry_row(row) for row in rows]

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM worldbook_versions WHERE id = ?",
            (version_id,),
        ).fetchone()
        return self._version_row(row) if row is not None else None

    def list_versions(self, entry_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM worldbook_versions WHERE entry_id = ? ORDER BY version_number DESC",
            (entry_id,),
        ).fetchall()
        return [self._version_row(row) for row in rows]

    @staticmethod
    def _entry_select() -> str:
        return """
            SELECT e.*, v.version_number, v.trigger_keywords_json, v.content_text,
                   v.content_hash, v.created_by_actor_type AS version_created_by_actor_type,
                   v.created_by_actor_id AS version_created_by_actor_id,
                   v.created_via_pending_change_id AS version_created_via_pending_change_id,
                   v.created_at AS version_created_at,
                   v.metadata_json AS version_metadata_json
            FROM worldbook_entries e
            LEFT JOIN worldbook_versions v ON v.id = e.active_version_id
        """

    @staticmethod
    def _entry_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["enabled"] = bool(data["enabled"])
        data["priority"] = int(data["priority"])
        data["token_budget"] = int(data["token_budget"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        active_version_id = data.get("active_version_id")
        active_version = None
        if active_version_id is not None:
            active_version = {
                "id": active_version_id,
                "entry_id": data["id"],
                "version_number": int(data.pop("version_number")),
                "trigger_keywords": from_json_text(data.pop("trigger_keywords_json")),
                "content_text": data.pop("content_text"),
                "content_hash": data.pop("content_hash"),
                "created_by_actor_type": data.pop("version_created_by_actor_type"),
                "created_by_actor_id": data.pop("version_created_by_actor_id"),
                "created_via_pending_change_id": data.pop("version_created_via_pending_change_id"),
                "created_at": data.pop("version_created_at"),
                "metadata": from_json_text(data.pop("version_metadata_json")),
            }
        else:
            for key in (
                "version_number",
                "trigger_keywords_json",
                "content_text",
                "content_hash",
                "version_created_by_actor_type",
                "version_created_by_actor_id",
                "version_created_via_pending_change_id",
                "version_created_at",
                "version_metadata_json",
            ):
                data.pop(key, None)
        data["active_version"] = active_version
        return data

    @staticmethod
    def _version_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["version_number"] = int(data["version_number"])
        data["trigger_keywords"] = from_json_text(data.pop("trigger_keywords_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
