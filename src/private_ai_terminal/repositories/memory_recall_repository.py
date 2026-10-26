"""Persistence for V42 MEM-01 recall/debug and future hooks."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable


class MemoryRecallRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def get_active_config(self) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM memory_recall_configs WHERE is_active = 1 ORDER BY activated_at DESC LIMIT 1"
        ).fetchone()
        if row is None:
            raise KeyError("active_memory_recall_config")
        return self._config_row(row)

    def create_config(
        self,
        *,
        version_label: str,
        weights: dict[str, float],
        decay_rate: float = 0.02,
        fading_threshold: float = 1.0,
        archive_threshold: float = 0.0,
        activate: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(weights)
        ensure_json_serializable(metadata or {})
        now = utc_now()
        if activate:
            self._connection.execute("UPDATE memory_recall_configs SET is_active = 0")
        config_id = new_id()
        self._connection.execute(
            """
            INSERT INTO memory_recall_configs(
                id, version_label, weights_json, decay_rate, fading_threshold,
                archive_threshold, is_active, created_at, activated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                config_id,
                version_label.strip(),
                to_json_text(weights),
                float(decay_rate),
                float(fading_threshold),
                float(archive_threshold),
                int(activate),
                now,
                now if activate else None,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_config(config_id)

    def require_config(self, config_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM memory_recall_configs WHERE id = ?", (config_id,)).fetchone()
        if row is None:
            raise KeyError(config_id)
        return self._config_row(row)

    def create_run(
        self,
        *,
        request_id: str | None,
        model_instance: dict[str, Any],
        space_id: str | None,
        object_id: str | None,
        memory_mode: int,
        query_text: str,
        query_hash: str,
        config: dict[str, Any],
        embedding_used: bool,
        degraded: bool,
        degradation_reasons: list[str],
        denied_counts: dict[str, int],
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(degradation_reasons)
        ensure_json_serializable(denied_counts)
        ensure_json_serializable(metadata or {})
        run_id = new_id()
        self._connection.execute(
            """
            INSERT INTO memory_recall_runs(
                id, request_id, model_instance_id, system_identity_type, core_ai_binding,
                runtime_role, space_id, object_id, memory_mode, query_text, query_hash,
                config_id, config_version, embedding_used, degraded,
                degradation_reasons_json, denied_counts_json, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request_id,
                str(model_instance["id"]),
                str(model_instance.get("system_identity_type") or "none"),
                model_instance.get("core_ai_binding"),
                str(model_instance.get("runtime_role") or "none"),
                space_id,
                object_id,
                int(memory_mode),
                query_text,
                query_hash,
                str(config["id"]),
                str(config["version_label"]),
                int(embedding_used),
                int(degraded),
                to_json_text(degradation_reasons),
                to_json_text(denied_counts),
                utc_now(),
                to_json_text(metadata or {}),
            ),
        )
        return self.require_run(run_id)

    def add_candidate(
        self,
        *,
        recall_run_id: str,
        memory_card_id: str | None,
        memory_card_version: int | None,
        source_layer: str,
        title_snapshot: str,
        summary_snapshot: str,
        tags: list[str],
        permission_result: str,
        recall_channels: list[str],
        scoring_breakdown: dict[str, Any],
        final_score: float,
        rank_number: int | None,
        delivery_granularity: str,
        sent: bool,
        not_sent_reason: str,
        source_snapshot: dict[str, Any],
        used_degradation_chain: bool,
    ) -> dict[str, Any]:
        ensure_json_serializable(tags)
        ensure_json_serializable(recall_channels)
        ensure_json_serializable(scoring_breakdown)
        ensure_json_serializable(source_snapshot)
        candidate_id = new_id()
        self._connection.execute(
            """
            INSERT INTO memory_recall_candidates(
                id, recall_run_id, memory_card_id, memory_card_version, source_layer,
                title_snapshot, summary_snapshot, tags_json, permission_result,
                recall_channels_json, scoring_breakdown_json, final_score, rank_number,
                delivery_granularity, sent, not_sent_reason, source_snapshot_json,
                used_degradation_chain, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                candidate_id,
                recall_run_id,
                memory_card_id,
                memory_card_version,
                source_layer,
                title_snapshot,
                summary_snapshot,
                to_json_text(tags),
                permission_result,
                to_json_text(recall_channels),
                to_json_text(scoring_breakdown),
                float(final_score),
                rank_number,
                delivery_granularity,
                int(sent),
                not_sent_reason,
                to_json_text(source_snapshot),
                int(used_degradation_chain),
                utc_now(),
            ),
        )
        return self.require_candidate(candidate_id)

    def require_candidate(self, candidate_id: str) -> dict[str, Any]:
        row = self._connection.execute(
            "SELECT * FROM memory_recall_candidates WHERE id = ?",
            (candidate_id,),
        ).fetchone()
        if row is None:
            raise KeyError(candidate_id)
        return self._candidate_row(row)

    def finalize_run(self, run_id: str, *, candidate_count: int, sent_count: int, context_build_record_id: str | None = None) -> dict[str, Any]:
        self._connection.execute(
            """
            UPDATE memory_recall_runs
            SET candidate_count = ?, sent_count = ?,
                context_build_record_id = COALESCE(?, context_build_record_id)
            WHERE id = ?
            """,
            (int(candidate_count), int(sent_count), context_build_record_id, run_id),
        )
        return self.require_run(run_id)

    def bind_context(
        self,
        run_id: str,
        context_build_record_id: str,
        *,
        included_memory_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if included_memory_ids is not None:
            allowed = {str(item) for item in included_memory_ids}
            rows = self._connection.execute(
                "SELECT id, memory_card_id, sent, not_sent_reason FROM memory_recall_candidates WHERE recall_run_id = ?",
                (run_id,),
            ).fetchall()
            for row in rows:
                memory_id = str(row["memory_card_id"] or "")
                if memory_id in allowed:
                    self._connection.execute(
                        "UPDATE memory_recall_candidates SET sent=1, not_sent_reason='', scoring_breakdown_json=json_set(scoring_breakdown_json, '$.not_sent_reason', '') WHERE id=?",
                        (str(row["id"]),),
                    )
                elif bool(row["sent"]):
                    self._connection.execute(
                        "UPDATE memory_recall_candidates SET sent=0, not_sent_reason='context_budget', scoring_breakdown_json=json_set(scoring_breakdown_json, '$.not_sent_reason', 'context_budget') WHERE id=?",
                        (str(row["id"]),),
                    )
        sent_count = int(
            self._connection.execute(
                "SELECT COUNT(*) FROM memory_recall_candidates WHERE recall_run_id=? AND sent=1",
                (run_id,),
            ).fetchone()[0]
        )
        self._connection.execute(
            "UPDATE memory_recall_runs SET context_build_record_id = ?, sent_count=? WHERE id = ?",
            (context_build_record_id, sent_count, run_id),
        )
        return self.require_run(run_id)

    def require_run(self, run_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM memory_recall_runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return self._run_row(row)

    def list_candidates(self, run_id: str) -> list[dict[str, Any]]:
        rows = self._connection.execute(
            """
            SELECT * FROM memory_recall_candidates
            WHERE recall_run_id = ?
            ORDER BY CASE WHEN rank_number IS NULL THEN 1 ELSE 0 END,
                     rank_number ASC, final_score DESC, created_at ASC
            """,
            (run_id,),
        ).fetchall()
        return [self._candidate_row(row) for row in rows]

    def create_future_hook(
        self,
        *,
        owner_type: str,
        owner_id: str,
        core_ai_binding: str | None,
        title: str,
        description: str,
        trigger_type: str,
        trigger_at: str | None,
        recurrence_rule: str,
        source_type: str | None,
        source_id: str | None,
        source_snapshot: dict[str, Any],
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        ensure_json_serializable(source_snapshot)
        ensure_json_serializable(metadata)
        hook_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO future_hooks(
                id, owner_type, owner_id, core_ai_binding, title, description,
                trigger_type, trigger_at, recurrence_rule, status, source_type,
                source_id, source_snapshot_json, created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'candidate', ?, ?, ?, ?, ?, ?)
            """,
            (
                hook_id,
                owner_type,
                owner_id,
                core_ai_binding,
                title.strip(),
                description.strip(),
                trigger_type,
                trigger_at,
                recurrence_rule,
                source_type,
                source_id,
                to_json_text(source_snapshot),
                now,
                now,
                to_json_text(metadata),
            ),
        )
        return self.require_future_hook(hook_id)

    def require_future_hook(self, hook_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM future_hooks WHERE id = ?", (hook_id,)).fetchone()
        if row is None:
            raise KeyError(hook_id)
        return self._future_hook_row(row)

    def list_future_hooks(
        self,
        *,
        owner_type: str | None = None,
        owner_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_type is not None:
            clauses.append("owner_type = ?")
            params.append(owner_type)
        if owner_id is not None:
            clauses.append("owner_id = ?")
            params.append(owner_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"SELECT * FROM future_hooks {where} ORDER BY COALESCE(trigger_at, updated_at), updated_at DESC LIMIT ?",
            [*params, max(1, min(limit, 500))],
        ).fetchall()
        return [self._future_hook_row(row) for row in rows]

    def set_future_hook_status(self, hook_id: str, *, status: str, last_candidate_at: str | None = None) -> dict[str, Any]:
        self._connection.execute(
            "UPDATE future_hooks SET status = ?, last_candidate_at = COALESCE(?, last_candidate_at), updated_at = ? WHERE id = ?",
            (status, last_candidate_at, utc_now(), hook_id),
        )
        return self.require_future_hook(hook_id)

    @staticmethod
    def _config_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["weights"] = from_json_text(data.pop("weights_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["is_active"] = bool(data["is_active"])
        return data

    @staticmethod
    def _run_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["degradation_reasons"] = from_json_text(data.pop("degradation_reasons_json"))
        data["denied_counts"] = from_json_text(data.pop("denied_counts_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        data["embedding_used"] = bool(data["embedding_used"])
        data["degraded"] = bool(data["degraded"])
        return data

    @staticmethod
    def _candidate_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["tags"] = from_json_text(data.pop("tags_json"))
        data["recall_channels"] = from_json_text(data.pop("recall_channels_json"))
        data["scoring_breakdown"] = from_json_text(data.pop("scoring_breakdown_json"))
        data["source_snapshot"] = from_json_text(data.pop("source_snapshot_json"))
        data["sent"] = bool(data["sent"])
        data["used_degradation_chain"] = bool(data["used_degradation_chain"])
        data["rank"] = data.pop("rank_number")
        return data

    @staticmethod
    def _future_hook_row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["source_snapshot"] = from_json_text(data.pop("source_snapshot_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
