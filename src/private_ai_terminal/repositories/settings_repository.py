"""Repository for the settings table."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable, infer_json_type


class SettingsRepository:
    """Persists global and scoped settings without storing API key plaintext."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def set_value(
        self,
        key: str,
        value: Any,
        *,
        scope_type: str = "global",
        scope_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        is_secret: bool = False,
    ) -> str:
        ensure_json_serializable(value)
        ensure_json_serializable(metadata or {})
        now = utc_now()
        existing = self._connection.execute(
            """
            SELECT id FROM settings
            WHERE scope_type = ? AND COALESCE(scope_id, '') = COALESCE(?, '')
              AND key = ? AND is_archived = 0
            """,
            (scope_type, scope_id, key),
        ).fetchone()
        payload = to_json_text(value)
        metadata_text = to_json_text(metadata or {})
        value_type = infer_json_type(value)
        if existing:
            setting_id = str(existing["id"])
            self._connection.execute(
                """
                UPDATE settings
                SET value_json = ?, value_type = ?, is_secret = ?, updated_at = ?, metadata_json = ?
                WHERE id = ?
                """,
                (payload, value_type, int(is_secret), now, metadata_text, setting_id),
            )
            return setting_id
        setting_id = new_id()
        self._connection.execute(
            """
            INSERT INTO settings(
                id, scope_type, scope_id, key, value_json, value_type, is_secret,
                created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (setting_id, scope_type, scope_id, key, payload, value_type, int(is_secret), now, now, metadata_text),
        )
        return setting_id

    def get_value(self, key: str, *, scope_type: str = "global", scope_id: str | None = None) -> Any:
        row = self._connection.execute(
            """
            SELECT value_json FROM settings
            WHERE scope_type = ? AND COALESCE(scope_id, '') = COALESCE(?, '')
              AND key = ? AND is_archived = 0
            """,
            (scope_type, scope_id, key),
        ).fetchone()
        if row is None:
            return None
        return from_json_text(str(row["value_json"]))

    def archive(self, setting_id: str) -> None:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE settings
            SET is_archived = 1, archived_at = ?, updated_at = ?
            WHERE id = ? AND is_archived = 0
            """,
            (now, now, setting_id),
        )


    def get_row(self, key: str, *, scope_type: str = "global", scope_id: str | None = None) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM settings
            WHERE scope_type = ? AND COALESCE(scope_id, '') = COALESCE(?, '')
              AND key = ? AND is_archived = 0
            """,
            (scope_type, scope_id, key),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_dict(row)

    def list_active(self, *, scope_type: str | None = None, scope_id: str | None = None) -> list[dict[str, Any]]:
        clauses = ["is_archived = 0"]
        params: list[Any] = []
        if scope_type is not None:
            clauses.append("scope_type = ?")
            params.append(scope_type)
        if scope_id is not None:
            clauses.append("COALESCE(scope_id, '') = COALESCE(?, '')")
            params.append(scope_id)
        rows = self._connection.execute(
            f"SELECT * FROM settings WHERE {' AND '.join(clauses)} ORDER BY scope_type, COALESCE(scope_id, ''), key",
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["value_json"] = from_json_text(str(data["value_json"]))
        data["metadata_json"] = from_json_text(str(data["metadata_json"]))
        data["is_secret"] = bool(data["is_secret"])
        data["is_archived"] = bool(data["is_archived"])
        return data
