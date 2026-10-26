"""Repositories for M27 search configuration, runs, and evidence packs."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class SearchToolConfigRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        name: str,
        provider_name: str = "manual",
        api_base_url: str = "",
        api_key_ref: str | None = None,
        enabled: bool = True,
        auto_allow_in_project: bool = False,
        default_result_limit: int = 5,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        config_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO search_tool_configs(
                id, project_id, name, provider_name, api_base_url, api_key_ref, enabled,
                auto_allow_in_project, default_result_limit, created_at, updated_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                config_id,
                project_id,
                name.strip(),
                provider_name.strip() or "manual",
                api_base_url,
                api_key_ref,
                int(enabled),
                int(auto_allow_in_project),
                default_result_limit,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require(config_id)

    def get(self, config_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM search_tool_configs WHERE id = ?", (config_id,)).fetchone()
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
        enabled: bool | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        if enabled is not None:
            clauses.append("enabled = ?")
            params.append(int(enabled))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM search_tool_configs
            {where}
            ORDER BY updated_at DESC, created_at DESC, name
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def set_enabled(self, config_id: str, *, enabled: bool) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE search_tool_configs SET enabled = ?, updated_at = ? WHERE id = ?",
            (int(enabled), utc_now(), config_id),
        )
        return self.require(config_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["enabled"] = bool(data["enabled"])
        data["auto_allow_in_project"] = bool(data["auto_allow_in_project"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class SearchRunRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        project_id: str | None,
        conversation_id: str | None,
        provider_config_id: str | None,
        query_text: str,
        raw_results: list[dict[str, Any]] | None,
        evidence_pack: dict[str, Any],
        summary_text: str,
        conflicts: list[str] | None = None,
        missing_info: list[str] | None = None,
        requires_confirmation: bool = True,
        requested_by: str = "user",
        metadata: dict[str, Any] | None = None,
        execution_mode: str = "legacy_untrusted",
        provider_name: str = "manual",
        capability_invocation_id: str | None = None,
        capability_context_result_id: str | None = None,
        provider_request_hash: str | None = None,
        provider_response_hash: str | None = None,
        provider_started_at: str | None = None,
        provider_finished_at: str | None = None,
        initial_status: str = "pending_confirmation",
    ) -> dict[str, Any]:
        ensure_json_serializable(raw_results or [])
        ensure_json_serializable(evidence_pack)
        ensure_json_serializable(conflicts or [])
        ensure_json_serializable(missing_info or [])
        ensure_json_serializable(metadata or {})
        if execution_mode not in {"legacy_untrusted", "trusted_provider"}:
            raise ValueError("invalid search execution mode")
        if initial_status not in {"pending_confirmation", "succeeded", "failed", "rejected"}:
            raise ValueError("invalid search run status")
        run_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO search_runs(
                id, project_id, conversation_id, provider_config_id, query_text, requested_by, status,
                requires_confirmation, confirmed_by_user, raw_results_json, evidence_pack_json, summary_text,
                conflicts_json, missing_info_json, source_count, confirmed_at, finished_at, created_at, updated_at, metadata_json,
                execution_mode, provider_name, capability_invocation_id, capability_context_result_id,
                provider_request_hash, provider_response_hash, provider_started_at, provider_finished_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                project_id,
                conversation_id,
                provider_config_id,
                query_text.strip(),
                requested_by,
                initial_status,
                int(requires_confirmation),
                to_json_text(raw_results or []),
                to_json_text(evidence_pack),
                summary_text,
                to_json_text(conflicts or []),
                to_json_text(missing_info or []),
                int(evidence_pack.get("source_count") or 0),
                now,
                now,
                to_json_text(metadata or {}),
                execution_mode,
                provider_name,
                capability_invocation_id,
                capability_context_result_id,
                provider_request_hash,
                provider_response_hash,
                provider_started_at,
                provider_finished_at,
            ),
        )
        return self.require(run_id)

    def get(self, run_id: str) -> dict[str, Any] | None:
        row = self._connection.execute("SELECT * FROM search_runs WHERE id = ?", (run_id,)).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def require(self, run_id: str) -> dict[str, Any]:
        item = self.get(run_id)
        if item is None:
            raise KeyError(run_id)
        return item

    def list(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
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
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"""
            SELECT * FROM search_runs
            {where}
            ORDER BY updated_at DESC, created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, max(1, min(limit, 500)), max(0, offset)],
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]


    def set_receipt_links(
        self,
        run_id: str,
        *,
        capability_invocation_id: str | None = None,
        capability_context_result_id: str | None = None,
    ) -> dict[str, Any]:
        self._connection.execute(
            """
            UPDATE search_runs
            SET capability_invocation_id = COALESCE(?, capability_invocation_id),
                capability_context_result_id = COALESCE(?, capability_context_result_id),
                updated_at = ?
            WHERE id = ?
            """,
            (capability_invocation_id, capability_context_result_id, utc_now(), run_id),
        )
        return self.require(run_id)

    def confirm(self, run_id: str, *, status: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE search_runs
            SET status = ?, confirmed_by_user = 1, confirmed_at = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, now, now, now, run_id),
        )
        return self.require(run_id)

    def reject(self, run_id: str, *, reason: str = "") -> dict[str, Any]:
        now = utc_now()
        current = self.require(run_id)
        metadata = dict(current.get("metadata") or {})
        metadata["rejection_reason"] = reason or "Rejected by user."
        ensure_json_serializable(metadata)
        self._connection.execute(
            """
            UPDATE search_runs
            SET status = 'rejected', metadata_json = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (to_json_text(metadata), now, now, run_id),
        )
        return self.require(run_id)

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["requires_confirmation"] = bool(data["requires_confirmation"])
        data["confirmed_by_user"] = bool(data["confirmed_by_user"])
        data["raw_results"] = from_json_text(data.pop("raw_results_json"))
        data["evidence_pack"] = from_json_text(data.pop("evidence_pack_json"))
        data["conflicts"] = from_json_text(data.pop("conflicts_json"))
        data["missing_info"] = from_json_text(data.pop("missing_info_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data


class SearchEvidenceItemRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(
        self,
        *,
        search_run_id: str,
        rank: int,
        title: str,
        url: str = "",
        source_name: str = "",
        snippet: str = "",
        published_at: str | None = None,
        credibility_label: str = "unverified",
        used_in_answer: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        item_id = new_id()
        self._connection.execute(
            """
            INSERT INTO search_evidence_items(
                id, search_run_id, rank, title, url, source_name, snippet, published_at,
                credibility_label, used_in_answer, created_at, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                search_run_id,
                rank,
                title,
                url,
                source_name,
                snippet,
                published_at,
                credibility_label,
                int(used_in_answer),
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require(item_id)

    def require(self, item_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM search_evidence_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return self._row_to_dict(row)

    def list_by_run(self, search_run_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM search_evidence_items
            WHERE search_run_id = ?
            ORDER BY rank, id
            """,
            (search_run_id,),
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["used_in_answer"] = bool(data["used_in_answer"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
