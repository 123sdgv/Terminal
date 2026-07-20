"""Repositories for immutable M09 context builder records."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class ContextBuildRepository:
    """Persists context records, items, and source statuses as immutable snapshots."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_record(
        self,
        *,
        request_id: str,
        conversation_id: str,
        branch_id: str,
        trigger_message_id: str | None,
        model_instance_id: str,
        upstream_model_id: str,
        user_display_name: str,
        system_identity_type: str,
        core_ai_binding: str | None,
        runtime_role: str,
        space_id: str | None,
        object_id: str | None,
        strategy: str,
        max_context_messages: int,
        actual_context_messages: int,
        input_token_budget: int | None,
        estimated_input_tokens: int,
        truncation_strategy: str,
        snapshot: dict[str, Any],
        snapshot_hash: str,
        plan: dict[str, Any],
        plan_hash: str,
        resolved_context: dict[str, Any],
        resolved_context_hash: str,
        status: str,
        error_code: str | None = None,
        error_message: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (snapshot, plan, resolved_context, metadata or {}):
            ensure_json_serializable(value)
        record_id = new_id()
        self._connection.execute(
            """
            INSERT INTO context_build_records(
                id, request_id, conversation_id, branch_id, trigger_message_id, model_instance_id,
                upstream_model_id, user_display_name, system_identity_type, core_ai_binding,
                runtime_role, space_id, object_id, strategy, max_context_messages,
                actual_context_messages, input_token_budget, estimated_input_tokens,
                truncation_strategy, snapshot_json, snapshot_hash, plan_json, plan_hash,
                resolved_context_json, resolved_context_hash, status, error_code, error_message,
                created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                request_id,
                conversation_id,
                branch_id,
                trigger_message_id,
                model_instance_id,
                upstream_model_id,
                user_display_name,
                system_identity_type,
                core_ai_binding,
                runtime_role,
                space_id,
                object_id,
                strategy,
                max_context_messages,
                actual_context_messages,
                input_token_budget,
                estimated_input_tokens,
                truncation_strategy,
                to_json_text(snapshot),
                snapshot_hash,
                to_json_text(plan),
                plan_hash,
                to_json_text(resolved_context),
                resolved_context_hash,
                status,
                error_code,
                error_message,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require_record(record_id)

    def create_item(
        self,
        *,
        context_build_record_id: str,
        item_type: str,
        source_type: str,
        content_hash: str,
        source_id: str | None = None,
        source_version_id: str | None = None,
        role: str | None = None,
        author_type: str | None = None,
        author_model_instance_id: str | None = None,
        content_snapshot: str = "",
        token_estimate: int = 0,
        priority: int = 100,
        included: bool = False,
        excluded_reason: str = "",
        sort_order: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        item_id = new_id()
        self._connection.execute(
            """
            INSERT INTO context_build_record_items(
                id, context_build_record_id, item_type, source_type, source_id, source_version_id,
                role, author_type, author_model_instance_id, content_snapshot, content_hash,
                token_estimate, priority, included, excluded_reason, sort_order, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                context_build_record_id,
                item_type,
                source_type,
                source_id,
                source_version_id,
                role,
                author_type,
                author_model_instance_id,
                content_snapshot,
                content_hash,
                token_estimate,
                priority,
                int(included),
                excluded_reason,
                sort_order,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self._row_item(
            self._connection.execute("SELECT * FROM context_build_record_items WHERE id = ?", (item_id,)).fetchone()
        )

    def create_source_status(
        self,
        *,
        context_build_record_id: str,
        source_type: str,
        provider_name: str,
        requested: bool,
        available: bool,
        implemented: bool,
        allowed: bool,
        status: str,
        reason: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        status_id = new_id()
        self._connection.execute(
            """
            INSERT INTO context_source_status_records(
                id, context_build_record_id, source_type, provider_name, requested, available,
                implemented, allowed, status, reason, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                status_id,
                context_build_record_id,
                source_type,
                provider_name,
                int(requested),
                int(available),
                int(implemented),
                int(allowed),
                status,
                reason,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self._row_source_status(
            self._connection.execute("SELECT * FROM context_source_status_records WHERE id = ?", (status_id,)).fetchone()
        )

    def get_record(self, record_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM context_build_records WHERE id = ?", (record_id,)).fetchone()
        return self._row_record(row) if row else None

    def require_record(self, record_id: str) -> dict[str, Any]:
        row = self.get_record(record_id)
        if row is None:
            raise KeyError(record_id)
        return row

    def list_items(self, record_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM context_build_record_items
            WHERE context_build_record_id = ?
            ORDER BY sort_order, id
            """,
            (record_id,),
        ).fetchall()
        return [self._row_item(row) for row in rows]

    def list_source_statuses(self, record_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM context_source_status_records
            WHERE context_build_record_id = ?
            ORDER BY source_type, id
            """,
            (record_id,),
        ).fetchall()
        return [self._row_source_status(row) for row in rows]

    def _row_record(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["snapshot"] = from_json_text(item.pop("snapshot_json"))
        item["plan"] = from_json_text(item.pop("plan_json"))
        item["resolved_context"] = from_json_text(item.pop("resolved_context_json"))
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _row_item(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["included"] = bool(item["included"])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item

    def _row_source_status(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for key in ("requested", "available", "implemented", "allowed"):
            item[key] = bool(item[key])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item
