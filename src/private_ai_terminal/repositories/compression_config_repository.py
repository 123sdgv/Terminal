"""M16 repositories for compression worker configuration and task records."""

from __future__ import annotations

import hashlib
import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

CONFIG_JSON_FIELDS = {"output_schema_json", "metadata_json"}
TASK_JSON_FIELDS = {"source_refs_json", "output_json", "validation_report_json", "metadata_json"}


class CompressionConfigRepository:
    """Persists compression worker slot configuration."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        model_instance_id: str,
        config_key: str,
        name: str,
        runtime_role: str,
        task_type: str,
        provider_name: str,
        upstream_model_id: str,
        prompt_template: str = "",
        output_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 600,
        timeout_seconds: float = 25.0,
        json_repair_limit: int = 1,
        fallback_strategy: str = "skip_compression",
        enabled: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (output_schema or {}, metadata or {}):
            ensure_json_serializable(value)
        now = utc_now()
        config_id = new_id()
        self._connection.execute(
            """
            INSERT INTO local_compression_configs(
                id, model_instance_id, config_key, name, runtime_role, task_type,
                provider_name, upstream_model_id, prompt_template, output_schema_json,
                temperature, max_tokens, timeout_seconds, json_repair_limit,
                fallback_strategy, enabled, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                config_id,
                model_instance_id,
                config_key,
                name,
                runtime_role,
                task_type,
                provider_name,
                upstream_model_id,
                prompt_template,
                to_json_text(output_schema or {}),
                temperature,
                max_tokens,
                timeout_seconds,
                json_repair_limit,
                fallback_strategy,
                int(enabled),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(config_id)

    def get(self, config_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM local_compression_configs WHERE id = ?", (config_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def get_by_key(self, config_key: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM local_compression_configs WHERE config_key = ?", (config_key,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, config_id: str) -> dict[str, Any]:
        config = self.get(config_id)
        if config is None:
            raise KeyError(config_id)
        return config

    def list(
        self,
        *,
        include_disabled: bool = False,
        runtime_role: str | None = None,
        task_type: str | None = None,
        model_instance_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_disabled:
            clauses.append("enabled = 1")
        if runtime_role is not None:
            clauses.append("runtime_role = ?")
            params.append(runtime_role)
        if task_type is not None:
            clauses.append("task_type = ?")
            params.append(task_type)
        if model_instance_id is not None:
            clauses.append("model_instance_id = ?")
            params.append(model_instance_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM local_compression_configs
            {where}
            ORDER BY runtime_role, config_key, created_at
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def update(
        self,
        config_id: str,
        *,
        name: str | None = None,
        prompt_template: str | None = None,
        output_schema: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: float | None = None,
        fallback_strategy: str | None = None,
        enabled: bool | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        assignments: list[str] = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        for column, value in {
            "name": name,
            "prompt_template": prompt_template,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout_seconds": timeout_seconds,
            "fallback_strategy": fallback_strategy,
            "enabled": None if enabled is None else int(enabled),
        }.items():
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        for column, value in {"output_schema_json": output_schema, "metadata_json": metadata}.items():
            if value is not None:
                ensure_json_serializable(value)
                assignments.append(f"{column} = ?")
                params.append(to_json_text(value))
        if enabled is not None:
            assignments.append("disabled_at = CASE WHEN ? = 0 THEN ? ELSE NULL END")
            params.extend([int(enabled), utc_now()])
        params.append(config_id)
        self._connection.execute(f"UPDATE local_compression_configs SET {', '.join(assignments)} WHERE id = ?", params)
        return self.require(config_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in CONFIG_JSON_FIELDS:
            data[field] = from_json_text(data[field])
        data["enabled"] = bool(data["enabled"])
        return data


class CompressionTaskRepository:
    """Persists compression worker attempts, validation, repair, and downgrade decisions."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        config_id: str | None,
        model_instance_id: str,
        runtime_role: str,
        task_type: str,
        input_payload: dict[str, Any],
        input_token_estimate: int,
        source_refs: list[str] | None = None,
        provider_invocation_record_id: str | None = None,
        status: str = "started",
        repair_attempts: int = 0,
        downgraded: bool = False,
        downgrade_reason: str = "",
        fallback_strategy: str = "skip_compression",
        output: dict[str, Any] | None = None,
        validation_report: dict[str, Any] | None = None,
        output_token_estimate: int = 0,
        saved_token_estimate: int = 0,
        finished: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (input_payload, source_refs or [], output or {}, validation_report or {}, metadata or {}):
            ensure_json_serializable(value)
        task_id = new_id()
        now = utc_now()
        input_text = to_json_text(input_payload)
        input_hash = hashlib.sha256(input_text.encode("utf-8")).hexdigest()
        self._connection.execute(
            """
            INSERT INTO compression_task_records(
                id, config_id, model_instance_id, runtime_role, task_type, input_hash,
                input_token_estimate, output_token_estimate, saved_token_estimate,
                source_refs_json, provider_invocation_record_id, status, repair_attempts,
                downgraded, downgrade_reason, fallback_strategy, output_json,
                validation_report_json, started_at, finished_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                config_id,
                model_instance_id,
                runtime_role,
                task_type,
                input_hash,
                max(0, input_token_estimate),
                max(0, output_token_estimate),
                max(0, saved_token_estimate),
                to_json_text(source_refs or []),
                provider_invocation_record_id,
                status,
                repair_attempts,
                int(downgraded),
                downgrade_reason,
                fallback_strategy,
                to_json_text(output or {}),
                to_json_text(validation_report or {}),
                now,
                now if finished else None,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(task_id)

    def finish(
        self,
        task_id: str,
        *,
        status: str,
        repair_attempts: int,
        downgraded: bool,
        downgrade_reason: str,
        fallback_strategy: str,
        output: dict[str, Any] | None,
        validation_report: dict[str, Any] | None,
        output_token_estimate: int,
        saved_token_estimate: int,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for value in (output or {}, validation_report or {}, metadata or {}):
            ensure_json_serializable(value)
        self._connection.execute(
            """
            UPDATE compression_task_records
            SET status = ?, repair_attempts = ?, downgraded = ?, downgrade_reason = ?,
                fallback_strategy = ?, output_json = ?, validation_report_json = ?,
                output_token_estimate = ?, saved_token_estimate = ?, finished_at = ?, metadata_json = ?
            WHERE id = ?
            """,
            (
                status,
                repair_attempts,
                int(downgraded),
                downgrade_reason,
                fallback_strategy,
                to_json_text(output or {}),
                to_json_text(validation_report or {}),
                max(0, output_token_estimate),
                max(0, saved_token_estimate),
                utc_now(),
                to_json_text(metadata or {}),
                task_id,
            ),
        )
        return self.require(task_id)

    def get(self, task_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM compression_task_records WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, task_id: str) -> dict[str, Any]:
        task = self.get(task_id)
        if task is None:
            raise KeyError(task_id)
        return task

    def list_for_config(self, config_id: str, *, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM compression_task_records
            WHERE config_id = ?
            ORDER BY started_at DESC
            LIMIT ? OFFSET ?
            """,
            (config_id, max(1, min(limit, 500)), max(0, offset)),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for field in TASK_JSON_FIELDS:
            data[field] = from_json_text(data[field])
        data["downgraded"] = bool(data["downgraded"])
        return data
