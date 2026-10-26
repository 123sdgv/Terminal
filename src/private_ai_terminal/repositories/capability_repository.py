"""Persistence adapters for the V42 CAP-01 capability kernel."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class CapabilityRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        capability_key: str,
        display_name: str,
        capability_kind: str,
        lifecycle_state: str = "configured",
        enabled: bool = True,
        risk_level: str = "green",
        requires_network: bool = False,
        requires_confirmation: bool = False,
        implementation_ref: str = "",
        description: str = "",
        version: str = "v1",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        capability_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO capability_registry(
                id, capability_key, display_name, capability_kind, lifecycle_state, enabled,
                risk_level, requires_network, requires_confirmation, implementation_ref,
                description, version, created_at, updated_at, disabled_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                capability_id,
                capability_key.strip(),
                display_name.strip(),
                capability_kind,
                lifecycle_state,
                int(enabled),
                risk_level,
                int(requires_network),
                int(requires_confirmation),
                implementation_ref.strip(),
                description,
                version.strip() or "v1",
                now,
                now,
                None if enabled else now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(capability_id)

    def get(self, capability_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM capability_registry WHERE id = ?", (capability_id,)
        ).fetchone()
        return self._row(row) if row is not None else None

    def get_by_key(self, capability_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM capability_registry WHERE capability_key = ?", (capability_key,)
        ).fetchone()
        return self._row(row) if row is not None else None

    def require(self, capability_id: str) -> dict[str, Any]:
        value = self.get(capability_id)
        if value is None:
            raise KeyError(capability_id)
        return value

    def require_by_key(self, capability_key: str) -> dict[str, Any]:
        value = self.get_by_key(capability_key)
        if value is None:
            raise KeyError(capability_key)
        return value

    def list(
        self,
        *,
        enabled: bool | None = None,
        capability_kind: str | None = None,
        lifecycle_state: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if enabled is not None:
            clauses.append("enabled = ?")
            params.append(int(enabled))
        if capability_kind is not None:
            clauses.append("capability_kind = ?")
            params.append(capability_kind)
        if lifecycle_state is not None:
            clauses.append("lifecycle_state = ?")
            params.append(lifecycle_state)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM capability_registry
            {where}
            ORDER BY capability_kind, capability_key
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 1000)), max(0, offset)],
        ).fetchall()
        return [self._row(row) for row in rows]

    def update(self, capability_id: str, **fields: Any) -> dict[str, Any]:
        allowed = {
            "display_name",
            "capability_kind",
            "lifecycle_state",
            "enabled",
            "risk_level",
            "requires_network",
            "requires_confirmation",
            "implementation_ref",
            "description",
            "version",
            "metadata",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Unsupported capability fields: {sorted(unknown)}")
        current = self.require(capability_id)
        merged = {**current, **{key: value for key, value in fields.items() if value is not None}}
        metadata = dict(merged.get("metadata") or {})
        ensure_json_serializable(metadata)
        enabled = bool(merged["enabled"])
        now = utc_now()
        self._connection.execute(
            """
            UPDATE capability_registry
            SET display_name = ?, capability_kind = ?, lifecycle_state = ?, enabled = ?,
                risk_level = ?, requires_network = ?, requires_confirmation = ?,
                implementation_ref = ?, description = ?, version = ?, updated_at = ?,
                disabled_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (
                str(merged["display_name"]).strip(),
                str(merged["capability_kind"]),
                str(merged["lifecycle_state"]),
                int(enabled),
                str(merged["risk_level"]),
                int(bool(merged["requires_network"])),
                int(bool(merged["requires_confirmation"])),
                str(merged.get("implementation_ref") or "").strip(),
                str(merged.get("description") or ""),
                str(merged.get("version") or "v1"),
                now,
                None if enabled else (current.get("disabled_at") or now),
                to_json_text(metadata),
                capability_id,
            ),
        )
        return self.require(capability_id)

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key in ("enabled", "requires_network", "requires_confirmation"):
            data[key] = bool(data[key])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class SpaceCapabilityBindingRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def upsert(
        self,
        *,
        space_id: str,
        capability_id: str,
        enabled: bool = True,
        binding_policy: dict[str, Any] | None = None,
        mounted_by_pending_change_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(binding_policy or {})
        ensure_json_serializable(metadata or {})
        existing = self.get_for_space_capability(space_id, capability_id)
        now = utc_now()
        if existing is None:
            binding_id = new_id()
            self._connection.execute(
                """
                INSERT INTO space_capability_bindings(
                    id, space_id, capability_id, enabled, binding_policy_json,
                    mounted_by_pending_change_id, created_at, updated_at, disabled_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    binding_id,
                    space_id,
                    capability_id,
                    int(enabled),
                    to_json_text(binding_policy or {}),
                    mounted_by_pending_change_id,
                    now,
                    now,
                    None if enabled else now,
                    to_json_text(metadata or {}),
                ),
            )
            return self.require(binding_id)
        self._connection.execute(
            """
            UPDATE space_capability_bindings
            SET enabled = ?, binding_policy_json = ?, mounted_by_pending_change_id = ?,
                updated_at = ?, disabled_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (
                int(enabled),
                to_json_text(binding_policy or {}),
                mounted_by_pending_change_id,
                now,
                None if enabled else now,
                to_json_text(metadata or {}),
                existing["id"],
            ),
        )
        return self.require(str(existing["id"]))

    def get(self, binding_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT b.*, c.capability_key, c.display_name, c.capability_kind,
                   c.lifecycle_state, c.enabled AS capability_enabled,
                   c.risk_level, c.requires_network, c.requires_confirmation
            FROM space_capability_bindings b
            JOIN capability_registry c ON c.id = b.capability_id
            WHERE b.id = ?
            """,
            (binding_id,),
        ).fetchone()
        return self._row(row) if row is not None else None

    def require(self, binding_id: str) -> dict[str, Any]:
        value = self.get(binding_id)
        if value is None:
            raise KeyError(binding_id)
        return value

    def get_for_space_capability(self, space_id: str, capability_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT b.*, c.capability_key, c.display_name, c.capability_kind,
                   c.lifecycle_state, c.enabled AS capability_enabled,
                   c.risk_level, c.requires_network, c.requires_confirmation
            FROM space_capability_bindings b
            JOIN capability_registry c ON c.id = b.capability_id
            WHERE b.space_id = ? AND b.capability_id = ?
            """,
            (space_id, capability_id),
        ).fetchone()
        return self._row(row) if row is not None else None

    def list_for_space(self, space_id: str, *, enabled: bool | None = None) -> list[dict[str, Any]]:
        clause = "" if enabled is None else "AND b.enabled = ?"
        params: list[Any] = [space_id]
        if enabled is not None:
            params.append(int(enabled))
        rows = self._connection.execute(
            f"""
            SELECT b.*, c.capability_key, c.display_name, c.capability_kind,
                   c.lifecycle_state, c.enabled AS capability_enabled,
                   c.risk_level, c.requires_network, c.requires_confirmation
            FROM space_capability_bindings b
            JOIN capability_registry c ON c.id = b.capability_id
            WHERE b.space_id = ? {clause}
            ORDER BY c.capability_kind, c.capability_key
            """,
            params,
        ).fetchall()
        return [self._row(row) for row in rows]

    def set_enabled(self, binding_id: str, *, enabled: bool) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE space_capability_bindings
            SET enabled = ?, updated_at = ?, disabled_at = ?
            WHERE id = ?
            """,
            (int(enabled), now, None if enabled else now, binding_id),
        )
        return self.require(binding_id)

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key in ("enabled", "capability_enabled", "requires_network", "requires_confirmation"):
            data[key] = bool(data[key])
        data["binding_policy"] = from_json_text(data.pop("binding_policy_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class TurnCapabilitySelectionRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def replace(
        self,
        *,
        turn_id: str,
        space_id: str,
        capability_ids: list[str],
        actor_type: str,
        actor_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        self._connection.execute(
            "DELETE FROM turn_capability_selections WHERE turn_id = ? AND space_id = ?",
            (turn_id, space_id),
        )
        for capability_id in capability_ids:
            self._connection.execute(
                """
                INSERT INTO turn_capability_selections(
                    id, turn_id, space_id, capability_id, enabled,
                    selected_by_actor_type, selected_by_actor_id,
                    created_at, updated_at, metadata_json
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    new_id(),
                    turn_id,
                    space_id,
                    capability_id,
                    actor_type,
                    actor_id,
                    now,
                    now,
                    to_json_text(metadata or {}),
                ),
            )
        return self.list(turn_id=turn_id, space_id=space_id)

    def list(self, *, turn_id: str, space_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT s.*, c.capability_key, c.display_name, c.capability_kind, c.lifecycle_state,
                   c.enabled AS capability_enabled
            FROM turn_capability_selections s
            JOIN capability_registry c ON c.id = s.capability_id
            WHERE s.turn_id = ? AND s.space_id = ?
            ORDER BY c.capability_kind, c.capability_key
            """,
            (turn_id, space_id),
        ).fetchall()
        return [self._row(row) for row in rows]

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["enabled"] = bool(data["enabled"])
        data["capability_enabled"] = bool(data["capability_enabled"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class CapabilityInvocationRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        capability_id: str,
        binding_id: str | None,
        space_id: str,
        turn_id: str,
        model_instance_id: str | None,
        actor_type: str,
        actor_id: str | None,
        input_summary: dict[str, Any],
        input_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(input_summary)
        ensure_json_serializable(metadata or {})
        invocation_id = new_id()
        self._connection.execute(
            """
            INSERT INTO capability_invocations(
                id, capability_id, binding_id, space_id, turn_id, model_instance_id,
                status, requested_by_actor_type, requested_by_actor_id,
                input_summary_json, input_hash, output_summary_json, output_hash,
                error_code, error_message, started_at, finished_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, '{}', NULL, NULL, NULL, ?, NULL, ?)
            """,
            (
                invocation_id,
                capability_id,
                binding_id,
                space_id,
                turn_id,
                model_instance_id,
                actor_type,
                actor_id,
                to_json_text(input_summary),
                input_hash,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require(invocation_id)

    def finish(
        self,
        invocation_id: str,
        *,
        status: str,
        output_summary: dict[str, Any] | None = None,
        output_hash: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(output_summary or {})
        self._connection.execute(
            """
            UPDATE capability_invocations
            SET status = ?, output_summary_json = ?, output_hash = ?, error_code = ?,
                error_message = ?, finished_at = ?
            WHERE id = ?
            """,
            (
                status,
                to_json_text(output_summary or {}),
                output_hash,
                error_code,
                error_message,
                utc_now(),
                invocation_id,
            ),
        )
        return self.require(invocation_id)

    def get(self, invocation_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT i.*, c.capability_key, c.display_name, c.capability_kind
            FROM capability_invocations i
            JOIN capability_registry c ON c.id = i.capability_id
            WHERE i.id = ?
            """,
            (invocation_id,),
        ).fetchone()
        return self._row(row) if row is not None else None

    def require(self, invocation_id: str) -> dict[str, Any]:
        value = self.get(invocation_id)
        if value is None:
            raise KeyError(invocation_id)
        return value

    def list(
        self,
        *,
        space_id: str,
        turn_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clause = "" if turn_id is None else "AND i.turn_id = ?"
        params: list[Any] = [space_id]
        if turn_id is not None:
            params.append(turn_id)
        params.append(max(1, min(limit, 1000)))
        rows = self._connection.execute(
            f"""
            SELECT i.*, c.capability_key, c.display_name, c.capability_kind
            FROM capability_invocations i
            JOIN capability_registry c ON c.id = i.capability_id
            WHERE i.space_id = ? {clause}
            ORDER BY i.started_at DESC, i.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [self._row(row) for row in rows]

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["input_summary"] = from_json_text(data.pop("input_summary_json"))
        data["output_summary"] = from_json_text(data.pop("output_summary_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class CapabilitySnapshotRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        space_id: str,
        turn_id: str | None,
        model_instance_id: str | None,
        snapshot: dict[str, Any],
        snapshot_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(snapshot)
        ensure_json_serializable(metadata or {})
        snapshot_id = new_id()
        self._connection.execute(
            """
            INSERT INTO capability_effective_snapshots(
                id, space_id, turn_id, model_instance_id, snapshot_json,
                snapshot_hash, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                space_id,
                turn_id,
                model_instance_id,
                to_json_text(snapshot),
                snapshot_hash,
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        row = self._connection.execute(
            "SELECT * FROM capability_effective_snapshots WHERE id = ?", (snapshot_id,)
        ).fetchone()
        assert row is not None
        data = dict(row)
        data["snapshot"] = from_json_text(data.pop("snapshot_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class CapabilityContextResultRepository:
    """Frozen context-safe result envelopes linked to successful capability receipts."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        capability_invocation_id: str,
        capability_id: str,
        capability_key: str,
        space_id: str,
        turn_id: str,
        model_instance_id: str | None,
        source_type: str,
        source_id: str,
        source_version_id: str | None,
        context_text: str,
        context_json: dict[str, Any] | None,
        context_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(context_json or {})
        ensure_json_serializable(metadata or {})
        result_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO capability_context_results(
                id, capability_invocation_id, capability_id, capability_key,
                space_id, turn_id, model_instance_id, source_type, source_id,
                source_version_id, context_status, context_text, context_json,
                context_hash, created_at, updated_at, granted_at,
                granted_by_actor_type, granted_by_actor_id, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'available', ?, ?, ?, ?, ?, NULL, NULL, NULL, ?)
            """,
            (
                result_id,
                capability_invocation_id,
                capability_id,
                capability_key,
                space_id,
                turn_id,
                model_instance_id,
                source_type,
                source_id,
                source_version_id,
                context_text,
                to_json_text(context_json or {}),
                context_hash,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(result_id)

    def get(self, result_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT r.*, i.status AS invocation_status, i.input_hash AS invocation_input_hash,
                   i.output_hash AS invocation_output_hash, i.finished_at AS invocation_finished_at
            FROM capability_context_results r
            JOIN capability_invocations i ON i.id = r.capability_invocation_id
            WHERE r.id = ?
            """,
            (result_id,),
        ).fetchone()
        return self._row(row) if row is not None else None

    def get_by_invocation(self, invocation_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT r.*, i.status AS invocation_status, i.input_hash AS invocation_input_hash,
                   i.output_hash AS invocation_output_hash, i.finished_at AS invocation_finished_at
            FROM capability_context_results r
            JOIN capability_invocations i ON i.id = r.capability_invocation_id
            WHERE r.capability_invocation_id = ?
            """,
            (invocation_id,),
        ).fetchone()
        return self._row(row) if row is not None else None

    def require(self, result_id: str) -> dict[str, Any]:
        value = self.get(result_id)
        if value is None:
            raise KeyError(result_id)
        return value

    def list_explicit(
        self,
        *,
        result_ids: list[str],
        space_id: str,
        turn_id: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        unique_ids = list(dict.fromkeys(str(value).strip() for value in result_ids if str(value).strip()))
        if not unique_ids:
            return []
        unique_ids = unique_ids[: max(1, min(limit, 100))]
        placeholders = ",".join("?" for _ in unique_ids)
        rows = self._connection.execute(
            f"""
            SELECT r.*, i.status AS invocation_status, i.input_hash AS invocation_input_hash,
                   i.output_hash AS invocation_output_hash, i.finished_at AS invocation_finished_at
            FROM capability_context_results r
            JOIN capability_invocations i ON i.id = r.capability_invocation_id
            WHERE r.id IN ({placeholders}) AND r.space_id = ? AND r.turn_id = ?
            """,
            [*unique_ids, space_id, turn_id],
        ).fetchall()
        by_id = {str(row["id"]): self._row(row) for row in rows}
        return [by_id[result_id] for result_id in unique_ids if result_id in by_id]

    def set_context_status(
        self,
        result_id: str,
        *,
        status: str,
        actor_type: str | None,
        actor_id: str | None,
    ) -> dict[str, Any]:
        now = utc_now()
        granted = status == "granted"
        self._connection.execute(
            """
            UPDATE capability_context_results
            SET context_status = ?, updated_at = ?, granted_at = ?,
                granted_by_actor_type = ?, granted_by_actor_id = ?
            WHERE id = ?
            """,
            (
                status,
                now,
                now if granted else None,
                actor_type if granted else None,
                actor_id if granted else None,
                result_id,
            ),
        )
        return self.require(result_id)

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["context"] = from_json_text(data.pop("context_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
