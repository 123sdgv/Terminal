"""M15 repositories for room-level external API configuration and output records."""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

CONFIG_JSON_FIELDS = {"allowed_memory_layers", "allowed_object_ids", "allowed_tools", "metadata_json"}
OUTPUT_JSON_FIELDS = {"raw_output_snapshot_json", "metadata_json"}


class ExternalApiConfigRepository:
    """Persists external API settings without storing raw API keys."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        space_id: str,
        model_instance_id: str | None,
        provider_name: str,
        api_base_url: str,
        api_key_ref: str,
        upstream_model_id: str,
        user_display_name: str,
        system_identity_type: str,
        runtime_role: str,
        enabled: bool,
        scope_type: str,
        scope_space_id: str,
        scope_object_id: str | None,
        max_context_messages: int,
        max_input_tokens: int | None,
        max_output_tokens: int | None,
        allowed_memory_layers: list[str] | None,
        allowed_object_ids: list[str] | None,
        allowed_tools: list[str] | None,
        created_via_pending_change_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (allowed_memory_layers or [], allowed_object_ids or [], allowed_tools or [], metadata or {}):
            ensure_json_serializable(value)
        now = utc_now()
        config_id = new_id()
        self._connection.execute(
            """
            INSERT INTO external_api_configs(
                id, space_id, model_instance_id, provider_name, api_base_url, api_key_ref,
                upstream_model_id, user_display_name, system_identity_type, core_ai_binding,
                runtime_role, enabled, scope_type, scope_space_id, scope_object_id,
                max_context_messages, max_input_tokens, max_output_tokens,
                allowed_memory_layers, allowed_object_ids, allowed_tools,
                created_via_pending_change_id, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                config_id,
                space_id,
                model_instance_id,
                provider_name,
                api_base_url,
                api_key_ref,
                upstream_model_id,
                user_display_name,
                system_identity_type,
                runtime_role,
                int(enabled),
                scope_type,
                scope_space_id,
                scope_object_id,
                max_context_messages,
                max_input_tokens,
                max_output_tokens,
                to_json_text(allowed_memory_layers or []),
                to_json_text(allowed_object_ids or []),
                to_json_text(allowed_tools or []),
                created_via_pending_change_id,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(config_id)

    def get(self, config_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM external_api_configs WHERE id = ?", (config_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, config_id: str) -> dict[str, Any]:
        row = self.get(config_id)
        if row is None:
            raise KeyError(config_id)
        return row

    def get_by_model_instance_id(self, model_instance_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM external_api_configs WHERE model_instance_id = ?",
            (model_instance_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list(
        self,
        *,
        space_id: str | None = None,
        include_disabled: bool = False,
        system_identity_type: str | None = None,
        scope_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if space_id is not None:
            clauses.append("space_id = ?")
            params.append(space_id)
        if not include_disabled:
            clauses.append("enabled = 1")
        if system_identity_type is not None:
            clauses.append("system_identity_type = ?")
            params.append(system_identity_type)
        if scope_type is not None:
            clauses.append("scope_type = ?")
            params.append(scope_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM external_api_configs
            {where}
            ORDER BY space_id, user_display_name, created_at
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def update(
        self,
        config_id: str,
        *,
        api_base_url: str | None = None,
        api_key_ref: str | None = None,
        user_display_name: str | None = None,
        enabled: bool | None = None,
        max_context_messages: int | None = None,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        allowed_memory_layers: list[str] | None = None,
        allowed_object_ids: list[str] | None = None,
        allowed_tools: list[str] | None = None,
        test_status: str | None = None,
        last_tested_at: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        assignments: list[str] = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        for column, value in {
            "api_base_url": api_base_url,
            "api_key_ref": api_key_ref,
            "user_display_name": user_display_name,
            "enabled": None if enabled is None else int(enabled),
            "max_context_messages": max_context_messages,
            "max_input_tokens": max_input_tokens,
            "max_output_tokens": max_output_tokens,
            "test_status": test_status,
            "last_tested_at": last_tested_at,
        }.items():
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        for column, value in {
            "allowed_memory_layers": allowed_memory_layers,
            "allowed_object_ids": allowed_object_ids,
            "allowed_tools": allowed_tools,
            "metadata_json": metadata,
        }.items():
            if value is not None:
                ensure_json_serializable(value)
                assignments.append(f"{column} = ?")
                params.append(to_json_text(value))
        if enabled is not None:
            assignments.append("disabled_at = CASE WHEN ? = 0 THEN ? ELSE NULL END")
            params.extend([int(enabled), utc_now()])
        params.append(config_id)
        self._connection.execute(f"UPDATE external_api_configs SET {', '.join(assignments)} WHERE id = ?", params)
        return self.require(config_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in CONFIG_JSON_FIELDS:
            data[field] = from_json_text(data[field])
        data["enabled"] = bool(data["enabled"])
        return data


class ExternalModelOutputRepository:
    """Records raw external outputs as non-exportable audit artifacts."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        model_instance_id: str,
        external_api_config_id: str | None = None,
        provider_invocation_record_id: str | None = None,
        conversation_id: str | None = None,
        branch_id: str | None = None,
        message_id: str | None = None,
        output_kind: str = "assistant_raw",
        raw_output_snapshot: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raw_output_snapshot = raw_output_snapshot or {}
        metadata = metadata or {}
        ensure_json_serializable(raw_output_snapshot)
        ensure_json_serializable(metadata)
        output_id = new_id()
        raw_text = to_json_text(raw_output_snapshot)
        raw_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        self._connection.execute(
            """
            INSERT INTO external_model_outputs(
                id, model_instance_id, external_api_config_id, provider_invocation_record_id,
                conversation_id, branch_id, message_id, output_kind, raw_output_snapshot_json,
                raw_output_hash, must_not_export_raw, export_status, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'none', ?, ?)
            """,
            (
                output_id,
                model_instance_id,
                external_api_config_id,
                provider_invocation_record_id,
                conversation_id,
                branch_id,
                message_id,
                output_kind,
                raw_text,
                raw_hash,
                utc_now(),
                to_json_text(metadata),
            ),
        )
        return self.require(output_id)

    def get(self, output_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM external_model_outputs WHERE id = ?", (output_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, output_id: str) -> dict[str, Any]:
        row = self.get(output_id)
        if row is None:
            raise KeyError(output_id)
        return row

    def mark_suggested(self, output_id: str, third_person_summary_slot_id: str) -> dict[str, Any]:
        self._connection.execute(
            """
            UPDATE external_model_outputs
            SET export_status = 'suggested', third_person_summary_slot_id = ?
            WHERE id = ?
            """,
            (third_person_summary_slot_id, output_id),
        )
        return self.require(output_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in OUTPUT_JSON_FIELDS:
            data[field] = from_json_text(data[field])
        data["must_not_export_raw"] = bool(data["must_not_export_raw"])
        return data
