"""Repositories for M28 image and voice assets/tasks."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

MEDIA_TASK_KINDS = {"image_understanding", "ocr", "image_generation", "speech_to_text", "text_to_speech"}
MEDIA_ASSET_KINDS = {"image", "audio", "generated_image", "generated_audio", "ocr_text", "transcript"}


class MediaToolConfigRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        tool_kind: str,
        name: str,
        provider_name: str = "manual",
        api_base_url: str = "",
        api_key_ref: str | None = None,
        enabled: bool = True,
        requires_confirmation: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        config_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO media_tool_configs(
                id, project_id, tool_kind, name, provider_name, api_base_url, api_key_ref,
                enabled, requires_confirmation, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                config_id,
                project_id,
                tool_kind,
                name.strip(),
                provider_name.strip() or "manual",
                api_base_url,
                api_key_ref,
                int(enabled),
                int(requires_confirmation),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(config_id)

    def get(self, config_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM media_tool_configs WHERE id = ?", (config_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, config_id: str) -> dict[str, Any]:
        item = self.get(config_id)
        if item is None:
            raise KeyError(config_id)
        return item

    def list(
        self,
        *,
        project_id: str | None = None,
        tool_kind: str | None = None,
        enabled: bool | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if tool_kind is not None:
            clauses.append("tool_kind = ?")
            params.append(tool_kind)
        if enabled is not None:
            clauses.append("enabled = ?")
            params.append(int(enabled))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM media_tool_configs
            {where}
            ORDER BY tool_kind, updated_at DESC, created_at DESC, name
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_enabled(self, config_id: str, *, enabled: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE media_tool_configs SET enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), utc_now(), config_id),
        )
        return self.require(config_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["enabled"] = bool(data["enabled"])
        data["requires_confirmation"] = bool(data["requires_confirmation"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class MediaAssetRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        asset_kind: str,
        display_name: str,
        original_filename: str = "",
        mime_type: str = "",
        size_bytes: int = 0,
        checksum_sha256: str = "",
        storage_ref: str = "",
        storage_status: str = "registered",
        content_summary: str = "",
        text_excerpt: str = "",
        context_enabled: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        asset_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO media_assets(
                id, project_id, conversation_id, asset_kind, display_name, original_filename,
                mime_type, size_bytes, checksum_sha256, storage_ref, storage_status,
                content_summary, text_excerpt, context_enabled, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset_id,
                project_id,
                conversation_id,
                asset_kind,
                display_name.strip(),
                original_filename,
                mime_type,
                max(0, int(size_bytes or 0)),
                checksum_sha256,
                storage_ref,
                storage_status,
                content_summary,
                text_excerpt,
                int(context_enabled),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(asset_id)

    def get(self, asset_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, asset_id: str) -> dict[str, Any]:
        item = self.get(asset_id)
        if item is None:
            raise KeyError(asset_id)
        return item

    def list(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        asset_kind: str | None = None,
        context_enabled: bool | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if conversation_id is not None:
            clauses.append("conversation_id = ?")
            params.append(conversation_id)
        if asset_kind is not None:
            clauses.append("asset_kind = ?")
            params.append(asset_kind)
        if context_enabled is not None:
            clauses.append("context_enabled = ?")
            params.append(int(context_enabled))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM media_assets
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def update_storage(
        self,
        asset_id: str,
        *,
        mime_type: str,
        size_bytes: int,
        checksum_sha256: str,
        storage_ref: str,
        storage_status: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        current = self.require(asset_id)
        merged_metadata = {**dict(current.get("metadata") or {}), **dict(metadata or {})}
        self._connection.execute(
            """
            UPDATE media_assets
            SET mime_type = ?, size_bytes = ?, checksum_sha256 = ?, storage_ref = ?,
                storage_status = ?, metadata_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                mime_type, max(0, int(size_bytes)), checksum_sha256, storage_ref, storage_status,
                to_json_text(merged_metadata), utc_now(), asset_id,
            ),
        )
        return self.require(asset_id)

    def set_context_enabled(self, asset_id: str, *, context_enabled: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE media_assets SET context_enabled = ?, updated_at = ? WHERE id = ?",
            (int(context_enabled), utc_now(), asset_id),
        )
        return self.require(asset_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["context_enabled"] = bool(data["context_enabled"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class MediaTaskRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        task_kind: str,
        provider_config_id: str | None = None,
        input_asset_id: str | None = None,
        output_asset_id: str | None = None,
        prompt_text: str = "",
        result_text: str = "",
        result: dict[str, Any] | None = None,
        requires_confirmation: bool = True,
        metadata: dict[str, Any] | None = None,
        execution_mode: str = "legacy_untrusted",
        provider_name: str = "manual",
        space_id: str | None = None,
        turn_id: str | None = None,
        model_instance_id: str | None = None,
        capability_invocation_id: str | None = None,
        capability_context_result_id: str | None = None,
        provider_request_hash: str | None = None,
        provider_response_hash: str | None = None,
        provider_started_at: str | None = None,
        provider_finished_at: str | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(result or {})
        ensure_json_serializable(metadata or {})
        task_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO media_tasks(
                id, project_id, conversation_id, task_kind, provider_config_id, input_asset_id, output_asset_id,
                prompt_text, status, requires_confirmation, confirmed_by_user, result_text, result_json,
                confirmed_at, finished_at, created_at, updated_at, metadata_json,
                execution_mode, provider_name, space_id, turn_id, model_instance_id,
                capability_invocation_id, capability_context_result_id, provider_request_hash,
                provider_response_hash, provider_started_at, provider_finished_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending_confirmation', ?, 0, ?, ?, NULL, NULL, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                project_id,
                conversation_id,
                task_kind,
                provider_config_id,
                input_asset_id,
                output_asset_id,
                prompt_text,
                int(requires_confirmation),
                result_text,
                to_json_text(result or {}),
                now,
                now,
                to_json_text(metadata or {}),
                execution_mode,
                provider_name,
                space_id,
                turn_id,
                model_instance_id,
                capability_invocation_id,
                capability_context_result_id,
                provider_request_hash,
                provider_response_hash,
                provider_started_at,
                provider_finished_at,
            ),
        )
        return self.require(task_id)

    def get(self, task_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM media_tasks WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, task_id: str) -> dict[str, Any]:
        item = self.get(task_id)
        if item is None:
            raise KeyError(task_id)
        return item

    def list(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        task_kind: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if conversation_id is not None:
            clauses.append("conversation_id = ?")
            params.append(conversation_id)
        if task_kind is not None:
            clauses.append("task_kind = ?")
            params.append(task_kind)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM media_tasks
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def attach_capability_result(self, task_id: str, *, result_id: str) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE media_tasks SET capability_context_result_id = ?, updated_at = ? WHERE id = ?",
            (result_id, utc_now(), task_id),
        )
        return self.require(task_id)

    def confirm(self, task_id: str, *, status: str = "succeeded") -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE media_tasks
            SET status = ?, confirmed_by_user = 1, confirmed_at = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, now, now, now, task_id),
        )
        return self.require(task_id)

    def reject(self, task_id: str, *, reason: str = "Rejected by user.") -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE media_tasks
            SET status = 'rejected', result_text = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (reason, now, now, task_id),
        )
        return self.require(task_id)

    def attach_output(self, task_id: str, *, output_asset_id: str) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE media_tasks SET output_asset_id = ?, updated_at = ? WHERE id = ?",
            (output_asset_id, utc_now(), task_id),
        )
        return self.require(task_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["requires_confirmation"] = bool(data["requires_confirmation"])
        data["confirmed_by_user"] = bool(data["confirmed_by_user"])
        data["result"] = from_json_text(data.pop("result_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
