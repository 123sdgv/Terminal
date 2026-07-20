"""M30 minimal v3.11 alive memory service.

This service intentionally keeps all v3.11 artifacts explainable and bounded:
state digests and corridor notes are derived context, not formal facts; edges do
not grant read authorization; activations record usage without changing truth.
"""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.repositories.alive_memory_repository import (
    ACTIVATION_TYPES,
    CORE_AI_BINDINGS,
    CORRIDOR_NOTE_TYPES,
    DIGEST_OWNER_TYPES,
    DIGEST_STATUSES,
    DIGEST_TYPES,
    EDGE_TYPES,
    SENT_GRANULARITIES,
)


class AliveMemoryService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            counts = uow.alive_memory.counts()
            recent_digests = uow.alive_memory.list_state_digests(status="active", limit=10)
            recent_corridor_notes = uow.alive_memory.list_corridor_notes(status="active", limit=10)
            recent_edges = uow.alive_memory.list_edges(limit=10)
            uow.commit()
        return {
            "module": "M30",
            "status": "implemented_minimal",
            "counts": counts,
            "recent_state_digests": recent_digests,
            "recent_corridor_notes": recent_corridor_notes,
            "recent_memory_edges": recent_edges,
            "boundaries": {
                "derived_is_not_fact": True,
                "edges_grant_permissions": False,
                "corridor_notes_are_core_private": True,
                "dream_generation": "blocked_in_m30",
                "autonomous_wake": "blocked_in_m30",
            },
        }

    def update_memory_signal(
        self,
        *,
        memory_card_id: str,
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
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if signal_importance is not None and not 0 <= signal_importance <= 10:
            raise AppError("PTA-M30-SIGNAL-1000", "signal_importance must be between 0 and 10.", 400)
        if memory_life_state is not None and memory_life_state not in {"candidate", "active", "fading", "archived", "deprecated", "conflicted", "protected"}:
            raise AppError("PTA-M30-SIGNAL-1001", "Invalid memory life state.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            assert uow.logs is not None
            before = uow.alive_memory.require_memory_card(memory_card_id)
            after = uow.alive_memory.update_memory_signal(
                memory_card_id,
                signal_importance=signal_importance,
                signal_valence=signal_valence,
                signal_arousal=signal_arousal,
                signal_emotion_tags=signal_emotion_tags,
                decay_score=decay_score,
                memory_life_state=memory_life_state,
                protected_flag=protected_flag,
                dont_surface=dont_surface,
                anchor_flag=anchor_flag,
                why_remembered=why_remembered,
                derived_from=derived_from,
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="alive_memory.signal.update",
                actor_type="user",
                target_type="memory_cards",
                target_id=memory_card_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
                metadata={"formal_fact_promotion": False},
            )
            uow.commit()
        return {"memory_card": after}

    def create_memory_edge(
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
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if edge_type not in EDGE_TYPES:
            raise AppError("PTA-M30-EDGE-1000", "Invalid memory edge type.", 400)
        if source_memory_id == target_memory_id:
            raise AppError("PTA-M30-EDGE-1001", "A memory edge cannot point to itself.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            assert uow.logs is not None
            source = uow.alive_memory.require_memory_card(source_memory_id)
            target = uow.alive_memory.require_memory_card(target_memory_id)
            edge = uow.alive_memory.create_edge(
                source_memory_id=source_memory_id,
                target_memory_id=target_memory_id,
                edge_type=edge_type,
                weight=weight,
                source_layer=source_layer,
                target_layer=target_layer,
                created_by=created_by,
                created_reason=created_reason,
                metadata={**(metadata or {}), "permission_grant": False},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="alive_memory.edge.create",
                actor_type="user",
                target_type="memory_edges",
                target_id=str(edge["id"]),
                risk_level="green",
                after={"edge": edge, "source_title": source.get("title"), "target_title": target.get("title")},
                request_id=request_id,
                metadata={"edges_grant_permissions": False},
            )
            uow.commit()
        return {"memory_edge": edge}

    def list_memory_edges(self, *, memory_id: str | None = None) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            edges = uow.alive_memory.list_edges(memory_id=memory_id)
            uow.commit()
        return edges

    def reinforce_memory_edge(self, *, edge_id: str, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            assert uow.logs is not None
            before = uow.alive_memory.require_edge(edge_id)
            after = uow.alive_memory.reinforce_edge(edge_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="alive_memory.edge.reinforce",
                actor_type="user",
                target_type="memory_edges",
                target_id=edge_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"memory_edge": after}

    def log_memory_activation(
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
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if activation_type not in ACTIVATION_TYPES:
            raise AppError("PTA-M30-ACTIVATION-1000", "Invalid activation type.", 400)
        if sent_granularity not in SENT_GRANULARITIES:
            raise AppError("PTA-M30-ACTIVATION-1001", "Invalid sent granularity.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            assert uow.logs is not None
            uow.alive_memory.require_memory_card(memory_id)
            log = uow.alive_memory.log_activation(
                memory_id=memory_id,
                activation_type=activation_type,
                sent_granularity=sent_granularity,
                recall_reason={**(recall_reason or {}), "activation_is_truth_signal": False},
                conversation_id=conversation_id,
                message_id=message_id,
                context_build_record_id=context_build_record_id,
                model_instance_id=model_instance_id,
                core_ai_binding=core_ai_binding,
                space_id=space_id,
                object_id=object_id,
            )
            uow.logs.insert(
                log_type="memory_access_log",
                action_type="alive_memory.activation.log",
                actor_type="system",
                target_type="memory_activation_logs",
                target_id=str(log["id"]),
                risk_level="green",
                after=log,
                request_id=request_id,
                metadata={"activation_is_truth_signal": False},
            )
            uow.commit()
        return {"memory_activation_log": log}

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
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if digest_type not in DIGEST_TYPES:
            raise AppError("PTA-M30-DIGEST-1000", "Invalid digest type.", 400)
        if owner_type not in DIGEST_OWNER_TYPES:
            raise AppError("PTA-M30-DIGEST-1001", "Invalid digest owner type.", 400)
        if status not in DIGEST_STATUSES:
            raise AppError("PTA-M30-DIGEST-1002", "Invalid digest status.", 400)
        if core_ai_binding is not None and core_ai_binding not in CORE_AI_BINDINGS:
            raise AppError("PTA-M30-DIGEST-1003", "Invalid core_ai_binding.", 400)
        if not title.strip() or not content_text.strip():
            raise AppError("PTA-M30-DIGEST-1004", "State digest title and content are required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            assert uow.logs is not None
            digest = uow.alive_memory.create_state_digest(
                digest_type=digest_type,
                owner_type=owner_type,
                owner_id=owner_id,
                core_ai_binding=core_ai_binding,
                title=title,
                content_text=content_text,
                source_snapshot=source_snapshot or {},
                generated_by_model_instance_id=generated_by_model_instance_id,
                status=status,
                stale_after=stale_after,
                metadata={**(metadata or {}), "derived_not_fact": True},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="alive_memory.state_digest.create",
                actor_type="user",
                target_type="state_digests",
                target_id=str(digest["id"]),
                risk_level="yellow" if status == "active" else "green",
                after=digest,
                request_id=request_id,
                metadata={"derived_not_fact": True},
            )
            uow.commit()
        return {"state_digest": digest}

    def list_state_digests(
        self,
        *,
        digest_type: str | None = None,
        owner_type: str | None = None,
        owner_id: str | None = None,
        core_ai_binding: str | None = None,
        status: str | None = "active",
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            digests = uow.alive_memory.list_state_digests(
                digest_type=digest_type,
                owner_type=owner_type,
                owner_id=owner_id,
                core_ai_binding=core_ai_binding,
                status=status,
            )
            uow.commit()
        return digests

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
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if core_ai_binding not in CORE_AI_BINDINGS:
            raise AppError("PTA-M30-CORRIDOR-1000", "Invalid core_ai_binding.", 400)
        if note_type not in CORRIDOR_NOTE_TYPES:
            raise AppError("PTA-M30-CORRIDOR-1001", "Invalid corridor note type.", 400)
        if not 0 <= importance <= 10:
            raise AppError("PTA-M30-CORRIDOR-1002", "importance must be between 0 and 10.", 400)
        if not note_text.strip():
            raise AppError("PTA-M30-CORRIDOR-1003", "note_text is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            assert uow.logs is not None
            note = uow.alive_memory.create_corridor_note(
                core_ai_binding=core_ai_binding,
                note_text=note_text,
                note_type=note_type,
                importance=importance,
                source_conversation_id=source_conversation_id,
                source_message_id=source_message_id,
                valence=valence,
                arousal=arousal,
                metadata={**(metadata or {}), "core_private": True},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="alive_memory.corridor_note.create",
                actor_type="user",
                target_type="corridor_notes",
                target_id=str(note["id"]),
                risk_level="yellow",
                after=note,
                request_id=request_id,
                metadata={"core_private": True},
            )
            uow.commit()
        return {"corridor_note": note}

    def list_corridor_notes(self, *, core_ai_binding: str | None = None, status: str | None = "active") -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            notes = uow.alive_memory.list_corridor_notes(core_ai_binding=core_ai_binding, status=status)
            uow.commit()
        return notes
