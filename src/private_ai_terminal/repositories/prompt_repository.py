"""Repository for prompts and prompt versions."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class PromptRepository:
    """Creates immutable prompt versions through an explicit repository method."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_prompt(
        self,
        *,
        prompt_key: str,
        title: str,
        content: str,
        description: str = "",
        created_by: str = "system",
        metadata: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        prompt_id = new_id()
        version_id = new_id()
        metadata_text = to_json_text(metadata or {})
        self._connection.execute(
            """
            INSERT INTO prompts(
                id, prompt_key, title, description, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (prompt_id, prompt_key, title, description, now, now, metadata_text),
        )
        self._connection.execute(
            """
            INSERT INTO prompt_versions(
                id, prompt_id, version_number, content, content_text_count,
                change_reason, created_by, is_current, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, 1, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (version_id, prompt_id, content, len(content), "initial version", created_by, now, now, metadata_text),
        )
        self._connection.execute(
            "UPDATE prompts SET current_version_id = ?, updated_at = ? WHERE id = ?",
            (version_id, now, prompt_id),
        )
        return prompt_id, version_id

    def add_version(
        self,
        prompt_id: str,
        content: str,
        *,
        change_reason: str,
        created_by: str = "system",
        metadata: dict[str, Any] | None = None,
    ) -> str:
        ensure_json_serializable(metadata or {})
        row = self._connection.execute(
            "SELECT COALESCE(MAX(version_number), 0) AS max_version FROM prompt_versions WHERE prompt_id = ?",
            (prompt_id,),
        ).fetchone()
        version_number = int(row["max_version"]) + 1
        now = utc_now()
        version_id = new_id()
        self._connection.execute(
            "UPDATE prompt_versions SET is_current = 0, updated_at = ? WHERE prompt_id = ?",
            (now, prompt_id),
        )
        self._connection.execute(
            """
            INSERT INTO prompt_versions(
                id, prompt_id, version_number, content, content_text_count,
                change_reason, created_by, is_current, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                version_id,
                prompt_id,
                version_number,
                content,
                len(content),
                change_reason,
                created_by,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            "UPDATE prompts SET current_version_id = ?, updated_at = ? WHERE id = ?",
            (version_id, now, prompt_id),
        )
        return version_id

    def get_by_key(self, prompt_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT
                prompts.*,
                prompt_versions.version_number AS current_version_number,
                prompt_versions.content AS current_content,
                prompt_versions.content_text_count AS current_content_text_count,
                prompt_versions.change_reason AS current_change_reason,
                prompt_versions.created_by AS current_created_by,
                prompt_versions.created_at AS current_version_created_at
            FROM prompts
            LEFT JOIN prompt_versions ON prompts.current_version_id = prompt_versions.id
            WHERE prompts.prompt_key = ? AND prompts.is_archived = 0
            """,
            (prompt_key,),
        ).fetchone()
        if row is None:
            return None
        return self._prompt_row_to_dict(row)

    def get(self, prompt_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT
                prompts.*,
                prompt_versions.version_number AS current_version_number,
                prompt_versions.content AS current_content,
                prompt_versions.content_text_count AS current_content_text_count,
                prompt_versions.change_reason AS current_change_reason,
                prompt_versions.created_by AS current_created_by,
                prompt_versions.created_at AS current_version_created_at
            FROM prompts
            LEFT JOIN prompt_versions ON prompts.current_version_id = prompt_versions.id
            WHERE prompts.id = ? AND prompts.is_archived = 0
            """,
            (prompt_id,),
        ).fetchone()
        if row is None:
            return None
        return self._prompt_row_to_dict(row)

    def list_prompts(self) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT
                prompts.*,
                prompt_versions.version_number AS current_version_number,
                prompt_versions.content AS current_content,
                prompt_versions.content_text_count AS current_content_text_count,
                prompt_versions.change_reason AS current_change_reason,
                prompt_versions.created_by AS current_created_by,
                prompt_versions.created_at AS current_version_created_at
            FROM prompts
            LEFT JOIN prompt_versions ON prompts.current_version_id = prompt_versions.id
            WHERE prompts.is_archived = 0
            ORDER BY prompts.prompt_key
            """
        ).fetchall()
        return [self._prompt_row_to_dict(row) for row in rows]

    def list_versions(self, prompt_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM prompt_versions
            WHERE prompt_id = ?
            ORDER BY version_number
            """,
            (prompt_id,),
        ).fetchall()
        return [self._version_row_to_dict(row) for row in rows]

    def _prompt_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        from private_ai_terminal.db.common import from_json_text

        data = dict(row)
        data["is_archived"] = bool(data["is_archived"])
        data["metadata_json"] = from_json_text(str(data["metadata_json"]))
        if data.get("current_version_number") is not None:
            data["current_version"] = {
                "id": data.get("current_version_id"),
                "version_number": data.pop("current_version_number"),
                "content": data.pop("current_content"),
                "content_text_count": data.pop("current_content_text_count"),
                "change_reason": data.pop("current_change_reason"),
                "created_by": data.pop("current_created_by"),
                "created_at": data.pop("current_version_created_at"),
            }
        else:
            for key in [
                "current_version_number",
                "current_content",
                "current_content_text_count",
                "current_change_reason",
                "current_created_by",
                "current_version_created_at",
            ]:
                data.pop(key, None)
            data["current_version"] = None
        return data

    def _version_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        from private_ai_terminal.db.common import from_json_text

        data = dict(row)
        data["is_current"] = bool(data["is_current"])
        data["is_archived"] = bool(data["is_archived"])
        data["metadata_json"] = from_json_text(str(data["metadata_json"]))
        return data
