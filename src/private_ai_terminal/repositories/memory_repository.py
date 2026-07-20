"""Repositories for M11 Space/Object memory cards and links."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

MEMORY_JSON_COLUMNS = {
    "tags_json": "tags",
    "metadata_json": "metadata",
}
LINK_JSON_COLUMNS = {"metadata_json": "metadata"}


class MemoryRepository:
    """Persists local memory cards without allowing direct deletion."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_card(
        self,
        *,
        owner_scope: str,
        owner_space_id: str | None,
        owner_object_id: str | None,
        title: str,
        summary: str,
        content: str = "",
        status: str = "candidate",
        card_type: str = "note",
        tags: list[str] | None = None,
        visibility: str = "local",
        priority: int = 0,
        confidence: float | None = None,
        source_space_id: str | None = None,
        source_conversation_id: str | None = None,
        source_message_id: str | None = None,
        created_by_actor_type: str = "system",
        created_by_actor_id: str | None = None,
        created_by_model_instance_id: str | None = None,
        created_via_pending_change_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(tags or [])
        ensure_json_serializable(metadata or {})
        now = utc_now()
        card_id = new_id()
        self._connection.execute(
            """
            INSERT INTO memory_cards(
                id, owner_scope, owner_space_id, owner_object_id, source_space_id,
                source_conversation_id, source_message_id, card_type, status, title,
                summary, content, tags_json, visibility, priority, confidence, version,
                created_by_actor_type, created_by_actor_id, created_by_model_instance_id,
                created_via_pending_change_id, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                card_id,
                owner_scope,
                owner_space_id,
                owner_object_id,
                source_space_id,
                source_conversation_id,
                source_message_id,
                card_type,
                status,
                title.strip(),
                summary.strip(),
                content,
                to_json_text(tags or []),
                visibility,
                int(priority),
                confidence,
                created_by_actor_type,
                created_by_actor_id,
                created_by_model_instance_id,
                created_via_pending_change_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_card(card_id)

    def require_card(self, card_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM memory_cards WHERE id = ?", (card_id,)).fetchone()
        if row is None:
            raise KeyError(card_id)
        return self._row_to_card(row)

    def get_card(self, card_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM memory_cards WHERE id = ?", (card_id,)).fetchone()
        return self._row_to_card(row) if row is not None else None

    def list_cards(
        self,
        *,
        owner_scope: str | None = None,
        owner_space_id: str | None = None,
        owner_object_id: str | None = None,
        statuses: list[str] | None = None,
        include_public_core: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_scope is not None:
            clauses.append("owner_scope = ?")
            params.append(owner_scope)
        elif not include_public_core:
            clauses.append("owner_scope != 'public_core'")
        if owner_space_id is not None:
            clauses.append("owner_space_id = ?")
            params.append(owner_space_id)
        if owner_object_id is not None:
            clauses.append("owner_object_id = ?")
            params.append(owner_object_id)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            params.extend(statuses)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM memory_cards
            {where}
            ORDER BY priority DESC, updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_card(row) for row in rows]

    def search_cards(
        self,
        *,
        query: str,
        owner_scope: str | None = None,
        owner_space_id: str | None = None,
        owner_object_id: str | None = None,
        statuses: list[str] | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        like = f"%{query.strip()}%"
        clauses = ["(title LIKE ? OR summary LIKE ? OR content LIKE ?)"]
        params: list[Any] = [like, like, like]
        if owner_scope is not None:
            clauses.append("owner_scope = ?")
            params.append(owner_scope)
        if owner_space_id is not None:
            clauses.append("owner_space_id = ?")
            params.append(owner_space_id)
        if owner_object_id is not None:
            clauses.append("owner_object_id = ?")
            params.append(owner_object_id)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            params.extend(statuses)
        rows = self._connection.execute(
            f"""
            SELECT * FROM memory_cards
            WHERE {' AND '.join(clauses)}
            ORDER BY priority DESC, updated_at DESC, created_at DESC, id DESC
            LIMIT ?
            """,
            [*params, max(1, min(limit, 200))],
        ).fetchall()
        return [self._row_to_card(row) for row in rows]

    def set_status(
        self,
        card_id: str,
        *,
        status: str,
        pending_change_id: str | None = None,
        deprecated_by_card_id: str | None = None,
        conflict_group_id: str | None = None,
        visibility: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        assignments = ["status = ?", "updated_at = ?"]
        params: list[Any] = [status, now]
        if pending_change_id is not None:
            assignments.append("created_via_pending_change_id = ?")
            params.append(pending_change_id)
        if visibility is not None:
            assignments.append("visibility = ?")
            params.append(visibility)
        if status == "archived":
            assignments.append("archived_at = COALESCE(archived_at, ?)")
            params.append(now)
        if deprecated_by_card_id is not None:
            assignments.append("deprecated_by_card_id = ?")
            params.append(deprecated_by_card_id)
        if conflict_group_id is not None:
            assignments.append("conflict_group_id = ?")
            params.append(conflict_group_id)
        params.append(card_id)
        self._connection.execute(f"UPDATE memory_cards SET {', '.join(assignments)} WHERE id = ?", params)
        return self.require_card(card_id)

    def update_card(
        self,
        card_id: str,
        *,
        title: str | None = None,
        summary: str | None = None,
        content: str | None = None,
        card_type: str | None = None,
        tags: list[str] | None = None,
        visibility: str | None = None,
        priority: int | None = None,
        confidence: float | None = None,
        metadata: dict[str, Any] | None = None,
        pending_change_id: str | None = None,
    ) -> dict[str, Any]:
        assignments = ["updated_at = ?", "version = version + 1"]
        params: list[Any] = [utc_now()]
        values = {
            "title": title.strip() if title is not None else None,
            "summary": summary.strip() if summary is not None else None,
            "content": content,
            "card_type": card_type,
            "visibility": visibility,
            "priority": priority,
            "confidence": confidence,
        }
        for column, value in values.items():
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if tags is not None:
            ensure_json_serializable(tags)
            assignments.append("tags_json = ?")
            params.append(to_json_text(tags))
        if metadata is not None:
            ensure_json_serializable(metadata)
            assignments.append("metadata_json = ?")
            params.append(to_json_text(metadata))
        if pending_change_id is not None:
            assignments.append("created_via_pending_change_id = ?")
            params.append(pending_change_id)
        if visibility is not None:
            assignments.append("visibility = ?")
            params.append(visibility)
        params.append(card_id)
        self._connection.execute(f"UPDATE memory_cards SET {', '.join(assignments)} WHERE id = ?", params)
        return self.require_card(card_id)

    def create_link(
        self,
        *,
        memory_card_id: str,
        link_type: str,
        target_type: str,
        target_id: str,
        relation: str = "",
        snapshot_title: str = "",
        snapshot_summary: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        link_id = new_id()
        self._connection.execute(
            """
            INSERT INTO memory_links(
                id, memory_card_id, link_type, target_type, target_id, relation,
                snapshot_title, snapshot_summary, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                link_id,
                memory_card_id,
                link_type,
                target_type,
                target_id,
                relation,
                snapshot_title,
                snapshot_summary,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self._row_to_link(
            self._connection.execute("SELECT * FROM memory_links WHERE id = ?", (link_id,)).fetchone()
        )

    def list_links(self, memory_card_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM memory_links
            WHERE memory_card_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (memory_card_id,),
        ).fetchall()
        return [self._row_to_link(row) for row in rows]

    def _row_to_card(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for column, public_name in MEMORY_JSON_COLUMNS.items():
            data[public_name] = from_json_text(data.pop(column))
        return data

    def _row_to_link(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for column, public_name in LINK_JSON_COLUMNS.items():
            data[public_name] = from_json_text(data.pop(column))
        return data
