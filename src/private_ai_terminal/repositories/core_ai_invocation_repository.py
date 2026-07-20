"""Repositories for M08 Core AI invocation and summary-slot records."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class CoreAIInvocationRepository:
    """Persists business-level Core AI invocation lifecycle records."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        request_id: str,
        conversation_id: str,
        branch_id: str,
        core_ai_type: str,
        model_instance_id: str,
        upstream_model_id: str,
        user_display_name: str,
        system_identity_type: str,
        core_ai_binding: str,
        runtime_role: str,
        user_message_id: str | None = None,
        context_record_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        invocation_id = new_id()
        started_at = utc_now()
        self._connection.execute(
            """
            INSERT INTO core_ai_invocation_records(
                id, request_id, conversation_id, branch_id, user_message_id, context_record_id,
                core_ai_type, model_instance_id, upstream_model_id, user_display_name,
                system_identity_type, core_ai_binding, runtime_role, status, started_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'created', ?, ?)
            """,
            (
                invocation_id,
                request_id,
                conversation_id,
                branch_id,
                user_message_id,
                context_record_id,
                core_ai_type,
                model_instance_id,
                upstream_model_id,
                user_display_name,
                system_identity_type,
                core_ai_binding,
                runtime_role,
                started_at,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(invocation_id)

    def update_status(
        self,
        invocation_id: str,
        *,
        status: str,
        assistant_message_id: str | None = None,
        context_record_id: str | None = None,
        provider_invocation_record_id: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        input_token_count: int | None = None,
        output_token_count: int | None = None,
        total_token_count: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        finished_at = utc_now() if status in {"completed", "failed", "cancelled"} else None
        cancelled_at = finished_at if status == "cancelled" else None
        self._connection.execute(
            """
            UPDATE core_ai_invocation_records
            SET status = ?,
                assistant_message_id = COALESCE(?, assistant_message_id),
                context_record_id = COALESCE(?, context_record_id),
                provider_invocation_record_id = COALESCE(?, provider_invocation_record_id),
                error_code = ?,
                error_message = ?,
                input_token_count = COALESCE(?, input_token_count),
                output_token_count = COALESCE(?, output_token_count),
                total_token_count = COALESCE(?, total_token_count),
                finished_at = COALESCE(?, finished_at),
                cancelled_at = COALESCE(?, cancelled_at),
                metadata_json = CASE WHEN ? = '{}' THEN metadata_json ELSE ? END
            WHERE id = ?
            """,
            (
                status,
                assistant_message_id,
                context_record_id,
                provider_invocation_record_id,
                error_code,
                error_message,
                input_token_count,
                output_token_count,
                total_token_count,
                finished_at,
                cancelled_at,
                to_json_text(metadata or {}),
                to_json_text(metadata or {}),
                invocation_id,
            ),
        )
        return self.require(invocation_id)

    def get(self, invocation_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM core_ai_invocation_records WHERE id = ?",
            (invocation_id,),
        ).fetchone()
        return self._row(row) if row else None

    def require(self, invocation_id: str) -> dict[str, Any]:
        row = self.get(invocation_id)
        if row is None:
            raise KeyError(invocation_id)
        return row

    def list_for_request(self, request_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM core_ai_invocation_records
            WHERE request_id = ?
            ORDER BY started_at, id
            """,
            (request_id,),
        ).fetchall()
        return [self._row(row) for row in rows]

    def _row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item


class ThirdPersonSummarySlotRepository:
    """Stores confirmed or candidate third-person summary bridge slots."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        source_core_ai_type: str | None,
        target_core_ai_type: str | None,
        source_conversation_id: str | None,
        source_message_range: dict[str, Any] | None = None,
        summary_text: str = "",
        status: str = "candidate",
        confirmed_by_user: bool = False,
        confirmed_at: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(source_message_range or {})
        ensure_json_serializable(metadata or {})
        slot_id = new_id()
        self._connection.execute(
            """
            INSERT INTO third_person_summary_slots(
                id, source_core_ai_type, target_core_ai_type, source_conversation_id,
                source_message_range_json, summary_text, status, confirmed_by_user,
                confirmed_at, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slot_id,
                source_core_ai_type,
                target_core_ai_type,
                source_conversation_id,
                to_json_text(source_message_range or {}),
                summary_text,
                status,
                int(confirmed_by_user),
                confirmed_at,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        row = self._connection.execute("SELECT * FROM third_person_summary_slots WHERE id = ?", (slot_id,)).fetchone()
        return self._row(row)

    def list_confirmed_for_target(self, target_core_ai_type: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM third_person_summary_slots
            WHERE target_core_ai_type = ? AND status = 'confirmed' AND confirmed_by_user = 1
            ORDER BY created_at, id
            """,
            (target_core_ai_type,),
        ).fetchall()
        return [self._row(row) for row in rows]


    def get(self, slot_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM third_person_summary_slots WHERE id = ?", (slot_id,)).fetchone()
        return self._row(row) if row else None

    def update_summary_text(self, slot_id: str, *, summary_text: str, metadata_patch: dict[str, Any] | None = None) -> dict[str, Any]:
        current = self.get(slot_id)
        if current is None:
            raise KeyError(slot_id)
        metadata = dict(current.get("metadata") or {})
        metadata.update(metadata_patch or {})
        self._connection.execute(
            """
            UPDATE third_person_summary_slots
            SET summary_text = ?, metadata_json = ?
            WHERE id = ?
            """,
            (summary_text, to_json_text(metadata), slot_id),
        )
        return self.get(slot_id)  # type: ignore[return-value]

    def update_status(
        self,
        slot_id: str,
        *,
        status: str,
        confirmed_by_user: bool,
        confirmed_at: str | None,
        metadata_patch: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = self.get(slot_id)
        if current is None:
            raise KeyError(slot_id)
        metadata = dict(current.get("metadata") or {})
        metadata.update(metadata_patch or {})
        self._connection.execute(
            """
            UPDATE third_person_summary_slots
            SET status = ?, confirmed_by_user = ?, confirmed_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (status, int(confirmed_by_user), confirmed_at, to_json_text(metadata), slot_id),
        )
        return self.get(slot_id)  # type: ignore[return-value]

    def list_model_switch_slots(
        self,
        *,
        conversation_id: str | None = None,
        target_core_ai_type: str | None = None,
        status: str | None = None,
        include_expired: bool = False,
    ) -> list[dict[str, Any]]:
        clauses = ["json_extract(metadata_json, '$.m24_model_switch_summary') = 1"]
        params: list[Any] = []
        if conversation_id is not None:
            clauses.append("source_conversation_id = ?")
            params.append(conversation_id)
        if target_core_ai_type is not None:
            clauses.append("target_core_ai_type = ?")
            params.append(target_core_ai_type)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        elif not include_expired:
            clauses.append("status != 'expired'")
        rows = self._connection.execute(
            f"""
            SELECT * FROM third_person_summary_slots
            WHERE {' AND '.join(clauses)}
            ORDER BY created_at DESC, id DESC
            """,
            params,
        ).fetchall()
        return [self._row(row) for row in rows]

    def latest_confirmed_model_switch(
        self,
        *,
        conversation_id: str,
        source_core_ai_type: str,
        target_core_ai_type: str,
    ) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM third_person_summary_slots
            WHERE source_conversation_id = ?
              AND source_core_ai_type = ?
              AND target_core_ai_type = ?
              AND status = 'confirmed'
              AND confirmed_by_user = 1
              AND json_extract(metadata_json, '$.m24_model_switch_summary') = 1
            ORDER BY confirmed_at DESC, created_at DESC, id DESC
            LIMIT 1
            """,
            (conversation_id, source_core_ai_type, target_core_ai_type),
        ).fetchone()
        return self._row(row) if row else None

    def list_confirmed_model_switch_for_target(
        self,
        *,
        conversation_id: str,
        target_core_ai_type: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM third_person_summary_slots
            WHERE source_conversation_id = ?
              AND target_core_ai_type = ?
              AND status = 'confirmed'
              AND confirmed_by_user = 1
              AND json_extract(metadata_json, '$.m24_model_switch_summary') = 1
            ORDER BY confirmed_at DESC, created_at DESC, id DESC
            LIMIT ?
            """,
            (conversation_id, target_core_ai_type, limit),
        ).fetchall()
        return [self._row(row) for row in rows]

    def _row(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["source_message_range"] = from_json_text(item.pop("source_message_range_json"))
        item["confirmed_by_user"] = bool(item["confirmed_by_user"])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item
