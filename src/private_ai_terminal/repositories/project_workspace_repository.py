"""Repositories for M25 Project, file registry, and Canvas state."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

PROJECT_JSON_FIELDS = {"tool_settings_json", "metadata_json"}
LINK_JSON_FIELDS = {"metadata_json"}
FILE_JSON_FIELDS = {"metadata_json"}
CANVAS_STATE_JSON_FIELDS = {"metadata_json"}
CANVAS_TAB_JSON_FIELDS = {"metadata_json"}


class ProjectRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        name: str,
        description: str = "",
        default_space_id: str | None = None,
        default_model_instance_id: str | None = None,
        default_context_limit: int = 40,
        default_memory_mode: int = 1,
        tool_settings: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(tool_settings or {})
        ensure_json_serializable(metadata or {})
        project_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO projects(
                id, name, description, status, default_space_id, default_model_instance_id,
                default_context_limit, default_memory_mode, tool_settings_json,
                created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                name.strip(),
                description,
                default_space_id,
                default_model_instance_id,
                default_context_limit,
                default_memory_mode,
                to_json_text(tool_settings or {}),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(project_id)

    def get(self, project_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, project_id: str) -> dict[str, Any]:
        project = self.get(project_id)
        if project is None:
            raise KeyError(project_id)
        return project

    def list(self, *, include_archived: bool = False, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        where = "" if include_archived else "WHERE status = 'active'"
        rows = self._connection.execute(
            f"""
            SELECT * FROM projects
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (max(1, min(limit, 500)), max(0, offset)),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def update_settings(
        self,
        project_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        status: str | None = None,
        default_space_id: str | None = None,
        default_model_instance_id: str | None = None,
        default_context_limit: int | None = None,
        default_memory_mode: int | None = None,
        tool_settings: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        assignments = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        for column, value in {
            "name": name.strip() if name is not None else None,
            "description": description,
            "status": status,
            "default_space_id": default_space_id,
            "default_model_instance_id": default_model_instance_id,
            "default_context_limit": default_context_limit,
            "default_memory_mode": default_memory_mode,
        }.items():
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if tool_settings is not None:
            ensure_json_serializable(tool_settings)
            assignments.append("tool_settings_json = ?")
            params.append(to_json_text(tool_settings))
        if metadata is not None:
            ensure_json_serializable(metadata)
            assignments.append("metadata_json = ?")
            params.append(to_json_text(metadata))
        params.append(project_id)
        self._connection.execute(f"UPDATE projects SET {', '.join(assignments)} WHERE id = ?", params)
        return self.require(project_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in PROJECT_JSON_FIELDS:
            data[field.removesuffix("_json") if field.endswith("_json") else field] = from_json_text(data.pop(field))
        return data


class ProjectConversationLinkRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def link(
        self,
        *,
        project_id: str,
        conversation_id: str,
        link_type: str = "project_chat",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        existing = self.get_by_conversation(conversation_id)
        if existing is not None:
            if existing["project_id"] != project_id or existing["link_type"] != link_type or metadata is not None:
                self._connection.execute(
                    """
                    UPDATE project_conversation_links
                    SET project_id = ?, link_type = ?, metadata_json = ?
                    WHERE id = ?
                    """,
                    (project_id, link_type, to_json_text(metadata or existing.get("metadata") or {}), existing["id"]),
                )
                return self.require(str(existing["id"]))
            return existing
        link_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO project_conversation_links(id, project_id, conversation_id, link_type, created_at, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (link_id, project_id, conversation_id, link_type, now, to_json_text(metadata or {})),
        )
        return self.require(link_id)

    def require(self, link_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM project_conversation_links WHERE id = ?", (link_id,)).fetchone()
        if row is None:
            raise KeyError(link_id)
        return self._row_to_dict(row)

    def get_by_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM project_conversation_links WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list_for_project(self, project_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM project_conversation_links WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class ProjectFileRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        display_name: str,
        original_filename: str = "",
        file_kind: str = "document",
        mime_type: str = "",
        size_bytes: int = 0,
        checksum_sha256: str = "",
        storage_ref: str = "",
        storage_status: str = "registered",
        content_summary: str = "",
        text_excerpt: str = "",
        context_enabled: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        file_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO project_files(
                id, project_id, conversation_id, display_name, original_filename, file_kind,
                mime_type, size_bytes, checksum_sha256, storage_ref, storage_status,
                content_summary, text_excerpt, context_enabled, indexed_at, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                project_id,
                conversation_id,
                display_name.strip(),
                original_filename,
                file_kind,
                mime_type,
                size_bytes,
                checksum_sha256,
                storage_ref,
                storage_status,
                content_summary,
                text_excerpt,
                int(context_enabled),
                now if storage_status == "indexed" else None,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(file_id)

    def get(self, file_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM project_files WHERE id = ?", (file_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, file_id: str) -> dict[str, Any]:
        item = self.get(file_id)
        if item is None:
            raise KeyError(file_id)
        return item

    def list(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        context_enabled: bool | None = None,
        include_archived: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if conversation_id is not None:
            clauses.append("conversation_id = ?")
            params.append(conversation_id)
        if context_enabled is not None:
            clauses.append("context_enabled = ?")
            params.append(int(context_enabled))
        if not include_archived:
            clauses.append("storage_status != 'archived'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM project_files
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_context_enabled(self, file_id: str, *, context_enabled: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE project_files SET context_enabled = ?, updated_at = ? WHERE id = ?",
            (int(context_enabled), utc_now(), file_id),
        )
        return self.require(file_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["context_enabled"] = bool(data["context_enabled"])
        return data


class CanvasStateRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def ensure(self, *, owner_type: str, owner_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        existing = self.get_by_owner(owner_type=owner_type, owner_id=owner_id)
        if existing is not None:
            return existing
        ensure_json_serializable(metadata or {})
        state_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO canvas_states(id, owner_type, owner_id, is_open, active_tab_key, created_at, updated_at, metadata_json)
            VALUES (?, ?, ?, 1, NULL, ?, ?, ?)
            """,
            (state_id, owner_type, owner_id, now, now, to_json_text(metadata or {})),
        )
        return self.require(state_id)

    def get_by_owner(self, *, owner_type: str, owner_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM canvas_states WHERE owner_type = ? AND owner_id = ?",
            (owner_type, owner_id),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, state_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM canvas_states WHERE id = ?", (state_id,)).fetchone()
        if row is None:
            raise KeyError(state_id)
        return self._row_to_dict(row)

    def set_open(self, state_id: str, *, is_open: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE canvas_states SET is_open = ?, updated_at = ? WHERE id = ?",
            (int(is_open), utc_now(), state_id),
        )
        return self.require(state_id)

    def set_active_tab(self, state_id: str, *, active_tab_key: str | None) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE canvas_states SET active_tab_key = ?, updated_at = ? WHERE id = ?",
            (active_tab_key, utc_now(), state_id),
        )
        return self.require(state_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["is_open"] = bool(data["is_open"])
        return data


class CanvasTabRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def upsert(
        self,
        *,
        canvas_state_id: str,
        tab_key: str,
        title: str,
        tab_kind: str = "preview",
        source_type: str = "",
        source_id: str | None = None,
        content_snapshot: str = "",
        sort_order: int = 100,
        is_pinned: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        existing = self.get_by_key(canvas_state_id=canvas_state_id, tab_key=tab_key)
        if existing is None:
            tab_id = new_id()
            self._connection.execute(
                """
                INSERT INTO canvas_tabs(
                    id, canvas_state_id, tab_key, title, tab_kind, source_type, source_id,
                    content_snapshot, sort_order, is_pinned, created_at, updated_at, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tab_id,
                    canvas_state_id,
                    tab_key,
                    title,
                    tab_kind,
                    source_type,
                    source_id,
                    content_snapshot,
                    sort_order,
                    int(is_pinned),
                    now,
                    now,
                    to_json_text(metadata or {}),
                ),
            )
            return self.require(tab_id)
        self._connection.execute(
            """
            UPDATE canvas_tabs
            SET title = ?, tab_kind = ?, source_type = ?, source_id = ?, content_snapshot = ?,
                sort_order = ?, is_pinned = ?, updated_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (
                title,
                tab_kind,
                source_type,
                source_id,
                content_snapshot,
                sort_order,
                int(is_pinned),
                now,
                to_json_text(metadata or {}),
                existing["id"],
            ),
        )
        return self.require(str(existing["id"]))

    def get_by_key(self, *, canvas_state_id: str, tab_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM canvas_tabs WHERE canvas_state_id = ? AND tab_key = ?",
            (canvas_state_id, tab_key),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, tab_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM canvas_tabs WHERE id = ?", (tab_id,)).fetchone()
        if row is None:
            raise KeyError(tab_id)
        return self._row_to_dict(row)

    def list_for_state(self, canvas_state_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM canvas_tabs WHERE canvas_state_id = ? ORDER BY sort_order, tab_key",
            (canvas_state_id,),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["is_pinned"] = bool(data["is_pinned"])
        return data
