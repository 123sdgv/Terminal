"""Repository boundary for API key references and provider invocation records."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class ApiKeyRefRepository:
    """Persists opaque API-key references; secret material never enters SQLite."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        provider_name: str,
        key_alias: str,
        storage_ref: str,
        storage_backend: str = "local_file",
        metadata: dict[str, Any] | None = None,
        key_ref_id: str | None = None,
    ) -> str:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        record_id = key_ref_id or new_id()
        self._connection.execute(
            """
            INSERT INTO api_key_refs(
                id, provider_name, key_alias, storage_ref, storage_backend,
                is_active, last_verified_at, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, 1, NULL, ?, ?, ?)
            """,
            (
                record_id,
                provider_name,
                key_alias,
                storage_ref,
                storage_backend,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return record_id

    def get(self, key_ref_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM api_key_refs WHERE id = ?",
            (key_ref_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list(
        self,
        *,
        include_inactive: bool = False,
        provider_name: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_inactive:
            clauses.append("is_active = 1")
        if provider_name is not None:
            clauses.append("provider_name = ?")
            params.append(provider_name)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM api_key_refs
            {where}
            ORDER BY provider_name, key_alias, created_at, id
            """,
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_active(self, key_ref_id: str, *, is_active: bool) -> None:
        cursor = self._connection.execute(
            "UPDATE api_key_refs SET is_active = ?, updated_at = ? WHERE id = ?",
            (int(is_active), utc_now(), key_ref_id),
        )
        if cursor.rowcount != 1:
            raise KeyError(key_ref_id)

    def update_storage(
        self,
        key_ref_id: str,
        *,
        storage_ref: str,
        storage_backend: str,
        metadata: dict[str, Any] | None = None,
        verified: bool = False,
    ) -> None:
        ensure_json_serializable(metadata or {})
        cursor = self._connection.execute(
            """
            UPDATE api_key_refs
            SET storage_ref = ?, storage_backend = ?, metadata_json = ?,
                last_verified_at = CASE WHEN ? = 1 THEN ? ELSE last_verified_at END,
                updated_at = ?
            WHERE id = ?
            """,
            (
                storage_ref,
                storage_backend,
                to_json_text(metadata or {}),
                int(verified),
                utc_now(),
                utc_now(),
                key_ref_id,
            ),
        )
        if cursor.rowcount != 1:
            raise KeyError(key_ref_id)

    def mark_verified(self, key_ref_id: str) -> None:
        now = utc_now()
        cursor = self._connection.execute(
            "UPDATE api_key_refs SET last_verified_at = ?, updated_at = ? WHERE id = ?",
            (now, now, key_ref_id),
        )
        if cursor.rowcount != 1:
            raise KeyError(key_ref_id)

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata_json"] = from_json_text(str(data.get("metadata_json") or "{}"))
        data["is_active"] = bool(data["is_active"])
        return data


class ProviderInvocationRecordRepository:
    """Persists provider-call metadata without prompts or credential material."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def insert(
        self,
        *,
        model_instance_id: str,
        provider_name: str,
        api_key_ref_id: str | None,
        upstream_model_id: str,
        request_kind: str,
        stream: bool,
        timeout_seconds: float,
        retry_count: int,
        status: str,
        error_code: str | None,
        request_metadata: dict[str, Any] | None,
        response_metadata: dict[str, Any] | None,
        token_usage: dict[str, Any] | None,
        started_at: str,
        completed_at: str,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        for value in (request_metadata or {}, response_metadata or {}, token_usage or {}, metadata or {}):
            ensure_json_serializable(value)
        record_id = new_id()
        self._connection.execute(
            """
            INSERT INTO provider_invocation_records(
                id, model_instance_id, provider_name, api_key_ref_id, upstream_model_id,
                request_kind, stream, timeout_seconds, retry_count, status, error_code,
                request_metadata_json, response_metadata_json, token_usage_json,
                started_at, completed_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                model_instance_id,
                provider_name,
                api_key_ref_id,
                upstream_model_id,
                request_kind,
                int(stream),
                timeout_seconds,
                retry_count,
                status,
                error_code,
                to_json_text(request_metadata or {}),
                to_json_text(response_metadata or {}),
                to_json_text(token_usage or {}),
                started_at,
                completed_at,
                to_json_text(metadata or {}),
            ),
        )
        return record_id

    def get(self, record_id: str) -> dict[str, Any] | None:
        row = self._connection.execute(
            "SELECT * FROM provider_invocation_records WHERE id = ?",
            (record_id,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        for field in ("request_metadata_json", "response_metadata_json", "token_usage_json", "metadata_json"):
            data[field] = from_json_text(str(data.get(field) or "{}"))
        data["stream"] = bool(data["stream"])
        return data
