"""Persistence boundary for versioned Skill workflow contracts."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class SkillRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create_definition(
        self,
        *,
        skill_key: str,
        display_name: str,
        description: str,
        prompt_template: str,
        input_schema: dict[str, Any],
        steps: list[dict[str, Any]],
        contract_hash: str,
        actor_type: str,
        actor_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(input_schema)
        ensure_json_serializable(steps)
        ensure_json_serializable(metadata or {})
        now = utc_now()
        skill_id = new_id()
        version_id = new_id()
        self._connection.execute(
            """
            INSERT INTO skill_definitions(
                id, skill_key, display_name, description, enabled, active_version_id,
                created_at, updated_at, disabled_at, metadata_json
            ) VALUES (?, ?, ?, ?, 1, NULL, ?, ?, NULL, ?)
            """,
            (skill_id, skill_key, display_name, description, now, now, to_json_text(metadata or {})),
        )
        self._connection.execute(
            """
            INSERT INTO skill_versions(
                id, skill_id, version_number, prompt_template, input_schema_json,
                steps_json, contract_hash, created_by_actor_type, created_by_actor_id,
                created_at, metadata_json
            ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                skill_id,
                prompt_template,
                to_json_text(input_schema),
                to_json_text(steps),
                contract_hash,
                actor_type,
                actor_id,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            "UPDATE skill_definitions SET active_version_id = ? WHERE id = ?",
            (version_id, skill_id),
        )
        return self.require_definition(skill_id)

    def add_version(
        self,
        *,
        skill_id: str,
        prompt_template: str,
        input_schema: dict[str, Any],
        steps: list[dict[str, Any]],
        contract_hash: str,
        actor_type: str,
        actor_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(input_schema)
        ensure_json_serializable(steps)
        ensure_json_serializable(metadata or {})
        current = self.require_definition(skill_id)
        next_version = int(current["active_version"]["version_number"]) + 1
        version_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO skill_versions(
                id, skill_id, version_number, prompt_template, input_schema_json,
                steps_json, contract_hash, created_by_actor_type, created_by_actor_id,
                created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id,
                skill_id,
                next_version,
                prompt_template,
                to_json_text(input_schema),
                to_json_text(steps),
                contract_hash,
                actor_type,
                actor_id,
                now,
                to_json_text(metadata or {}),
            ),
        )
        self._connection.execute(
            "UPDATE skill_definitions SET active_version_id = ?, updated_at = ? WHERE id = ?",
            (version_id, now, skill_id),
        )
        return self.require_definition(skill_id)

    def get_definition(self, skill_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT d.*, v.version_number, v.prompt_template, v.input_schema_json,
                   v.steps_json, v.contract_hash, v.created_by_actor_type,
                   v.created_by_actor_id, v.created_at AS version_created_at,
                   v.metadata_json AS version_metadata_json
            FROM skill_definitions d
            LEFT JOIN skill_versions v ON v.id = d.active_version_id
            WHERE d.id = ?
            """,
            (skill_id,),
        ).fetchone()
        return self._definition_row(row) if row is not None else None

    def get_definition_by_key(self, skill_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT d.*, v.version_number, v.prompt_template, v.input_schema_json,
                   v.steps_json, v.contract_hash, v.created_by_actor_type,
                   v.created_by_actor_id, v.created_at AS version_created_at,
                   v.metadata_json AS version_metadata_json
            FROM skill_definitions d
            LEFT JOIN skill_versions v ON v.id = d.active_version_id
            WHERE d.skill_key = ?
            """,
            (skill_key,),
        ).fetchone()
        return self._definition_row(row) if row is not None else None

    def require_definition(self, skill_id: str) -> dict[str, Any]:
        value = self.get_definition(skill_id)
        if value is None:
            raise KeyError(skill_id)
        return value

    def list_definitions(self, *, enabled: bool | None = None) -> list[dict[str, Any]]:
        clause = "" if enabled is None else "WHERE d.enabled = ?"
        params: list[Any] = [] if enabled is None else [int(enabled)]
        rows = self._connection.execute(
            f"""
            SELECT d.*, v.version_number, v.prompt_template, v.input_schema_json,
                   v.steps_json, v.contract_hash, v.created_by_actor_type,
                   v.created_by_actor_id, v.created_at AS version_created_at,
                   v.metadata_json AS version_metadata_json
            FROM skill_definitions d
            LEFT JOIN skill_versions v ON v.id = d.active_version_id
            {clause}
            ORDER BY d.skill_key
            """,
            params,
        ).fetchall()
        return [self._definition_row(row) for row in rows]

    def get_version(self, version_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM skill_versions WHERE id = ?",
            (version_id,),
        ).fetchone()
        return self._version_row(row) if row is not None else None

    def get_version_number(self, skill_id: str, version_number: int) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM skill_versions WHERE skill_id = ? AND version_number = ?",
            (skill_id, version_number),
        ).fetchone()
        return self._version_row(row) if row is not None else None

    def upsert_binding(
        self,
        *,
        space_id: str,
        skill_id: str,
        skill_version_id: str | None,
        enabled: bool,
        binding_policy: dict[str, Any] | None,
        mounted_by_pending_change_id: str | None,
        metadata: dict[str, Any] | None,
    ) -> dict[str, Any]:
        ensure_json_serializable(binding_policy or {})
        ensure_json_serializable(metadata or {})
        existing = self.get_binding(space_id=space_id, skill_id=skill_id)
        now = utc_now()
        if existing is None:
            binding_id = new_id()
            self._connection.execute(
                """
                INSERT INTO space_skill_bindings(
                    id, space_id, skill_id, skill_version_id, enabled,
                    binding_policy_json, mounted_by_pending_change_id,
                    created_at, updated_at, disabled_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    binding_id,
                    space_id,
                    skill_id,
                    skill_version_id,
                    int(enabled),
                    to_json_text(binding_policy or {}),
                    mounted_by_pending_change_id,
                    now,
                    now,
                    None if enabled else now,
                    to_json_text(metadata or {}),
                ),
            )
            return self.require_binding(binding_id)
        self._connection.execute(
            """
            UPDATE space_skill_bindings
            SET skill_version_id = ?, enabled = ?, binding_policy_json = ?,
                mounted_by_pending_change_id = ?, updated_at = ?, disabled_at = ?,
                metadata_json = ?
            WHERE id = ?
            """,
            (
                skill_version_id,
                int(enabled),
                to_json_text(binding_policy or {}),
                mounted_by_pending_change_id,
                now,
                None if enabled else now,
                to_json_text(metadata or {}),
                existing["id"],
            ),
        )
        return self.require_binding(str(existing["id"]))

    def get_binding(self, *, space_id: str, skill_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            self._binding_select() + " WHERE b.space_id = ? AND b.skill_id = ?",
            (space_id, skill_id),
        ).fetchone()
        return self._binding_row(row) if row is not None else None

    def get_binding_by_key(self, *, space_id: str, skill_key: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            self._binding_select() + " WHERE b.space_id = ? AND d.skill_key = ?",
            (space_id, skill_key),
        ).fetchone()
        return self._binding_row(row) if row is not None else None

    def require_binding(self, binding_id: str) -> dict[str, Any]:
        row = self._connection.execute(
            self._binding_select() + " WHERE b.id = ?",
            (binding_id,),
        ).fetchone()
        if row is None:
            raise KeyError(binding_id)
        return self._binding_row(row)

    def list_bindings(self, *, space_id: str, enabled: bool | None = None) -> list[dict[str, Any]]:
        clause = "" if enabled is None else " AND b.enabled = ?"
        params: list[Any] = [space_id]
        if enabled is not None:
            params.append(int(enabled))
        rows = self._connection.execute(
            self._binding_select() + f" WHERE b.space_id = ?{clause} ORDER BY d.skill_key",
            params,
        ).fetchall()
        return [self._binding_row(row) for row in rows]

    def create_run(
        self,
        *,
        skill_id: str,
        skill_version_id: str,
        binding_id: str,
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        capability_invocation_id: str,
        input_summary: dict[str, Any],
        input_hash: str,
        rendered_prompt_text: str,
        rendered_prompt_hash: str,
        step_plan: list[dict[str, Any]],
        contract_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(input_summary)
        ensure_json_serializable(step_plan)
        ensure_json_serializable(metadata or {})
        run_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO skill_runs(
                id, skill_id, skill_version_id, binding_id, space_id, turn_id,
                model_instance_id, capability_invocation_id, capability_context_result_id,
                status, execution_mode, input_summary_json, input_hash,
                rendered_prompt_text, rendered_prompt_hash, step_plan_json,
                tool_execution_count, contract_hash, created_at, prepared_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'prepared', 'contract_only', ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                run_id,
                skill_id,
                skill_version_id,
                binding_id,
                space_id,
                turn_id,
                model_instance_id,
                capability_invocation_id,
                to_json_text(input_summary),
                input_hash,
                rendered_prompt_text,
                rendered_prompt_hash,
                to_json_text(step_plan),
                contract_hash,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_run(run_id)

    def link_context_result(self, run_id: str, result_id: str) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE skill_runs SET capability_context_result_id = ? WHERE id = ?",
            (result_id, run_id),
        )
        return self.require_run(run_id)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            """
            SELECT r.*, d.skill_key, d.display_name, v.version_number
            FROM skill_runs r
            JOIN skill_definitions d ON d.id = r.skill_id
            JOIN skill_versions v ON v.id = r.skill_version_id
            WHERE r.id = ?
            """,
            (run_id,),
        ).fetchone()
        return self._run_row(row) if row is not None else None

    def require_run(self, run_id: str) -> dict[str, Any]:
        value = self.get_run(run_id)
        if value is None:
            raise KeyError(run_id)
        return value

    @staticmethod
    def _binding_select() -> str:
        return """
            SELECT b.*, d.skill_key, d.display_name, d.description,
                   d.enabled AS skill_enabled, d.active_version_id,
                   COALESCE(b.skill_version_id, d.active_version_id) AS resolved_version_id,
                   v.version_number, v.prompt_template, v.input_schema_json,
                   v.steps_json, v.contract_hash
            FROM space_skill_bindings b
            JOIN skill_definitions d ON d.id = b.skill_id
            LEFT JOIN skill_versions v ON v.id = COALESCE(b.skill_version_id, d.active_version_id)
        """

    @staticmethod
    def _definition_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        active_version_id = data.get("active_version_id")
        version = None
        if active_version_id is not None:
            version = {
                "id": active_version_id,
                "skill_id": data["id"],
                "version_number": int(data.pop("version_number")),
                "prompt_template": data.pop("prompt_template"),
                "input_schema": from_json_text(data.pop("input_schema_json")),
                "steps": from_json_text(data.pop("steps_json")),
                "contract_hash": data.pop("contract_hash"),
                "created_by_actor_type": data.pop("created_by_actor_type"),
                "created_by_actor_id": data.pop("created_by_actor_id"),
                "created_at": data.pop("version_created_at"),
                "metadata": from_json_text(data.pop("version_metadata_json")),
            }
        else:
            for key in (
                "version_number", "prompt_template", "input_schema_json", "steps_json",
                "contract_hash", "created_by_actor_type", "created_by_actor_id",
                "version_created_at", "version_metadata_json",
            ):
                data.pop(key, None)
        data["enabled"] = bool(data["enabled"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["active_version"] = version
        return data

    @staticmethod
    def _version_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["input_schema"] = from_json_text(data.pop("input_schema_json"))
        data["steps"] = from_json_text(data.pop("steps_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["version_number"] = int(data["version_number"])
        return data

    @staticmethod
    def _binding_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key in ("enabled", "skill_enabled"):
            data[key] = bool(data[key])
        data["binding_policy"] = from_json_text(data.pop("binding_policy_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["input_schema"] = from_json_text(data.pop("input_schema_json"))
        data["steps"] = from_json_text(data.pop("steps_json"))
        data["version_number"] = int(data["version_number"])
        return data

    @staticmethod
    def _run_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["input_summary"] = from_json_text(data.pop("input_summary_json"))
        data["step_plan"] = from_json_text(data.pop("step_plan_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["tool_execution_count"] = int(data["tool_execution_count"])
        data["version_number"] = int(data["version_number"])
        return data
