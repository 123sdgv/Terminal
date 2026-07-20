"""Repository for backup metadata rows."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class BackupRepository:
    """Stores metadata for database backup and restore drills."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def insert_metadata(
        self,
        *,
        source_database_path: str,
        backup_path: str,
        size_bytes: int,
        sha256: str,
        backup_type: str = "snapshot",
        status: str = "created",
        reason: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> str:
        ensure_json_serializable(metadata or {})
        backup_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO backups(
                id, backup_type, source_database_path, backup_path, size_bytes, sha256,
                reason, status, created_at, completed_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                backup_id,
                backup_type,
                source_database_path,
                backup_path,
                size_bytes,
                sha256,
                reason,
                status,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return backup_id
