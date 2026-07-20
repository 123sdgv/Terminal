"""Repository for M04 model instances and explicit Core AI identity slots."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


JSON_FIELDS = {
    "allowed_memory_layers",
    "allowed_object_ids",
    "allowed_tools",
    "capability_policy_json",
    "cost_profile_json",
    "metadata_json",
}


class ModelInstanceRepository:
    """Persists callable model records without performing provider calls."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        provider_name: str,
        api_base_url: str = "",
        api_key_ref: str = "",
        upstream_model_id: str,
        user_display_name: str,
        system_identity_type: str,
        core_ai_binding: str | None,
        runtime_role: str,
        owner_scope_type: str,
        owner_space_id: str | None = None,
        owner_object_id: str | None = None,
        enabled: bool = True,
        is_default_for_binding: bool = False,
        max_context_messages: int = 40,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        allowed_memory_layers: list[str] | None = None,
        allowed_object_ids: list[str] | None = None,
        allowed_tools: list[str] | None = None,
        capability_policy: dict[str, Any] | None = None,
        cost_profile: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        for value in (
            allowed_memory_layers or [],
            allowed_object_ids or [],
            allowed_tools or [],
            capability_policy or {},
            cost_profile or {},
            metadata or {},
        ):
            ensure_json_serializable(value)
        now = utc_now()
        model_instance_id = new_id()
        self._connection.execute(
            """
            INSERT INTO model_instances(
                id, provider_name, api_base_url, api_key_ref, upstream_model_id, user_display_name,
                system_identity_type, core_ai_binding, runtime_role, owner_scope_type, owner_space_id,
                owner_object_id, enabled, is_default_for_binding, max_context_messages, max_input_tokens,
                max_output_tokens, allowed_memory_layers, allowed_object_ids, allowed_tools, capability_policy_json,
                cost_profile_json, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                model_instance_id,
                provider_name,
                api_base_url,
                api_key_ref,
                upstream_model_id,
                user_display_name,
                system_identity_type,
                core_ai_binding,
                runtime_role,
                owner_scope_type,
                owner_space_id,
                owner_object_id,
                int(enabled),
                int(is_default_for_binding),
                max_context_messages,
                max_input_tokens,
                max_output_tokens,
                to_json_text(allowed_memory_layers or []),
                to_json_text(allowed_object_ids or []),
                to_json_text(allowed_tools or []),
                to_json_text(capability_policy or {}),
                to_json_text(cost_profile or {}),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return model_instance_id

    def get(self, model_instance_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM model_instances WHERE id = ?",
            (model_instance_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list_active(
        self,
        *,
        include_disabled: bool = False,
        system_identity_type: str | None = None,
        core_ai_binding: str | None = None,
        owner_scope_type: str | None = None,
        owner_space_id: str | None = None,
        owner_object_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_disabled:
            clauses.append("enabled = 1")
        if system_identity_type is not None:
            clauses.append("system_identity_type = ?")
            params.append(system_identity_type)
        if core_ai_binding is not None:
            clauses.append("core_ai_binding = ?")
            params.append(core_ai_binding)
        if owner_scope_type is not None:
            clauses.append("owner_scope_type = ?")
            params.append(owner_scope_type)
        if owner_space_id is not None:
            clauses.append("owner_space_id = ?")
            params.append(owner_space_id)
        if owner_object_id is not None:
            clauses.append("owner_object_id = ?")
            params.append(owner_object_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM model_instances
            {where}
            ORDER BY system_identity_type, COALESCE(core_ai_binding, ''), user_display_name, created_at
            """,
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_enabled(self, model_instance_id: str, *, enabled: bool) -> None:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE model_instances
            SET enabled = ?,
                is_default_for_binding = CASE WHEN ? = 0 THEN 0 ELSE is_default_for_binding END,
                disabled_at = CASE WHEN ? = 0 THEN ? ELSE NULL END,
                updated_at = ?
            WHERE id = ?
            """,
            (int(enabled), int(enabled), int(enabled), now, now, model_instance_id),
        )

    def clear_default_for_binding(self, core_ai_binding: str) -> None:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE model_instances
            SET is_default_for_binding = 0, updated_at = ?
            WHERE system_identity_type = 'core_ai' AND core_ai_binding = ? AND is_default_for_binding = 1
            """,
            (now, core_ai_binding),
        )

    def mark_default(self, model_instance_id: str) -> None:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE model_instances
            SET enabled = 1, is_default_for_binding = 1, disabled_at = NULL, updated_at = ?
            WHERE id = ?
            """,
            (now, model_instance_id),
        )
    def update_external_scope_fields(
        self,
        model_instance_id: str,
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
        metadata: dict[str, Any] | None = None,
    ) -> None:
        assignments: list[str] = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        mapping = {
            "api_base_url": api_base_url,
            "api_key_ref": api_key_ref,
            "user_display_name": user_display_name,
            "enabled": None if enabled is None else int(enabled),
            "max_context_messages": max_context_messages,
            "max_input_tokens": max_input_tokens,
            "max_output_tokens": max_output_tokens,
        }
        for column, value in mapping.items():
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        json_mapping = {
            "allowed_memory_layers": allowed_memory_layers,
            "allowed_object_ids": allowed_object_ids,
            "allowed_tools": allowed_tools,
            "metadata_json": metadata,
        }
        for column, value in json_mapping.items():
            if value is not None:
                ensure_json_serializable(value)
                assignments.append(f"{column} = ?")
                params.append(to_json_text(value))
        if enabled is not None:
            assignments.append("disabled_at = CASE WHEN ? = 0 THEN ? ELSE NULL END")
            params.extend([int(enabled), utc_now()])
        params.append(model_instance_id)
        self._connection.execute(
            f"UPDATE model_instances SET {', '.join(assignments)} WHERE id = ?",
            params,
        )


    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in JSON_FIELDS:
            data[field] = from_json_text(str(data[field]))
        data["enabled"] = bool(data["enabled"])
        data["is_default_for_binding"] = bool(data["is_default_for_binding"])
        return data


class CoreAIIdentityRepository:
    """Persists four explicit core identity slots independent of upstream model names."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def list_all(self) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM core_ai_identities ORDER BY core_ai_type"
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def get_by_type(self, core_ai_type: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM core_ai_identities WHERE core_ai_type = ?",
            (core_ai_type,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def set_current_model_instance(self, core_ai_type: str, model_instance_id: str | None) -> None:
        self._connection.execute(
            """
            UPDATE core_ai_identities
            SET current_model_instance_id = ?, updated_at = ?
            WHERE core_ai_type = ?
            """,
            (model_instance_id, utc_now(), core_ai_type),
        )

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["is_active"] = bool(data["is_active"])
        data["metadata_json"] = from_json_text(str(data["metadata_json"]))
        return data
