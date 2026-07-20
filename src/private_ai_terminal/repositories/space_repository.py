"""Repository for M03 tree-shaped Space rows."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

SPACE_JSON_FIELDS = (
    "default_core_ai_policy",
    "default_external_api_policy",
    "default_local_compression_policy",
    "metadata_json",
)


class SpaceRepository:
    """Persists spaces while leaving hierarchy rules to SpaceService."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def get(self, space_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM spaces WHERE id = ?", (space_id,)).fetchone()
        if row is None:
            return None
        return self._to_dict(row)

    def get_by_app_type(self, app_type: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM spaces WHERE app_type = ? LIMIT 1", (app_type,)).fetchone()
        if row is None:
            return None
        return self._to_dict(row)

    def list_all(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        where = "" if include_archived else "WHERE is_archived = 0"
        rows = self._connection.execute(
            f"SELECT * FROM spaces {where} ORDER BY COALESCE(parent_id, ''), sort_order, name"
        ).fetchall()
        return [self._to_dict(row) for row in rows]

    def list_children(self, parent_id: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
        archived_clause = "" if include_archived else "AND is_archived = 0"
        rows = self._connection.execute(
            f"""
            SELECT * FROM spaces
            WHERE parent_id = ? {archived_clause}
            ORDER BY sort_order, name
            """,
            (parent_id,),
        ).fetchall()
        return [self._to_dict(row) for row in rows]

    def descendant_ids(self, space_id: str, *, include_archived: bool = True) -> set[str]:
        archived_clause = "" if include_archived else "AND is_archived = 0"
        rows = self._connection.execute(
            f"""
            WITH RECURSIVE descendants(id) AS (
                SELECT id FROM spaces WHERE parent_id = ? {archived_clause}
                UNION ALL
                SELECT spaces.id
                FROM spaces
                JOIN descendants ON spaces.parent_id = descendants.id
                {"WHERE spaces.is_archived = 0" if not include_archived else ""}
            )
            SELECT id FROM descendants
            """,
            (space_id,),
        ).fetchall()
        return {str(row["id"]) for row in rows}

    def create(
        self,
        *,
        parent_id: str | None,
        space_type: str,
        name: str,
        app_type: str | None = None,
        icon: str = "",
        description: str = "",
        default_memory_mode: int = 0,
        default_context_limit: int = 40,
        default_core_ai_policy: dict[str, Any] | None = None,
        default_external_api_policy: dict[str, Any] | None = None,
        default_local_compression_policy: dict[str, Any] | None = None,
        sort_order: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        for value in (
            default_core_ai_policy or {},
            default_external_api_policy or {},
            default_local_compression_policy or {},
            metadata or {},
        ):
            ensure_json_serializable(value)
        now = utc_now()
        space_id = new_id()
        resolved_sort_order = self.next_sort_order(parent_id) if sort_order is None else sort_order
        self._connection.execute(
            """
            INSERT INTO spaces(
                id, parent_id, space_type, app_type, name, icon, description,
                default_memory_mode, default_context_limit, default_core_ai_policy,
                default_external_api_policy, default_local_compression_policy,
                sort_order, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                space_id,
                parent_id,
                space_type,
                app_type,
                name,
                icon,
                description,
                default_memory_mode,
                default_context_limit,
                to_json_text(default_core_ai_policy or {}),
                to_json_text(default_external_api_policy or {}),
                to_json_text(default_local_compression_policy or {}),
                resolved_sort_order,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return space_id

    def update_parent_and_sort(self, space_id: str, parent_id: str, sort_order: int) -> None:
        self._connection.execute(
            """
            UPDATE spaces
            SET parent_id = ?, sort_order = ?, updated_at = ?
            WHERE id = ?
            """,
            (parent_id, sort_order, utc_now(), space_id),
        )

    def update_sort_order(self, space_id: str, sort_order: int) -> None:
        self._connection.execute(
            "UPDATE spaces SET sort_order = ?, updated_at = ? WHERE id = ?",
            (sort_order, utc_now(), space_id),
        )

    def set_archive_state(self, space_id: str, *, is_archived: bool) -> None:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE spaces
            SET is_archived = ?, archived_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (int(is_archived), now if is_archived else None, now, space_id),
        )

    def next_sort_order(self, parent_id: str | None) -> int:
        if parent_id is None:
            row = self._connection.execute("SELECT COALESCE(MAX(sort_order), 0) AS max_sort FROM spaces WHERE parent_id IS NULL").fetchone()
        else:
            row = self._connection.execute(
                "SELECT COALESCE(MAX(sort_order), 0) AS max_sort FROM spaces WHERE parent_id = ?",
                (parent_id,),
            ).fetchone()
        return int(row["max_sort"]) + 10

    def _to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in SPACE_JSON_FIELDS:
            data[field] = from_json_text(str(data[field]))
        data["is_archived"] = bool(data["is_archived"])
        return data
