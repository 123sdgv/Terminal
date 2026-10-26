"""Repository for M06 conversations, message versions, and branches."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class ConversationRepository:
    """Low-level persistence for append-preserving chat structures."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_conversation(
        self,
        *,
        space_id: str,
        title: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        conversation_id = new_id()
        branch_id = new_id()
        self._connection.execute(
            """
            INSERT INTO conversations(id, space_id, title, created_at, updated_at, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (conversation_id, space_id, title, now, now, to_json_text(metadata or {})),
        )
        self._connection.execute(
            """
            INSERT INTO conversation_branches(
                id, conversation_id, branch_title, is_active, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, 1, ?, ?, ?)
            """,
            (branch_id, conversation_id, "main", now, now, to_json_text({"created_as": "root_branch"})),
        )
        self._connection.execute(
            "UPDATE conversations SET root_branch_id = ?, active_branch_id = ? WHERE id = ?",
            (branch_id, branch_id, conversation_id),
        )
        return self.require_conversation(conversation_id)

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        return self._conversation_row(row) if row else None

    def require_conversation(self, conversation_id: str) -> dict[str, Any]:
        row = self.get_conversation(conversation_id)
        if row is None:
            raise KeyError(conversation_id)
        return row

    def list_conversations(
        self,
        *,
        limit: int = 30,
        status: str = "active",
        space_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 200))
        if space_ids is not None:
            if not space_ids:
                return []
            ordered_ids = sorted(space_ids)
            placeholders = ",".join("?" for _ in ordered_ids)
            rows = self._connection.execute(
                f"""
                SELECT * FROM conversations
                WHERE status = ? AND space_id IN ({placeholders})
                ORDER BY updated_at DESC, created_at DESC, id DESC
                LIMIT ?
                """,
                (status, *ordered_ids, safe_limit),
            ).fetchall()
        else:
            rows = self._connection.execute(
                """
                SELECT * FROM conversations
                WHERE status = ?
                ORDER BY updated_at DESC, created_at DESC, id DESC
                LIMIT ?
                """,
                (status, safe_limit),
            ).fetchall()
        return [self._conversation_row(row) for row in rows]


    def update_conversation_title(self, conversation_id: str, *, title: str) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (title.strip(), utc_now(), conversation_id),
        )
        return self.require_conversation(conversation_id)


    def set_conversation_status(self, conversation_id: str, *, status: str) -> dict[str, Any]:
        now = utc_now()
        if status == "archived":
            self._connection.execute(
                "UPDATE conversations SET status = ?, archived_at = COALESCE(archived_at, ?), updated_at = ? WHERE id = ?",
                (status, now, now, conversation_id),
            )
        elif status == "deleted_soft":
            self._connection.execute(
                "UPDATE conversations SET status = ?, deleted_at = COALESCE(deleted_at, ?), updated_at = ? WHERE id = ?",
                (status, now, now, conversation_id),
            )
        else:
            self._connection.execute(
                "UPDATE conversations SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, conversation_id),
            )
        return self.require_conversation(conversation_id)

    def get_branch(self, branch_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM conversation_branches WHERE id = ?", (branch_id,)).fetchone()
        return self._branch_row(row) if row else None

    def list_branches(self, conversation_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM conversation_branches WHERE conversation_id = ? ORDER BY created_at, id",
            (conversation_id,),
        ).fetchall()
        return [self._branch_row(row) for row in rows]

    def create_branch(
        self,
        *,
        conversation_id: str,
        parent_branch_id: str,
        forked_from_message_id: str,
        forked_from_version_id: str,
        branch_title: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        branch_id = new_id()
        self._connection.execute(
            """
            INSERT INTO conversation_branches(
                id, conversation_id, parent_branch_id, forked_from_message_id,
                forked_from_version_id, branch_title, is_active, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                branch_id,
                conversation_id,
                parent_branch_id,
                forked_from_message_id,
                forked_from_version_id,
                branch_title,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            "UPDATE conversations SET active_branch_id = ?, updated_at = ? WHERE id = ?",
            (branch_id, now, conversation_id),
        )
        return self._branch_row(self._connection.execute("SELECT * FROM conversation_branches WHERE id = ?", (branch_id,)).fetchone())

    def create_message_with_version(
        self,
        *,
        conversation_id: str,
        branch_id: str,
        parent_message_id: str | None,
        role: str,
        author_type: str,
        author_model_instance_id: str | None,
        space_id: str,
        content: str,
        created_by: str,
        token_count: int | None = None,
        token_status: str = "unknown",
        metadata: dict[str, Any] | None = None,
        version_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        ensure_json_serializable(version_metadata or {})
        now = utc_now()
        message_id = new_id()
        version_id = new_id()
        char_count = len(content)
        self._connection.execute(
            """
            INSERT INTO messages(
                id, conversation_id, branch_id, parent_message_id, role, author_type,
                author_model_instance_id, space_id, active_version_id, token_count, char_count,
                token_status, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                conversation_id,
                branch_id,
                parent_message_id,
                role,
                author_type,
                author_model_instance_id,
                space_id,
                version_id,
                token_count,
                char_count,
                token_status,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            """
            INSERT INTO message_versions(
                id, message_id, version_number, content, created_by, created_at, edit_reason,
                token_count, char_count, token_status, is_user_edited_assistant_message, metadata_json
            )
            VALUES (?, ?, 1, ?, ?, ?, '', ?, ?, ?, 0, ?)
            """,
            (
                version_id,
                message_id,
                content,
                created_by,
                now,
                token_count,
                char_count,
                token_status,
                to_json_text(version_metadata or {}),
            ),
        )
        self._insert_token_stats(
            message_id=message_id,
            version_id=version_id,
            token_count=token_count,
            char_count=char_count,
            token_status=token_status,
            tokenizer_name="",
            metadata={"source": "message_create"},
        )
        self._connection.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
        return self.require_message(message_id)

    def require_message(self, message_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if row is None:
            raise KeyError(message_id)
        return self._message_row(row)

    def get_message(self, message_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        return self._message_row(row) if row else None

    def list_messages_for_branch(self, conversation_id: str, branch_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM messages
            WHERE conversation_id = ? AND branch_id = ? AND status != 'deleted_soft'
            ORDER BY created_at, rowid
            """,
            (conversation_id, branch_id),
        ).fetchall()
        return [self._message_row(row) for row in rows]

    def list_all_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at, rowid",
            (conversation_id,),
        ).fetchall()
        return [self._message_row(row) for row in rows]

    def list_versions(self, message_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM message_versions WHERE message_id = ? ORDER BY version_number",
            (message_id,),
        ).fetchall()
        return [self._version_row(row) for row in rows]

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM message_versions WHERE id = ?", (version_id,)).fetchone()
        return self._version_row(row) if row else None

    def create_new_version(
        self,
        *,
        message_id: str,
        content: str,
        created_by: str,
        edit_reason: str = "",
        token_count: int | None = None,
        token_status: str = "unknown",
        is_user_edited_assistant_message: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        message = self.require_message(message_id)
        row = self._connection.execute(
            "SELECT COALESCE(MAX(version_number), 0) + 1 AS next_version FROM message_versions WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        version_number = int(row["next_version"])
        version_id = new_id()
        now = utc_now()
        char_count = len(content)
        self._connection.execute(
            """
            INSERT INTO message_versions(
                id, message_id, version_number, content, created_by, created_at, edit_reason,
                token_count, char_count, token_status, is_user_edited_assistant_message, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                message_id,
                version_number,
                content,
                created_by,
                now,
                edit_reason,
                token_count,
                char_count,
                token_status,
                int(is_user_edited_assistant_message),
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            """
            UPDATE messages
            SET active_version_id = ?, token_count = ?, char_count = ?, token_status = ?,
                is_edited = 1, updated_at = ?
            WHERE id = ?
            """,
            (version_id, token_count, char_count, token_status, now, message_id),
        )
        self._insert_token_stats(
            message_id=message_id,
            version_id=version_id,
            token_count=token_count,
            char_count=char_count,
            token_status=token_status,
            tokenizer_name="",
            metadata={"source": "message_edit", "previous_active_version_id": message["active_version_id"]},
        )
        return self._version_row(self._connection.execute("SELECT * FROM message_versions WHERE id = ?", (version_id,)).fetchone())

    def set_message_status(self, message_id: str, *, status: str) -> None:
        now = utc_now()
        archived_at = now if status == "archived" else None
        deleted_at = now if status == "deleted_soft" else None
        self._connection.execute(
            """
            UPDATE messages SET status = ?, archived_at = COALESCE(archived_at, ?),
                deleted_at = COALESCE(deleted_at, ?), updated_at = ? WHERE id = ?
            """,
            (status, archived_at, deleted_at, now, message_id),
        )

    def set_conversation_context_start(self, conversation_id: str, message_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            "UPDATE conversations SET context_start_message_id = ?, updated_at = ? WHERE id = ?",
            (message_id, now, conversation_id),
        )
        return self.require_conversation(conversation_id)

    def _insert_token_stats(
        self,
        *,
        message_id: str,
        version_id: str,
        token_count: int | None,
        char_count: int,
        token_status: str,
        tokenizer_name: str,
        metadata: dict[str, Any],
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO message_token_stats(
                id, message_id, message_version_id, token_count, char_count,
                token_status, tokenizer_name, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id(),
                message_id,
                version_id,
                token_count,
                char_count,
                token_status,
                tokenizer_name,
                utc_now(),
                to_json_text(metadata),
            ),
        )

    def _conversation_row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _branch_row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["is_active"] = bool(item["is_active"])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _message_row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["is_edited"] = bool(item["is_edited"])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _version_row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["is_user_edited_assistant_message"] = bool(item["is_user_edited_assistant_message"])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item
