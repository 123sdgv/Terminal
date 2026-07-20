"""Repositories for M23 provider settings and model role slots."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

GROUP_JSON_FIELDS = {"metadata_json"}
CONFIG_JSON_FIELDS = {"model_list_cache_json", "account_balance_json", "metadata_json"}
SLOT_JSON_FIELDS = {"allowed_identity_types_json", "allowed_runtime_roles_json", "metadata_json"}
ASSIGNMENT_JSON_FIELDS = {"metadata_json"}


class ProviderGroupRepository:
    """Persists provider grouping used by the settings page."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(self, *, name: str, sort_order: int = 100, is_default: bool = False, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        group_id = new_id()
        if is_default:
            self._connection.execute("UPDATE provider_groups SET is_default = 0, updated_at = ? WHERE is_default = 1", (now,))
        self._connection.execute(
            """
            INSERT INTO provider_groups(id, name, sort_order, is_default, created_at, updated_at, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (group_id, name.strip(), sort_order, int(is_default), now, now, to_json_text(metadata or {})),
        )
        return self.require(group_id)

    def get(self, group_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM provider_groups WHERE id = ?", (group_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, group_id: str) -> dict[str, Any]:
        row = self.get(group_id)
        if row is None:
            raise KeyError(group_id)
        return row

    def list(self) -> list[dict[str, Any]]:
        rows = self._connection.execute("SELECT * FROM provider_groups ORDER BY sort_order, name, created_at").fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_default(self, group_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute("UPDATE provider_groups SET is_default = 0, updated_at = ? WHERE is_default = 1", (now,))
        self._connection.execute("UPDATE provider_groups SET is_default = 1, updated_at = ? WHERE id = ?", (now, group_id))
        return self.require(group_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in GROUP_JSON_FIELDS:
            data[field.removesuffix("_json")] = from_json_text(str(data.pop(field)))
        data["is_default"] = bool(data["is_default"])
        return data


class ProviderConfigRepository:
    """Persists provider endpoint settings without storing secret material."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        provider_group_id: str,
        name: str,
        provider_name: str,
        api_base_url: str = "",
        api_path: str = "",
        api_mode: str = "chat_completions",
        network_proxy: str = "",
        enabled: bool = True,
        supports_multiple_keys: bool = False,
        model_list_cache: list[dict[str, Any]] | None = None,
        account_balance: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (model_list_cache or [], account_balance or {}, metadata or {}):
            ensure_json_serializable(value)
        now = utc_now()
        config_id = new_id()
        self._connection.execute(
            """
            INSERT INTO provider_configs(
                id, provider_group_id, name, provider_name, api_base_url, api_path, api_mode,
                network_proxy, enabled, supports_multiple_keys, model_list_cache_json,
                model_list_fetched_at, account_balance_json, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?)
            """,
            (
                config_id,
                provider_group_id,
                name.strip(),
                provider_name.strip(),
                api_base_url.strip(),
                api_path.strip(),
                api_mode,
                network_proxy.strip(),
                int(enabled),
                int(supports_multiple_keys),
                to_json_text(model_list_cache or []),
                to_json_text(account_balance or {}),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(config_id)

    def get(self, config_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM provider_configs WHERE id = ?", (config_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, config_id: str) -> dict[str, Any]:
        row = self.get(config_id)
        if row is None:
            raise KeyError(config_id)
        return row

    def list(
        self,
        *,
        include_disabled: bool = False,
        provider_group_id: str | None = None,
        provider_name: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_disabled:
            clauses.append("enabled = 1")
        if provider_group_id is not None:
            clauses.append("provider_group_id = ?")
            params.append(provider_group_id)
        if provider_name is not None:
            clauses.append("provider_name = ?")
            params.append(provider_name)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM provider_configs
            {where}
            ORDER BY provider_name, name, created_at
            """,
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_enabled(self, config_id: str, *, enabled: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE provider_configs SET enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), utc_now(), config_id),
        )
        return self.require(config_id)

    def cache_model_list(self, config_id: str, *, model_list_cache: list[dict[str, Any]], account_balance: dict[str, Any] | None = None) -> dict[str, Any]:
        ensure_json_serializable(model_list_cache)
        ensure_json_serializable(account_balance or {})
        self._connection.execute(
            """
            UPDATE provider_configs
            SET model_list_cache_json = ?, model_list_fetched_at = ?, account_balance_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (to_json_text(model_list_cache), utc_now(), to_json_text(account_balance or {}), utc_now(), config_id),
        )
        return self.require(config_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in CONFIG_JSON_FIELDS:
            data[field.removesuffix("_json")] = from_json_text(str(data.pop(field)))
        data["enabled"] = bool(data["enabled"])
        data["supports_multiple_keys"] = bool(data["supports_multiple_keys"])
        return data


class ModelRoleSlotRepository:
    """Read side for seeded model role slots."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def get(self, role_key: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM model_role_slots WHERE role_key = ?", (role_key,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, role_key: str) -> dict[str, Any]:
        row = self.get(role_key)
        if row is None:
            raise KeyError(role_key)
        return row

    def list(self, *, include_disabled: bool = False, role_category: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_disabled:
            clauses.append("enabled = 1")
        if role_category is not None:
            clauses.append("role_category = ?")
            params.append(role_category)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM model_role_slots
            {where}
            ORDER BY sort_order, role_key
            """,
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in SLOT_JSON_FIELDS:
            data[field.removesuffix("_json")] = from_json_text(str(data.pop(field)))
        data["is_required"] = bool(data["is_required"])
        data["enabled"] = bool(data["enabled"])
        return data


class ModelRoleAssignmentRepository:
    """Persists role-to-model selections without changing model identity."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def upsert(
        self,
        *,
        role_key: str,
        model_instance_id: str,
        scope_type: str = "global",
        scope_id: str | None = None,
        provider_config_id: str | None = None,
        enabled: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        existing = self.get_for_scope(role_key=role_key, scope_type=scope_type, scope_id=scope_id)
        now = utc_now()
        if existing is None:
            assignment_id = new_id()
            self._connection.execute(
                """
                INSERT INTO model_role_assignments(
                    id, role_key, scope_type, scope_id, model_instance_id, provider_config_id,
                    enabled, created_at, updated_at, metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assignment_id,
                    role_key,
                    scope_type,
                    scope_id,
                    model_instance_id,
                    provider_config_id,
                    int(enabled),
                    now,
                    now,
                    to_json_text(metadata or {}),
                ),
            )
        else:
            assignment_id = str(existing["id"])
            self._connection.execute(
                """
                UPDATE model_role_assignments
                SET model_instance_id = ?, provider_config_id = ?, enabled = ?, updated_at = ?, metadata_json = ?
                WHERE id = ?
                """,
                (model_instance_id, provider_config_id, int(enabled), now, to_json_text(metadata or {}), assignment_id),
            )
        return self.require(assignment_id)

    def get(self, assignment_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM model_role_assignments WHERE id = ?", (assignment_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, assignment_id: str) -> dict[str, Any]:
        row = self.get(assignment_id)
        if row is None:
            raise KeyError(assignment_id)
        return row

    def get_for_scope(self, *, role_key: str, scope_type: str, scope_id: str | None) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT * FROM model_role_assignments
            WHERE role_key = ? AND scope_type = ? AND COALESCE(scope_id, 'global') = COALESCE(?, 'global')
            """,
            (role_key, scope_type, scope_id),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list(
        self,
        *,
        include_disabled: bool = False,
        role_key: str | None = None,
        scope_type: str | None = None,
        scope_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_disabled:
            clauses.append("enabled = 1")
        if role_key is not None:
            clauses.append("role_key = ?")
            params.append(role_key)
        if scope_type is not None:
            clauses.append("scope_type = ?")
            params.append(scope_type)
        if scope_id is not None:
            clauses.append("scope_id = ?")
            params.append(scope_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM model_role_assignments
            {where}
            ORDER BY scope_type, COALESCE(scope_id, ''), role_key, created_at
            """,
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_enabled(self, assignment_id: str, *, enabled: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE model_role_assignments SET enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), utc_now(), assignment_id),
        )
        return self.require(assignment_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in ASSIGNMENT_JSON_FIELDS:
            data[field.removesuffix("_json")] = from_json_text(str(data.pop(field)))
        data["enabled"] = bool(data["enabled"])
        return data
