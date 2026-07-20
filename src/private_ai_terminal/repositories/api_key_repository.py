"""Repositories for M05 API key references and provider invocation records."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class ApiKeyRefRepository:
    """Stores key aliases and opaque storage references only; never stores secret values."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        provider_name: str,
        key_alias: str,
        storage_ref: str,
        storage_backend: str = "local_file",
        is_active: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        ensure_json_serializable(metadata or {})
        now = utc_now()
        key_ref_id = new_id()
        self._connection.execute(
            """
            INSERT INTO api_key_refs(
                id, provider_name, key_alias, storage_ref, storage_backend,
                is_active, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                key_ref_id,
                provider_name,
                key_alias,
                storage_ref,
                storage_backend,
                int(is_active),
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return key_ref_id

    def get(self, key_ref_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM api_key_refs WHERE id = ?", (key_ref_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def list(self, *, include_inactive: bool = False, provider_name: str | None = None) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if not include_inactive:
            clauses.append("is_active = 1")
        if provider_name is not None:
            clauses.append("provider_name = ?")
            params.append(provider_name)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"SELECT * FROM api_key_refs {where} ORDER BY provider_name, key_alias, created_at",
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_active(self, key_ref_id: str, *, is_active: bool) -> None:
        self._connection.execute(
            "UPDATE api_key_refs SET is_active = ?, updated_at = ? WHERE id = ?",
            (int(is_active), utc_now(), key_ref_id),
        )

    def mark_verified(self, key_ref_id: str) -> None:
        now = utc_now()
        self._connection.execute(
            "UPDATE api_key_refs SET last_verified_at = ?, updated_at = ? WHERE id = ?",
            (now, now, key_ref_id),
        )

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["is_active"] = bool(item["is_active"])
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item


class ProviderInvocationRecordRepository:
    """Append-only metadata records for provider calls with no prompt or key material."""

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
        error_code: str | None = None,
        request_metadata: dict[str, Any] | None = None,
        response_metadata: dict[str, Any] | None = None,
        token_usage: dict[str, Any] | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        for value in (request_metadata or {}, response_metadata or {}, token_usage or {}, metadata or {}):
            ensure_json_serializable(value)
        now = utc_now()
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
                started_at or now,
                completed_at or now,
                to_json_text(metadata or {}),
            ),
        )
        return record_id

    def list_for_model(self, model_instance_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            "SELECT * FROM provider_invocation_records WHERE model_instance_id = ? ORDER BY started_at",
            (model_instance_id,),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["stream"] = bool(item["stream"])
        item["request_metadata"] = from_json_text(item.pop("request_metadata_json"))
        item["response_metadata"] = from_json_text(item.pop("response_metadata_json"))
        item["token_usage"] = from_json_text(item.pop("token_usage_json"))
        item["metadata"] = from_json_text(item.pop("metadata_json"))
        return item
