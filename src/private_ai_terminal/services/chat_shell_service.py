"""M10 backend view service for unified chat UI."""

from __future__ import annotations

import inspect
import sqlite3
from typing import Any, Callable

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import from_json_text
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.core_ai.invocation_service import CoreAIInvocationService
from private_ai_terminal.services.conversation_service import ConversationService


class ChatShellService:
    """Aggregates persisted chat, branch, version, and context records for the UI."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def conversation_view(self, conversation_id: str, branch_id: str | None = None) -> dict[str, Any]:
        connection = connect_sqlite(self._settings.database_path)
        try:
            conversation = self._one(connection, "conversations", conversation_id)
            if conversation is None:
                raise AppError("PTA-CHAT-0404", "Conversation not found.", 404)
            branches = self._select_where(connection, "conversation_branches", "conversation_id = ?", (conversation_id,))
            selected_branch_id = branch_id or conversation.get("active_branch_id")
            branch = self._find_branch(branches, str(selected_branch_id)) if selected_branch_id else None
            if branch is None and branches:
                branch = branches[0]
            path_messages = self._collect_branch_path(connection, branches, branch) if branch else []
            message_ids = [str(message["id"]) for message in path_messages]
            versions_by_message = self._versions_by_message(connection, message_ids)
            token_stats_by_message = self._token_stats_by_message(connection, message_ids)
            invocation_by_assistant = self._latest_invocations_by_assistant(connection, message_ids)
            context_summaries = self._context_summaries(connection, invocation_by_assistant)
        finally:
            close_quietly(connection)
        messages = []
        for message in path_messages:
            message_id = str(message["id"])
            versions = versions_by_message.get(message_id, [])
            active_version = self._active_version(message, versions)
            invocation = invocation_by_assistant.get(message_id)
            context_record_id = None
            if invocation:
                context_record_id = invocation.get("context_record_id")
            messages.append(
                {
                    "message": message,
                    "active_version": active_version,
                    "versions_summary": self._versions_summary(message, versions),
                    "token_stats": token_stats_by_message.get(message_id),
                    "core_ai_invocation": invocation,
                    "context_badge_summary": context_summaries.get(str(context_record_id)) if context_record_id else None,
                }
            )
        return {
            "conversation": conversation,
            "active_branch": branch,
            "branch_tree": self._build_branch_tree(branches),
            "messages_on_active_path": messages,
            "operation_capabilities": {
                "edit_user_message": True,
                "edit_assistant_message": True,
                "versions": True,
                "regenerate": True,
                "truncate": True,
                "new_from_message": True,
                "ui_direct_database_access": False,
            },
        }

    def message_versions(self, message_id: str) -> dict[str, Any]:
        connection = connect_sqlite(self._settings.database_path)
        try:
            message = self._one(connection, "messages", message_id)
            if message is None:
                raise AppError("PTA-CHAT-0404", "Message not found.", 404)
            versions = self._select_where(connection, "message_versions", "message_id = ?", (message_id,), order_by="version_number, created_at, id")
        finally:
            close_quietly(connection)
        return {"message": message, "versions": versions, "active_version": self._active_version(message, versions)}

    def edit_message(self, *, message_id: str, content: str, request_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        service = ConversationService(self._settings)
        method = getattr(service, "edit_message")
        return self._call_service_method(
            method,
            {
                "message_id": message_id,
                "content": content,
                "request_id": request_id,
                "metadata": metadata or {"operation": "m10.ui.edit_message"},
            },
        )

    def regenerate(
        self,
        *,
        conversation_id: str,
        message_id: str,
        request_id: str,
        core_ai_type: str | None = None,
        scenario: str | None = None,
        timeout_seconds: float = 30.0,
        retry_count: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return CoreAIInvocationService(self._settings).retry(
            conversation_id=conversation_id,
            source_message_id=message_id,
            request_id=request_id,
            core_ai_type=core_ai_type,
            scenario=scenario,
            timeout_seconds=timeout_seconds,
            retry_count=retry_count,
            metadata=metadata or {"operation": "m10.ui.regenerate"},
        )

    def save_and_send(
        self,
        *,
        conversation_id: str,
        message_id: str,
        content: str,
        request_id: str,
        core_ai_type: str,
        expected_active_version_id: str | None = None,
        scenario: str | None = None,
        timeout_seconds: float = 30.0,
        retry_count: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return CoreAIInvocationService(self._settings).save_and_send(
            conversation_id=conversation_id,
            message_id=message_id,
            content=content,
            core_ai_type=core_ai_type,
            expected_active_version_id=expected_active_version_id,
            request_id=request_id,
            scenario=scenario,
            timeout_seconds=timeout_seconds,
            retry_count=retry_count,
            metadata=metadata or {"operation": "m10.ui.save_and_send"},
        )

    def truncate(self, *, conversation_id: str, message_id: str, request_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        service = ConversationService(self._settings)
        return self._call_first_available(
            service,
            (
                "truncate_from_message",
                "truncate_conversation_from_message",
                "create_truncated_branch",
                "truncate_conversation",
            ),
            {
                "conversation_id": conversation_id,
                "message_id": message_id,
                "expected_conversation_id": conversation_id,
                "request_id": request_id,
                "metadata": metadata or {"operation": "m10.ui.truncate"},
            },
        )

    def new_from_message(
        self,
        *,
        conversation_id: str,
        message_id: str,
        title: str | None,
        request_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return ConversationService(self._settings).new_conversation_from_message(
            conversation_id=conversation_id,
            message_id=message_id,
            title=title,
            request_id=request_id,
            metadata=metadata or {"operation": "m10.ui.new_from_message"},
        )

    def _call_first_available(self, service: ConversationService, names: tuple[str, ...], values: dict[str, Any]) -> dict[str, Any]:
        for name in names:
            method = getattr(service, name, None)
            if callable(method):
                return self._call_service_method(method, values)
        raise AppError(
            "PTA-M10-0501",
            "The installed M06 conversation service does not expose this chat operation yet.",
            501,
        )

    def _call_service_method(self, method: Callable[..., dict[str, Any]], values: dict[str, Any]) -> dict[str, Any]:
        signature = inspect.signature(method)
        kwargs = {key: value for key, value in values.items() if key in signature.parameters and value is not None}
        return method(**kwargs)

    def _collect_branch_path(
        self,
        connection: sqlite3.Connection,
        branches: list[dict[str, Any]],
        branch: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        if branch is None:
            return []
        messages: list[dict[str, Any]] = []
        parent_branch_id = branch.get("parent_branch_id")
        if parent_branch_id:
            parent = self._find_branch(branches, str(parent_branch_id))
            parent_messages = self._collect_branch_path(connection, branches, parent)
            forked_from_message_id = branch.get("forked_from_message_id")
            if forked_from_message_id:
                forked_from_version_id = branch.get("forked_from_version_id")
                for message in parent_messages:
                    selected_message = dict(message)
                    if str(message.get("id")) == str(forked_from_message_id) and forked_from_version_id:
                        selected_message["active_version_id"] = str(forked_from_version_id)
                        selected_message["branch_frozen_version_id"] = str(forked_from_version_id)
                    messages.append(selected_message)
                    if str(message.get("id")) == str(forked_from_message_id):
                        break
            else:
                messages.extend(parent_messages)
        current_messages = self._select_where(
            connection,
            "messages",
            "conversation_id = ? AND branch_id = ?",
            (str(branch["conversation_id"]), str(branch["id"])),
            order_by="created_at, id",
        )
        messages.extend(self._order_branch_messages(current_messages))
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for message in messages:
            message_id = str(message["id"])
            if message_id not in seen:
                seen.add(message_id)
                deduped.append(message)
        return deduped

    def _order_branch_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return one branch in parent-before-child order.

        ``created_at`` has second-level precision in the current schema. A user
        message and its assistant reply can therefore share the same timestamp,
        while UUID ordering may place the reply first. UI and copy views must
        follow ``parent_message_id`` instead of relying on timestamp/UUID order.
        """
        if len(messages) <= 1:
            return messages

        by_id = {str(message["id"]): message for message in messages}
        children_by_parent: dict[str | None, list[dict[str, Any]]] = {}
        for message in messages:
            parent_id = message.get("parent_message_id")
            parent_key = str(parent_id) if parent_id is not None and str(parent_id) in by_id else None
            children_by_parent.setdefault(parent_key, []).append(message)

        for siblings in children_by_parent.values():
            siblings.sort(key=lambda item: (str(item.get("created_at") or ""), str(item.get("id") or "")))

        ordered: list[dict[str, Any]] = []
        seen: set[str] = set()

        def visit(message: dict[str, Any]) -> None:
            message_id = str(message["id"])
            if message_id in seen:
                return
            seen.add(message_id)
            ordered.append(message)
            for child in children_by_parent.get(message_id, []):
                visit(child)

        for root in children_by_parent.get(None, []):
            visit(root)
        for message in messages:
            visit(message)
        return ordered

    def _find_branch(self, branches: list[dict[str, Any]], branch_id: str) -> dict[str, Any] | None:
        return next((branch for branch in branches if str(branch.get("id")) == branch_id), None)

    def _build_branch_tree(self, branches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nodes = [{**branch, "children": []} for branch in branches]
        by_id = {str(node["id"]): node for node in nodes}
        roots: list[dict[str, Any]] = []
        for node in nodes:
            parent_id = node.get("parent_branch_id")
            if parent_id and str(parent_id) in by_id:
                by_id[str(parent_id)]["children"].append(node)
            else:
                roots.append(node)
        return roots

    def _versions_by_message(self, connection: sqlite3.Connection, message_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        versions: dict[str, list[dict[str, Any]]] = {message_id: [] for message_id in message_ids}
        if not message_ids or not self._table_exists(connection, "message_versions"):
            return versions
        placeholders = ",".join("?" for _ in message_ids)
        rows = connection.execute(
            f"SELECT * FROM message_versions WHERE message_id IN ({placeholders}) ORDER BY message_id, version_number, created_at, id",
            tuple(message_ids),
        ).fetchall()
        for row in rows:
            item = self._row_to_dict(row)
            versions.setdefault(str(item["message_id"]), []).append(item)
        return versions

    def _token_stats_by_message(self, connection: sqlite3.Connection, message_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not message_ids or not self._table_exists(connection, "message_token_stats"):
            return {}
        placeholders = ",".join("?" for _ in message_ids)
        rows = connection.execute(f"SELECT * FROM message_token_stats WHERE message_id IN ({placeholders})", tuple(message_ids)).fetchall()
        return {str(item["message_id"]): item for item in [self._row_to_dict(row) for row in rows]}

    def _latest_invocations_by_assistant(self, connection: sqlite3.Connection, message_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not message_ids or not self._table_exists(connection, "core_ai_invocation_records"):
            return {}
        placeholders = ",".join("?" for _ in message_ids)
        rows = connection.execute(
            f"""
            SELECT * FROM core_ai_invocation_records
            WHERE assistant_message_id IN ({placeholders})
            ORDER BY started_at DESC, id DESC
            """,
            tuple(message_ids),
        ).fetchall()
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = self._row_to_dict(row)
            assistant_message_id = str(item.get("assistant_message_id"))
            result.setdefault(assistant_message_id, item)
        return result

    def _context_summaries(self, connection: sqlite3.Connection, invocations: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        record_ids = sorted({str(item.get("context_record_id")) for item in invocations.values() if item.get("context_record_id")})
        if not record_ids or not self._table_exists(connection, "context_build_records"):
            return {}
        placeholders = ",".join("?" for _ in record_ids)
        rows = connection.execute(f"SELECT * FROM context_build_records WHERE id IN ({placeholders})", tuple(record_ids)).fetchall()
        summaries: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = self._row_to_dict(row)
            metadata = item.get("metadata") or {}
            summaries[str(item["id"])] = metadata.get("context_badge_summary") or {
                "messages": f"{item.get('actual_context_messages', 0)}/{item.get('max_context_messages', 0)}",
                "estimated_input_tokens": item.get("estimated_input_tokens", 0),
                "strategy": item.get("strategy"),
            }
        return summaries

    def _active_version(self, message: dict[str, Any], versions: list[dict[str, Any]]) -> dict[str, Any] | None:
        active_version_id = message.get("active_version_id") or message.get("current_version_id")
        if active_version_id:
            for version in versions:
                if str(version.get("id")) == str(active_version_id):
                    return version
        return versions[-1] if versions else None

    def _versions_summary(self, message: dict[str, Any], versions: list[dict[str, Any]]) -> dict[str, Any]:
        active_version = self._active_version(message, versions)
        return {
            "count": len(versions),
            "active_version_id": active_version.get("id") if active_version else None,
            "active_version_number": active_version.get("version_number") if active_version else None,
            "has_history": len(versions) > 1,
        }

    def _one(self, connection: sqlite3.Connection, table: str, item_id: str) -> dict[str, Any] | None:
        if not self._table_exists(connection, table):
            return None
        row = connection.execute(f"SELECT * FROM {table} WHERE id = ?", (item_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def _select_where(
        self,
        connection: sqlite3.Connection,
        table: str,
        where_sql: str,
        params: tuple[Any, ...],
        *,
        order_by: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self._table_exists(connection, table):
            return []
        query = f"SELECT * FROM {table} WHERE {where_sql}"
        if order_by:
            safe_order = self._safe_order_by(connection, table, order_by)
            if safe_order:
                query += f" ORDER BY {safe_order}"
        rows = connection.execute(query, params).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _table_exists(self, connection: sqlite3.Connection, table: str) -> bool:
        row = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
        return row is not None

    def _table_columns(self, connection: sqlite3.Connection, table: str) -> set[str]:
        return {str(row["name"]) for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}

    def _safe_order_by(self, connection: sqlite3.Connection, table: str, order_by: str) -> str:
        columns = self._table_columns(connection, table)
        parts = []
        for raw_part in order_by.split(","):
            part = raw_part.strip()
            column = part.split()[0]
            if column in columns:
                parts.append(part)
        return ", ".join(parts)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for key in list(item.keys()):
            if key.endswith("_json"):
                value = item.pop(key)
                item[key.removesuffix("_json")] = from_json_text(value or "{}")
            elif item[key] in (0, 1) and key.startswith(("is_", "has_", "can_")):
                item[key] = bool(item[key])
        return item
