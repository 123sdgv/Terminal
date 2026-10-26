"""Repositories for M30 minimal v3.11 alive memory primitives."""

from __future__ import annotations

import sqlite3
from typing import Any

from private_ai_terminal.db.common import from_json_text, new_id, to_json_text, utc_now
from private_ai_terminal.repositories.base import ensure_json_serializable

EDGE_TYPES = {"semantic", "emotional", "temporal", "manual", "same_source", "contradiction", "derived_from", "reference_bridge"}
ACTIVATION_TYPES = {
    "sent_to_context",
    "shown_as_candidate",
    "user_expanded",
    "manual_selected",
    "associated_on_write",
    "digest_source",
    "future_hook_triggered",
}
SENT_GRANULARITIES = {"title", "summary", "excerpt", "full_summary", "full"}
DIGEST_TYPES = {"core_ai_state", "space_state", "object_state", "timeline_daily", "timeline_weekly", "timeline_monthly", "project_phase"}
DIGEST_OWNER_TYPES = {"core_ai", "space", "object", "project", "conversation", "global"}
DIGEST_STATUSES = {"active", "stale", "archived", "superseded", "candidate"}
CORRIDOR_NOTE_TYPES = {"handoff", "reminder", "state", "debug", "anchor"}
CORE_AI_BINDINGS = {"gemini", "gpt", "claude", "grok"}


class AliveMemoryRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def update_memory_signal(
        self,
        memory_card_id: str,
        *,
        signal_importance: int | None = None,
        signal_valence: float | None = None,
        signal_arousal: float | None = None,
        signal_emotion_tags: list[str] | None = None,
        decay_score: float | None = None,
        memory_life_state: str | None = None,
        protected_flag: bool | None = None,
        dont_surface: bool | None = None,
        anchor_flag: bool | None = None,
        why_remembered: str | None = None,
        derived_from: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if signal_emotion_tags is not None:
            ensure_json_serializable(signal_emotion_tags)
        if derived_from is not None:
            ensure_json_serializable(derived_from)
        updates: list[str] = []
        params: list[Any] = []
        for column, value in [
            ("signal_importance", signal_importance),
            ("signal_valence", signal_valence),
            ("signal_arousal", signal_arousal),
            ("decay_score", decay_score),
            ("memory_life_state", memory_life_state),
            ("why_remembered", why_remembered),
        ]:
            if value is not None:
                updates.append(f"{column} = ?")
                params.append(value)
        if signal_emotion_tags is not None:
            updates.append("signal_emotion_tags_json = ?")
            params.append(to_json_text(signal_emotion_tags))
        if protected_flag is not None:
            updates.append("protected_flag = ?")
            params.append(int(protected_flag))
        if dont_surface is not None:
            updates.append("dont_surface = ?")
            params.append(int(dont_surface))
        if anchor_flag is not None:
            updates.append("anchor_flag = ?")
            params.append(int(anchor_flag))
        if derived_from is not None:
            updates.append("derived_from_json = ?")
            params.append(to_json_text(derived_from))
        if not updates:
            return self.require_memory_card(memory_card_id)
        updates.append("updated_at = ?")
        params.append(utc_now())
        params.append(memory_card_id)
        self._connection.execute(f"UPDATE memory_cards SET {', '.join(updates)} WHERE id = ?", params)
        return self.require_memory_card(memory_card_id)

    def require_memory_card(self, memory_card_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM memory_cards WHERE id = ?", (memory_card_id,)).fetchone()
        if row is None:
            raise KeyError(memory_card_id)
        return self._memory_card_row(row)

    def create_edge(
        self,
        *,
        source_memory_id: str,
        target_memory_id: str,
        edge_type: str,
        weight: float = 1.0,
        source_layer: str,
        target_layer: str,
        created_by: str = "system",
        created_reason: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        edge_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO memory_edges(
                id, source_memory_id, target_memory_id, edge_type, weight, source_layer,
                target_layer, created_by, created_reason, metadata_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                edge_id,
                source_memory_id,
                target_memory_id,
                edge_type,
                weight,
                source_layer,
                target_layer,
                created_by,
                created_reason,
                to_json_text(metadata or {}),
                now,
                now,
            ),
        )
        return self.require_edge(edge_id)

    def require_edge(self, edge_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM memory_edges WHERE id = ?", (edge_id,)).fetchone()
        if row is None:
            raise KeyError(edge_id)
        return self._edge_row(row)

    def list_edges(self, *, memory_id: str | None = None, is_active: bool | None = True, limit: int = 100) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if memory_id is not None:
            clauses.append("(source_memory_id = ? OR target_memory_id = ?)")
            params.extend([memory_id, memory_id])
        if is_active is not None:
            clauses.append("is_active = ?")
            params.append(int(is_active))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"SELECT * FROM memory_edges {where} ORDER BY weight DESC, updated_at DESC LIMIT ?",
            [*params, max(1, min(limit, 500))],
        ).fetchall()
        return [self._edge_row(row) for row in rows]

    def reinforce_edge(self, edge_id: str, *, increment: float = 1.0) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            """
            UPDATE memory_edges
            SET weight = weight + ?, reinforcement_count = reinforcement_count + 1,
                last_reinforced_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (max(0.0, increment), now, now, edge_id),
        )
        return self.require_edge(edge_id)

    def log_activation(
        self,
        *,
        memory_id: str,
        activation_type: str,
        sent_granularity: str = "summary",
        recall_reason: dict[str, Any] | None = None,
        conversation_id: str | None = None,
        message_id: str | None = None,
        context_build_record_id: str | None = None,
        model_instance_id: str | None = None,
        core_ai_binding: str | None = None,
        space_id: str | None = None,
        object_id: str | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(recall_reason or {})
        log_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO memory_activation_logs(
                id, memory_id, conversation_id, message_id, context_build_record_id,
                model_instance_id, core_ai_binding, space_id, object_id, activation_type,
                sent_granularity, recall_reason_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log_id,
                memory_id,
                conversation_id,
                message_id,
                context_build_record_id,
                model_instance_id,
                core_ai_binding,
                space_id,
                object_id,
                activation_type,
                sent_granularity,
                to_json_text(recall_reason or {}),
                now,
            ),
        )
        self._connection.execute(
            "UPDATE memory_cards SET activation_count = activation_count + 1, last_activated_at = ?, updated_at = ? WHERE id = ?",
            (now, now, memory_id),
        )
        return self.require_activation_log(log_id)

    def require_activation_log(self, log_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM memory_activation_logs WHERE id = ?", (log_id,)).fetchone()
        if row is None:
            raise KeyError(log_id)
        return self._activation_row(row)

    def list_activation_logs(self, *, memory_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if memory_id is not None:
            clauses.append("memory_id = ?")
            params.append(memory_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"SELECT * FROM memory_activation_logs {where} ORDER BY created_at DESC LIMIT ?",
            [*params, max(1, min(limit, 500))],
        ).fetchall()
        return [self._activation_row(row) for row in rows]

    def create_state_digest(
        self,
        *,
        digest_type: str,
        owner_type: str,
        owner_id: str,
        title: str,
        content_text: str,
        core_ai_binding: str | None = None,
        source_snapshot: dict[str, Any] | None = None,
        generated_by_model_instance_id: str | None = None,
        status: str = "active",
        stale_after: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(source_snapshot or {})
        ensure_json_serializable(metadata or {})
        digest_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO state_digests(
                id, digest_type, owner_type, owner_id, core_ai_binding, title, content_text,
                source_snapshot_json, generated_by_model_instance_id, status, stale_after,
                created_at, updated_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                digest_id,
                digest_type,
                owner_type,
                owner_id,
                core_ai_binding,
                title.strip(),
                content_text.strip(),
                to_json_text(source_snapshot or {}),
                generated_by_model_instance_id,
                status,
                stale_after,
                now,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_state_digest(digest_id)

    def require_state_digest(self, digest_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM state_digests WHERE id = ?", (digest_id,)).fetchone()
        if row is None:
            raise KeyError(digest_id)
        return self._digest_row(row)

    def update_state_digest(
        self,
        digest_id: str,
        *,
        title: str | None = None,
        content_text: str | None = None,
        source_snapshot: dict[str, Any] | None = None,
        status: str | None = None,
        stale_after: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        assignments = ["updated_at = ?"]
        params: list[Any] = [utc_now()]
        for column, value in [("title", title), ("content_text", content_text), ("status", status), ("stale_after", stale_after)]:
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value.strip() if isinstance(value, str) and column in {"title", "content_text"} else value)
        if source_snapshot is not None:
            ensure_json_serializable(source_snapshot)
            assignments.append("source_snapshot_json = ?")
            params.append(to_json_text(source_snapshot))
        if metadata is not None:
            ensure_json_serializable(metadata)
            assignments.append("metadata_json = ?")
            params.append(to_json_text(metadata))
        params.append(digest_id)
        self._connection.execute(f"UPDATE state_digests SET {', '.join(assignments)} WHERE id = ?", params)
        return self.require_state_digest(digest_id)

    def list_state_digests(
        self,
        *,
        digest_type: str | None = None,
        owner_type: str | None = None,
        owner_id: str | None = None,
        core_ai_binding: str | None = None,
        status: str | None = "active",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if digest_type is not None:
            clauses.append("digest_type = ?")
            params.append(digest_type)
        if owner_type is not None:
            clauses.append("owner_type = ?")
            params.append(owner_type)
        if owner_id is not None:
            clauses.append("owner_id = ?")
            params.append(owner_id)
        if core_ai_binding is not None:
            clauses.append("core_ai_binding = ?")
            params.append(core_ai_binding)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"SELECT * FROM state_digests {where} ORDER BY updated_at DESC, created_at DESC LIMIT ?",
            [*params, max(1, min(limit, 500))],
        ).fetchall()
        return [self._digest_row(row) for row in rows]

    def create_corridor_note(
        self,
        *,
        core_ai_binding: str,
        note_text: str,
        note_type: str = "handoff",
        importance: int = 3,
        source_conversation_id: str | None = None,
        source_message_id: str | None = None,
        valence: float | None = None,
        arousal: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ensure_json_serializable(metadata or {})
        note_id = new_id()
        now = utc_now()
        self._connection.execute(
            """
            INSERT INTO corridor_notes(
                id, core_ai_binding, source_conversation_id, source_message_id, note_text,
                note_type, importance, valence, arousal, created_at, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                note_id,
                core_ai_binding,
                source_conversation_id,
                source_message_id,
                note_text.strip(),
                note_type,
                importance,
                valence,
                arousal,
                now,
                to_json_text(metadata or {}),
            ),
        )
        return self.require_corridor_note(note_id)

    def require_corridor_note(self, note_id: str) -> dict[str, Any]:
        row = self._connection.execute("SELECT * FROM corridor_notes WHERE id = ?", (note_id,)).fetchone()
        if row is None:
            raise KeyError(note_id)
        return self._corridor_row(row)

    def list_corridor_notes(
        self,
        *,
        core_ai_binding: str | None = None,
        status: str | None = "active",
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if core_ai_binding is not None:
            clauses.append("core_ai_binding = ?")
            params.append(core_ai_binding)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._connection.execute(
            f"SELECT * FROM corridor_notes {where} ORDER BY importance DESC, created_at DESC LIMIT ?",
            [*params, max(1, min(limit, 500))],
        ).fetchall()
        return [self._corridor_row(row) for row in rows]

    def archive_corridor_note(self, note_id: str) -> dict[str, Any]:
        now = utc_now()
        self._connection.execute(
            "UPDATE corridor_notes SET status = 'archived', archived_at = ? WHERE id = ?",
            (now, note_id),
        )
        return self.require_corridor_note(note_id)

    def counts(self) -> dict[str, int]:
        return {
            "memory_edges": int(self._connection.execute("SELECT COUNT(*) FROM memory_edges").fetchone()[0]),
            "memory_activation_logs": int(self._connection.execute("SELECT COUNT(*) FROM memory_activation_logs").fetchone()[0]),
            "state_digests": int(self._connection.execute("SELECT COUNT(*) FROM state_digests").fetchone()[0]),
            "corridor_notes": int(self._connection.execute("SELECT COUNT(*) FROM corridor_notes").fetchone()[0]),
            "active_corridor_notes": int(self._connection.execute("SELECT COUNT(*) FROM corridor_notes WHERE status = 'active'").fetchone()[0]),
            "active_state_digests": int(self._connection.execute("SELECT COUNT(*) FROM state_digests WHERE status = 'active'").fetchone()[0]),
        }

    def _memory_card_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        for key, target in [
            ("tags_json", "tags"),
            ("metadata_json", "metadata"),
            ("signal_emotion_tags_json", "signal_emotion_tags"),
            ("derived_from_json", "derived_from"),
        ]:
            if key in data:
                data[target] = from_json_text(data.pop(key))
        for key in ["protected_flag", "dont_surface", "anchor_flag"]:
            if key in data:
                data[key] = bool(data[key])
        return data

    def _edge_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["is_active"] = bool(data["is_active"])
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

    def _activation_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["recall_reason"] = from_json_text(data.pop("recall_reason_json"))
        return data

    def _digest_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["source_snapshot"] = from_json_text(data.pop("source_snapshot_json"))
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data

    def _corridor_row(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metadata"] = from_json_text(data.pop("metadata_json"))
        return data
