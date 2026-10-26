"""V42 MEM-01 permission-first hybrid recall and explainability service."""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.memory_service import MemoryService

_DEFAULT_WEIGHTS = {
    "semantic_score": 0.35,
    "keyword_score": 0.15,
    "emotion_score": 0.10,
    "importance_score": 0.15,
    "activation_score": 0.10,
    "recency_score": 0.10,
    "edge_score": 0.05,
    "manual_boost": 1.0,
}
_FUTURE_HOOK_OWNER_TYPES = {"core_ai", "space", "object", "project", "conversation", "global"}
_FUTURE_HOOK_TRIGGER_TYPES = {"datetime", "date", "anniversary", "deadline", "periodic_review", "unresolved_state", "manual"}
_FUTURE_HOOK_STATUSES = {"candidate", "active", "triggered_candidate", "dismissed", "completed", "archived"}


class MemoryRecallService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def recall(
        self,
        *,
        query: str,
        model_instance_id: str,
        space_id: str | None,
        object_id: str | None,
        memory_mode: int,
        limit: int = 8,
        manual_memory_ids: list[str] | None = None,
        include_archived: bool = False,
        emotion_tags: list[str] | None = None,
        request_id: str | None = None,
        exclude_memory_ids: list[str] | None = None,
        purpose: str = "context_recall",
        include_public_core: bool = True,
    ) -> dict[str, Any]:
        if memory_mode < 0 or memory_mode > 3:
            raise AppError("PTA-MEM01-RECALL-1000", "memory_mode must be between 0 and 3.", 400)
        if limit < 1 or limit > 100:
            raise AppError("PTA-MEM01-RECALL-1001", "limit must be between 1 and 100.", 400)
        manual_ids = {str(item) for item in (manual_memory_ids or [])}
        excluded_ids = {str(item) for item in (exclude_memory_ids or [])}
        query_text = query.strip()
        terms = self._query_terms(query_text)
        requested_emotions = {str(item).strip().lower() for item in (emotion_tags or []) if str(item).strip()}

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            assert uow.memory_recall is not None
            model = uow.model_instances.get(model_instance_id)
            if model is None:
                raise AppError("PTA-MEM01-RECALL-0404", "Model instance was not found.", 404)
            self._assert_model_memory_scope(
                uow,
                model_instance=model,
                space_id=space_id,
                object_id=object_id,
            )
            config = uow.memory_recall.get_active_config()
            public_count = int(
                uow.connection.execute(
                    "SELECT COUNT(*) FROM memory_cards WHERE owner_scope='public_core' AND status='active'"
                ).fetchone()[0]
            )
            ready_embedding_count = int(
                uow.connection.execute(
                    "SELECT COUNT(*) FROM public_memory_embeddings WHERE status='ready' AND is_current=1"
                ).fetchone()[0]
            )
            uow.commit()

        local_cards: list[dict[str, Any]] = []
        if memory_mode > 0 and (space_id or object_id):
            try:
                local_cards = MemoryService(self._settings).context_cards_for_scope(
                    space_id=space_id,
                    object_id=object_id,
                    memory_mode=memory_mode,
                    limit_per_scope=200,
                )["cards"]
            except AppError:
                local_cards = []

        identity_type = str(model.get("system_identity_type") or "")
        if identity_type != "core_ai":
            if identity_type == "room_external_model":
                allowed_layers = {str(item) for item in (model.get("allowed_memory_layers") or [])}
                allowed_object_ids = {str(item) for item in (model.get("allowed_object_ids") or [])}
                object_layer_allowed = bool(
                    object_id
                    and "object_memory" in allowed_layers
                    and (
                        str(model.get("owner_scope_type") or "") == "object_scoped"
                        or str(object_id) in allowed_object_ids
                    )
                )
                local_cards = [
                    card
                    for card in local_cards
                    if (
                        self._source_layer(card) == "space_memory"
                        and "space_memory" in allowed_layers
                    )
                    or (
                        self._source_layer(card) == "object_memory"
                        and object_layer_allowed
                    )
                ]
            else:
                # Compression workers, tool models and unbound identities do not
                # receive general memory-card recall in MEM-01.
                local_cards = []

        public_allowed = include_public_core and memory_mode >= 3 and str(model.get("system_identity_type")) == "core_ai"
        public_cards: list[dict[str, Any]] = []
        if public_allowed:
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.memories is not None
                public_cards = uow.memories.list_cards(
                    owner_scope="public_core",
                    statuses=["active"],
                    include_public_core=True,
                    limit=500,
                )
                uow.commit()

        denied_counts = {"public_core_memory": 0}
        if include_public_core and memory_mode >= 3 and not public_allowed:
            denied_counts["public_core_memory"] = public_count

        cards_by_id: dict[str, dict[str, Any]] = {}
        for card in [*local_cards, *public_cards]:
            card_id = str(card["id"])
            if card_id in excluded_ids:
                continue
            cards_by_id[card_id] = card

        degradation_reasons: list[str] = []
        # Query embeddings are not generated by this stage. Ready stored vectors alone
        # must not be represented as a semantic match.
        embedding_used = False
        if query_text:
            degradation_reasons.append("embedding")
        if not requested_emotions:
            degradation_reasons.append("emotion_tags")
        degraded = bool(degradation_reasons)

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memory_recall is not None
            assert uow.alive_memory is not None
            run = uow.memory_recall.create_run(
                request_id=request_id,
                model_instance=model,
                space_id=space_id,
                object_id=object_id,
                memory_mode=memory_mode,
                query_text=query_text,
                query_hash=hashlib.sha256(query_text.encode("utf-8")).hexdigest(),
                config=config,
                embedding_used=embedding_used,
                degraded=degraded,
                degradation_reasons=degradation_reasons,
                denied_counts=denied_counts,
                metadata={
                    "purpose": purpose,
                    "permission_filter_before_scoring": True,
                    "ready_embedding_count": ready_embedding_count,
                    "no_fake_semantic_score": True,
                },
            )
            edges = uow.alive_memory.list_edges(limit=500)
            uow.commit()

        edge_weights: dict[str, float] = {}
        for edge in edges:
            edge_weights[str(edge["source_memory_id"])] = max(
                edge_weights.get(str(edge["source_memory_id"]), 0.0), float(edge.get("weight") or 0.0)
            )
            edge_weights[str(edge["target_memory_id"])] = max(
                edge_weights.get(str(edge["target_memory_id"]), 0.0), float(edge.get("weight") or 0.0)
            )

        scored: list[dict[str, Any]] = []
        for card_id, card in cards_by_id.items():
            life_state = str(card.get("memory_life_state") or "active")
            explicit = bool(query_text) or card_id in manual_ids
            if life_state == "archived" and not (include_archived and explicit):
                continue
            if bool(card.get("dont_surface")) and not explicit:
                continue
            breakdown, channels = self._score_card(
                card=card,
                query=query_text,
                terms=terms,
                requested_emotions=requested_emotions,
                edge_weight=edge_weights.get(card_id, 0.0),
                manual=card_id in manual_ids,
                config=config,
            )
            scored.append(
                {
                    "memory_card_id": card_id,
                    "memory_card_version": int(card.get("version") or 1),
                    "source_layer": self._source_layer(card),
                    "title": str(card.get("title") or ""),
                    "summary": str(card.get("summary") or ""),
                    "tags": list(card.get("tags") or []),
                    "delivery_granularity": "summary",
                    "association_reason": self._association_reason(channels, breakdown),
                    "recall_channels": channels,
                    "scoring_breakdown": breakdown,
                    "final_score": float(breakdown["final_score"]),
                    "used_degradation_chain": degraded,
                    "memory_life_state": life_state,
                    "last_activated_at": card.get("last_activated_at"),
                    "source_snapshot": {
                        "memory_card_id": card_id,
                        "version": int(card.get("version") or 1),
                        "owner_scope": card.get("owner_scope"),
                        "owner_space_id": card.get("owner_space_id"),
                        "owner_object_id": card.get("owner_object_id"),
                        "status": card.get("status"),
                        "memory_life_state": life_state,
                    },
                }
            )

        scored.sort(
            key=lambda item: (
                1 if str(item["memory_card_id"]) in manual_ids else 0,
                float(item["final_score"]),
                int(item["memory_card_version"]),
                str(item["memory_card_id"]),
            ),
            reverse=True,
        )
        for index, item in enumerate(scored, start=1):
            item["rank"] = index
            item["sent"] = index <= limit
            item["not_sent_reason"] = "" if item["sent"] else "below_limit"
            item["scoring_breakdown"]["not_sent_reason"] = item["not_sent_reason"]

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memory_recall is not None
            for item in scored:
                uow.memory_recall.add_candidate(
                    recall_run_id=str(run["id"]),
                    memory_card_id=str(item["memory_card_id"]),
                    memory_card_version=int(item["memory_card_version"]),
                    source_layer=str(item["source_layer"]),
                    title_snapshot=str(item["title"]),
                    summary_snapshot=str(item["summary"]),
                    tags=list(item["tags"]),
                    permission_result="allowed",
                    recall_channels=list(item["recall_channels"]),
                    scoring_breakdown=dict(item["scoring_breakdown"]),
                    final_score=float(item["final_score"]),
                    rank_number=int(item["rank"]),
                    delivery_granularity=str(item["delivery_granularity"]),
                    sent=bool(item["sent"]),
                    not_sent_reason=str(item["not_sent_reason"]),
                    source_snapshot=dict(item["source_snapshot"]),
                    used_degradation_chain=bool(item["used_degradation_chain"]),
                )
            uow.memory_recall.finalize_run(
                str(run["id"]), candidate_count=len(scored), sent_count=sum(1 for item in scored if item["sent"])
            )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="memory_access_log",
                action_type="memory.hybrid_recall",
                event_name="memory.hybrid_recall.completed.v1",
                actor_type="system",
                target_type="memory_recall_runs",
                target_id=str(run["id"]),
                scope_space_id=space_id,
                object_id=object_id,
                risk_level="green",
                status="success",
                request_id=request_id,
                output_data={
                    "candidate_count": len(scored),
                    "sent_count": sum(1 for item in scored if item["sent"]),
                    "config_version": config["version_label"],
                    "degraded": degraded,
                    "degradation_reasons": degradation_reasons,
                },
                metadata={"query_body_logged": False, "permission_filter_before_scoring": True},
            )
            uow.commit()

        public_results = [self._public_result(item, run_id=str(run["id"])) for item in scored if item["sent"]]
        return {
            "recall_run_id": str(run["id"]),
            "config_version": str(config["version_label"]),
            "degraded": degraded,
            "degradation_reasons": degradation_reasons,
            "embedding_used": embedding_used,
            "denied_counts": denied_counts,
            "results": public_results,
        }

    @staticmethod
    def _assert_model_memory_scope(
        uow: SQLiteUnitOfWork,
        *,
        model_instance: dict[str, Any],
        space_id: str | None,
        object_id: str | None,
    ) -> None:
        identity_type = str(model_instance.get("system_identity_type") or "")
        if identity_type != "room_external_model":
            return
        assert uow.spaces is not None
        target_id = object_id or space_id
        if target_id is None:
            raise AppError("PTA-MEM01-RECALL-0403", "External model recall requires an explicit owner scope.", 403)
        target = uow.spaces.get(target_id)
        if target is None or target.get("is_archived"):
            raise AppError("PTA-MEM01-RECALL-0404", "Requested memory scope was not found.", 404)
        owner_space_id = model_instance.get("owner_space_id")
        scope_type = str(model_instance.get("owner_scope_type") or "")
        if scope_type in {"app_room_scoped", "cabinet_scoped", "object_scoped", "one_turn_scoped"}:
            if owner_space_id is None:
                raise AppError("PTA-MEM01-RECALL-0403", "External model has no persisted owner scope.", 403)
            owner_space_id = str(owner_space_id)
            allowed_target = target_id == owner_space_id or target_id in uow.spaces.descendant_ids(owner_space_id)
            if not allowed_target:
                raise AppError("PTA-MEM01-RECALL-0403", "External model is outside its persisted owner scope.", 403)
        if scope_type == "object_scoped":
            owner_object_id = model_instance.get("owner_object_id")
            if owner_object_id is None or object_id is None or str(owner_object_id) != str(object_id):
                raise AppError("PTA-MEM01-RECALL-0403", "Object-scoped external model is outside its owner object.", 403)

    def associate_on_write(
        self,
        *,
        memory_card_id: str,
        model_instance_id: str,
        space_id: str | None,
        object_id: str | None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        card = MemoryService(self._settings).get_card(memory_card_id)
        query = " ".join(
            part for part in [str(card.get("title") or ""), str(card.get("summary") or ""), " ".join(card.get("tags") or [])] if part
        )
        result = self.recall(
            query=query,
            model_instance_id=model_instance_id,
            space_id=space_id,
            object_id=object_id,
            memory_mode=3,
            limit=3,
            exclude_memory_ids=[memory_card_id],
            request_id=request_id,
            purpose="write_top3_association",
        )
        associations: list[dict[str, Any]] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            for item in result["results"][:3]:
                uow.alive_memory.log_activation(
                    memory_id=str(item["memory_card_id"]),
                    activation_type="associated_on_write",
                    sent_granularity="summary",
                    recall_reason={
                        "recall_run_id": result["recall_run_id"],
                        "associated_with_memory_id": memory_card_id,
                        "association_is_fact": False,
                    },
                    space_id=space_id,
                    object_id=object_id,
                    model_instance_id=model_instance_id,
                )
                associations.append(
                    {
                        "memory_card_id": item["memory_card_id"],
                        "title": item["title"],
                        "summary": item["summary"],
                        "tags": item["tags"],
                        "source_layer": item["source_layer"],
                        "association_type": item["association_reason"],
                        "score": item["final_score"],
                        "delivery_granularity": item["delivery_granularity"],
                        "association_reason": item["association_reason"],
                    }
                )
            uow.commit()
        return {
            "memory_card_id": memory_card_id,
            "recall_run_id": result["recall_run_id"],
            "association_candidates": associations,
            "automatic_edge_created": False,
            "automatic_merge_performed": False,
        }

    def bind_context_and_record_sent(
        self,
        *,
        recall_run_id: str,
        context_build_record_id: str,
        included_memory_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memory_recall is not None
            assert uow.alive_memory is not None
            run = uow.memory_recall.bind_context(
                recall_run_id,
                context_build_record_id,
                included_memory_ids=included_memory_ids,
            )
            for candidate in uow.memory_recall.list_candidates(recall_run_id):
                if not candidate["sent"] or not candidate.get("memory_card_id"):
                    continue
                uow.alive_memory.log_activation(
                    memory_id=str(candidate["memory_card_id"]),
                    activation_type="sent_to_context",
                    sent_granularity=str(candidate.get("delivery_granularity") or "summary"),
                    recall_reason={
                        "recall_run_id": recall_run_id,
                        "rank": candidate.get("rank"),
                        "scoring_breakdown": candidate.get("scoring_breakdown"),
                        "activation_is_truth_signal": False,
                    },
                    context_build_record_id=context_build_record_id,
                    model_instance_id=str(run["model_instance_id"]),
                    core_ai_binding=run.get("core_ai_binding"),
                    space_id=run.get("space_id"),
                    object_id=run.get("object_id"),
                )
            uow.commit()
        return {"recall_run": run}

    def create_scoring_config(self, *, version_label: str, weights: dict[str, float], activate: bool = False) -> dict[str, Any]:
        if not version_label.strip():
            raise AppError("PTA-MEM01-CONFIG-1000", "version_label is required.", 400)
        normalized = dict(_DEFAULT_WEIGHTS)
        for key, value in weights.items():
            if key not in normalized:
                raise AppError("PTA-MEM01-CONFIG-1001", f"Unsupported scoring weight: {key}", 400)
            normalized[key] = float(value)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memory_recall is not None
            config = uow.memory_recall.create_config(
                version_label=version_label,
                weights=normalized,
                activate=activate,
                metadata={"weights_are_versioned": True},
            )
            uow.commit()
        return config

    def get_recall_run(self, recall_run_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memory_recall is not None
            try:
                run = uow.memory_recall.require_run(recall_run_id)
            except KeyError as exc:
                raise AppError("PTA-MEM01-DEBUG-0404", "Memory recall run was not found.", 404) from exc
            candidates = uow.memory_recall.list_candidates(recall_run_id)
            uow.commit()
        return {"recall_run": run, "candidates": candidates}

    def get_timeline_digest(self, digest_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            try:
                digest = uow.alive_memory.require_state_digest(digest_id)
            except KeyError as exc:
                raise AppError("PTA-MEM01-TIMELINE-0404", "Timeline digest was not found.", 404) from exc
            uow.commit()
        if str(digest.get("digest_type")) not in {"timeline_daily", "timeline_weekly", "timeline_monthly", "project_phase"}:
            raise AppError("PTA-MEM01-TIMELINE-0400", "Digest is not a timeline digest.", 400)
        return digest

    def get_future_hook(self, hook_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memory_recall is not None
            try:
                hook = uow.memory_recall.require_future_hook(hook_id)
            except KeyError as exc:
                raise AppError("PTA-MEM01-HOOK-0404", "Future hook was not found.", 404) from exc
            uow.commit()
        return hook

    def preflight_decay_recalculation(
        self,
        *,
        memory_card_id: str,
        as_of: str | None = None,
        decay_rate: float | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        now = self._parse_datetime(as_of) if as_of else datetime.now(timezone.utc)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            assert uow.memory_recall is not None
            card = uow.alive_memory.require_memory_card(memory_card_id)
            config = uow.memory_recall.get_active_config()
            preview = self._decay_preview(card=card, config=config, now=now, decay_rate=decay_rate)
            uow.commit()
        proposed = {
            **card,
            "decay_score": preview["decay_score"],
            "memory_life_state": preview["memory_life_state"],
            "physical_delete": False,
            "formal_status_unchanged": True,
        }
        return card, proposed, {
            "memory_card_id": memory_card_id,
            "as_of": now.isoformat(),
            "decay_rate": decay_rate,
        }

    def recalculate_decay(
        self,
        *,
        memory_card_id: str,
        as_of: str | None = None,
        decay_rate: float | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            result = self._apply_decay_in_uow(
                uow,
                memory_card_id=memory_card_id,
                as_of=as_of,
                decay_rate=decay_rate,
                actor_type="system",
                actor_id=None,
                pending=None,
                item=None,
            )
            uow.commit()
        return result

    def preflight_future_hook_create(
        self,
        *,
        owner_type: str,
        owner_id: str,
        title: str,
        description: str = "",
        trigger_type: str = "manual",
        trigger_at: str | None = None,
        recurrence_rule: str = "",
        core_ai_binding: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
        source_snapshot: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_future_hook_input(
            owner_type=owner_type,
            owner_id=owner_id,
            title=title,
            trigger_type=trigger_type,
            trigger_at=trigger_at,
        )
        return {
            "owner_type": owner_type,
            "owner_id": owner_id,
            "core_ai_binding": core_ai_binding,
            "title": title.strip(),
            "description": description.strip(),
            "trigger_type": trigger_type,
            "trigger_at": trigger_at,
            "recurrence_rule": recurrence_rule,
            "status": "candidate",
            "source_type": source_type,
            "source_id": source_id,
            "source_snapshot": source_snapshot or {},
            "metadata": {"derived_candidate_not_fact": True, **(metadata or {})},
            "external_action_executed": False,
        }

    def create_future_hook(
        self,
        *,
        owner_type: str,
        owner_id: str,
        title: str,
        description: str = "",
        trigger_type: str = "manual",
        trigger_at: str | None = None,
        recurrence_rule: str = "",
        core_ai_binding: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
        source_snapshot: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        payload = self.preflight_future_hook_create(
            owner_type=owner_type,
            owner_id=owner_id,
            title=title,
            description=description,
            trigger_type=trigger_type,
            trigger_at=trigger_at,
            recurrence_rule=recurrence_rule,
            core_ai_binding=core_ai_binding,
            source_type=source_type,
            source_id=source_id,
            source_snapshot=source_snapshot,
            metadata=metadata,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            result = self._apply_future_hook_create_in_uow(
                uow,
                payload=payload,
                actor_type="system",
                actor_id=None,
                request_id=request_id,
                pending=None,
                item=None,
            )
            uow.commit()
        return result

    def list_future_hooks(self, *, owner_type: str | None = None, owner_id: str | None = None, status: str | None = None) -> dict[str, Any]:
        if status is not None and status not in _FUTURE_HOOK_STATUSES:
            raise AppError("PTA-MEM01-HOOK-1002", "Invalid future hook status.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memory_recall is not None
            hooks = uow.memory_recall.list_future_hooks(owner_type=owner_type, owner_id=owner_id, status=status)
            uow.commit()
        return {"future_hooks": hooks}

    def preflight_future_hook_trigger(self, *, hook_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        hook = self.get_future_hook(hook_id)
        self._validate_future_hook_due(hook)
        return hook, {**hook, "status": "triggered_candidate", "external_action_executed": False}

    def trigger_future_hook_candidate(self, *, hook_id: str, request_id: str | None = None) -> dict[str, Any]:
        self.preflight_future_hook_trigger(hook_id=hook_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            result = self._apply_future_hook_trigger_in_uow(
                uow,
                hook_id=hook_id,
                actor_type="system",
                actor_id=None,
                request_id=request_id,
                pending=None,
                item=None,
            )
            uow.commit()
        return result

    def preflight_timeline_digest_create(
        self,
        *,
        digest_type: str,
        owner_type: str,
        owner_id: str,
        title: str,
        content_text: str,
        source_snapshot: dict[str, Any] | None = None,
        generated_by_model_instance_id: str | None = None,
        stale_after: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_timeline_create(
            digest_type=digest_type,
            owner_type=owner_type,
            owner_id=owner_id,
            title=title,
            content_text=content_text,
            stale_after=stale_after,
        )
        return {
            "digest_type": digest_type,
            "owner_type": owner_type,
            "owner_id": owner_id,
            "title": title.strip(),
            "content_text": content_text.strip(),
            "source_snapshot": source_snapshot or {},
            "generated_by_model_instance_id": generated_by_model_instance_id,
            "status": "active",
            "stale_after": stale_after,
            "metadata": {"derived_not_fact": True, "manual_generation": True, **(metadata or {})},
        }

    def create_timeline_digest(
        self,
        *,
        digest_type: str,
        owner_type: str,
        owner_id: str,
        title: str,
        content_text: str,
        source_snapshot: dict[str, Any] | None = None,
        generated_by_model_instance_id: str | None = None,
        stale_after: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        payload = self.preflight_timeline_digest_create(
            digest_type=digest_type,
            owner_type=owner_type,
            owner_id=owner_id,
            title=title,
            content_text=content_text,
            source_snapshot=source_snapshot,
            generated_by_model_instance_id=generated_by_model_instance_id,
            stale_after=stale_after,
            metadata=metadata,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            result = self._apply_timeline_create_in_uow(
                uow,
                payload=payload,
                actor_type="system",
                actor_id=None,
                request_id=request_id,
                pending=None,
                item=None,
            )
            uow.commit()
        return result

    def preflight_timeline_digest_update(
        self,
        *,
        digest_id: str,
        title: str | None = None,
        content_text: str | None = None,
        source_snapshot: dict[str, Any] | None = None,
        status: str | None = None,
        stale_after: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        before = self.get_timeline_digest(digest_id)
        self._validate_timeline_update(
            title=title,
            content_text=content_text,
            source_snapshot=source_snapshot,
            status=status,
            stale_after=stale_after,
            metadata=metadata,
        )
        updates = {
            "title": title,
            "content_text": content_text,
            "source_snapshot": source_snapshot,
            "status": status,
            "stale_after": stale_after,
            "metadata": metadata,
        }
        proposed = dict(before)
        for key, value in updates.items():
            if value is not None:
                proposed[key] = value.strip() if key in {"title", "content_text"} and isinstance(value, str) else value
        return before, proposed, {"digest_id": digest_id, **updates}

    def update_timeline_digest(
        self,
        *,
        digest_id: str,
        title: str | None = None,
        content_text: str | None = None,
        source_snapshot: dict[str, Any] | None = None,
        status: str | None = None,
        stale_after: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        _, _, payload = self.preflight_timeline_digest_update(
            digest_id=digest_id,
            title=title,
            content_text=content_text,
            source_snapshot=source_snapshot,
            status=status,
            stale_after=stale_after,
            metadata=metadata,
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            result = self._apply_timeline_update_in_uow(
                uow,
                payload=payload,
                actor_type="system",
                actor_id=None,
                request_id=request_id,
                pending=None,
                item=None,
            )
            uow.commit()
        return result

    def get_timeline_source(self, *, digest_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            try:
                digest = uow.alive_memory.require_state_digest(digest_id)
            except KeyError as exc:
                raise AppError("PTA-MEM01-TIMELINE-0404", "Timeline digest was not found.", 404) from exc
            if str(digest.get("digest_type")) not in {"timeline_daily", "timeline_weekly", "timeline_monthly", "project_phase"}:
                raise AppError("PTA-MEM01-TIMELINE-0400", "Digest is not a timeline digest.", 400)
            uow.commit()
        return {
            "timeline_digest_id": digest_id,
            "digest_type": digest["digest_type"],
            "source_snapshot": digest["source_snapshot"],
            "generated_by_model_instance_id": digest.get("generated_by_model_instance_id"),
            "created_at": digest.get("created_at"),
            "updated_at": digest.get("updated_at"),
            "derived_not_fact": True,
        }

    def suppress_timeline_digest(self, *, digest_id: str, request_id: str | None = None) -> dict[str, Any]:
        return self.update_timeline_digest(digest_id=digest_id, status="archived", request_id=request_id)

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        action_type = str(item.get("action_type") or "")
        payload = dict(item.get("apply_payload") or {})
        actor_type = str(pending.get("proposed_by_actor_type") or "user")
        actor_id = pending.get("proposed_by_actor_id")
        if action_type == "memory_card.decay.recalculate":
            result = self._apply_decay_in_uow(
                uow,
                memory_card_id=str(payload.get("memory_card_id") or ""),
                as_of=payload.get("as_of"),
                decay_rate=payload.get("decay_rate"),
                actor_type=actor_type,
                actor_id=actor_id,
                pending=pending,
                item=item,
            )
        elif action_type == "memory.future_hook.create":
            result = self._apply_future_hook_create_in_uow(
                uow,
                payload=payload,
                actor_type=actor_type,
                actor_id=actor_id,
                request_id=None,
                pending=pending,
                item=item,
            )
        elif action_type == "memory.future_hook.trigger_candidate":
            result = self._apply_future_hook_trigger_in_uow(
                uow,
                hook_id=str(payload.get("hook_id") or ""),
                actor_type=actor_type,
                actor_id=actor_id,
                request_id=None,
                pending=pending,
                item=item,
            )
        elif action_type == "memory.timeline_digest.create":
            result = self._apply_timeline_create_in_uow(
                uow,
                payload=payload,
                actor_type=actor_type,
                actor_id=actor_id,
                request_id=None,
                pending=pending,
                item=item,
            )
        elif action_type in {"memory.timeline_digest.update", "memory.timeline_digest.suppress"}:
            if action_type.endswith("suppress"):
                payload["status"] = "archived"
            result = self._apply_timeline_update_in_uow(
                uow,
                payload=payload,
                actor_type=actor_type,
                actor_id=actor_id,
                request_id=None,
                pending=pending,
                item=item,
            )
        else:
            raise AppError("PTA-MEM01-PENDING-0501", "Unsupported MEM-01 pending action.", 501)
        return {"applied": True, "framework": action_type, **result}

    def _apply_decay_in_uow(
        self,
        uow: SQLiteUnitOfWork,
        *,
        memory_card_id: str,
        as_of: str | None,
        decay_rate: float | None,
        actor_type: str,
        actor_id: str | None,
        pending: dict[str, Any] | None,
        item: dict[str, Any] | None,
    ) -> dict[str, Any]:
        assert uow.alive_memory is not None
        assert uow.memory_recall is not None
        assert uow.audit_logs is not None
        now = self._parse_datetime(as_of) if as_of else datetime.now(timezone.utc)
        card = uow.alive_memory.require_memory_card(memory_card_id)
        config = uow.memory_recall.get_active_config()
        preview = self._decay_preview(card=card, config=config, now=now, decay_rate=decay_rate)
        updated = uow.alive_memory.update_memory_signal(
            memory_card_id,
            decay_score=preview["decay_score"],
            memory_life_state=preview["memory_life_state"],
        )
        self._write_mutation_audit(
            uow,
            action_type="memory_card.decay.recalculate",
            event_name="memory.decay.recalculated.v2",
            actor_type=actor_type,
            actor_id=actor_id,
            target_type="memory_cards",
            target_id=memory_card_id,
            scope_space_id=card.get("owner_space_id"),
            object_id=card.get("owner_object_id"),
            output_data={
                **preview,
                "physical_delete": False,
                "formal_status_unchanged": True,
                "config_version": config["version_label"],
            },
            pending=pending,
            item=item,
        )
        return {"memory_card": updated, "config_version": config["version_label"], "physical_delete": False}

    def _apply_future_hook_create_in_uow(
        self,
        uow: SQLiteUnitOfWork,
        *,
        payload: dict[str, Any],
        actor_type: str,
        actor_id: str | None,
        request_id: str | None,
        pending: dict[str, Any] | None,
        item: dict[str, Any] | None,
    ) -> dict[str, Any]:
        assert uow.memory_recall is not None
        self._validate_future_hook_input(
            owner_type=str(payload.get("owner_type") or ""),
            owner_id=str(payload.get("owner_id") or ""),
            title=str(payload.get("title") or ""),
            trigger_type=str(payload.get("trigger_type") or ""),
            trigger_at=payload.get("trigger_at"),
        )
        hook = uow.memory_recall.create_future_hook(
            owner_type=str(payload["owner_type"]),
            owner_id=str(payload["owner_id"]),
            core_ai_binding=payload.get("core_ai_binding"),
            title=str(payload["title"]),
            description=str(payload.get("description") or ""),
            trigger_type=str(payload["trigger_type"]),
            trigger_at=payload.get("trigger_at"),
            recurrence_rule=str(payload.get("recurrence_rule") or ""),
            source_type=payload.get("source_type"),
            source_id=payload.get("source_id"),
            source_snapshot=dict(payload.get("source_snapshot") or {}),
            metadata={"derived_candidate_not_fact": True, **dict(payload.get("metadata") or {})},
        )
        self._write_mutation_audit(
            uow,
            action_type="memory.future_hook.create",
            event_name="memory.future_hook.candidate.created.v2",
            actor_type=actor_type,
            actor_id=actor_id,
            target_type="future_hooks",
            target_id=str(hook["id"]),
            scope_space_id=hook["owner_id"] if hook["owner_type"] == "space" else None,
            output_data={"trigger_type": hook["trigger_type"], "status": hook["status"], "external_action_executed": False},
            pending=pending,
            item=item,
            request_id=request_id,
        )
        return {"future_hook": hook}

    def _apply_future_hook_trigger_in_uow(
        self,
        uow: SQLiteUnitOfWork,
        *,
        hook_id: str,
        actor_type: str,
        actor_id: str | None,
        request_id: str | None,
        pending: dict[str, Any] | None,
        item: dict[str, Any] | None,
    ) -> dict[str, Any]:
        assert uow.memory_recall is not None
        try:
            hook = uow.memory_recall.require_future_hook(hook_id)
        except KeyError as exc:
            raise AppError("PTA-MEM01-HOOK-0404", "Future hook was not found.", 404) from exc
        self._validate_future_hook_due(hook)
        now = datetime.now(timezone.utc)
        hook = uow.memory_recall.set_future_hook_status(
            hook_id,
            status="triggered_candidate",
            last_candidate_at=now.isoformat(),
        )
        self._write_mutation_audit(
            uow,
            action_type="memory.future_hook.trigger_candidate",
            event_name="memory.future_hook.reminder_candidate.created.v2",
            actor_type=actor_type,
            actor_id=actor_id,
            target_type="future_hooks",
            target_id=hook_id,
            scope_space_id=hook["owner_id"] if hook["owner_type"] == "space" else None,
            output_data={"external_action_executed": False, "status": "triggered_candidate"},
            pending=pending,
            item=item,
            request_id=request_id,
        )
        return {
            "future_hook": hook,
            "reminder_candidate": {
                "future_hook_id": hook_id,
                "title": hook["title"],
                "description": hook["description"],
                "external_action_executed": False,
                "automatic_memory_write": False,
                "automatic_notification_sent": False,
            },
        }

    def _apply_timeline_create_in_uow(
        self,
        uow: SQLiteUnitOfWork,
        *,
        payload: dict[str, Any],
        actor_type: str,
        actor_id: str | None,
        request_id: str | None,
        pending: dict[str, Any] | None,
        item: dict[str, Any] | None,
    ) -> dict[str, Any]:
        assert uow.alive_memory is not None
        self._validate_timeline_create(
            digest_type=str(payload.get("digest_type") or ""),
            owner_type=str(payload.get("owner_type") or ""),
            owner_id=str(payload.get("owner_id") or ""),
            title=str(payload.get("title") or ""),
            content_text=str(payload.get("content_text") or ""),
            stale_after=payload.get("stale_after"),
        )
        digest = uow.alive_memory.create_state_digest(
            digest_type=str(payload["digest_type"]),
            owner_type=str(payload["owner_type"]),
            owner_id=str(payload["owner_id"]),
            title=str(payload["title"]),
            content_text=str(payload["content_text"]),
            source_snapshot=dict(payload.get("source_snapshot") or {}),
            generated_by_model_instance_id=payload.get("generated_by_model_instance_id"),
            status="active",
            stale_after=payload.get("stale_after"),
            metadata={"derived_not_fact": True, "manual_generation": True, **dict(payload.get("metadata") or {})},
        )
        self._write_mutation_audit(
            uow,
            action_type="memory.timeline_digest.create",
            event_name="memory.timeline_digest.created.v2",
            actor_type=actor_type,
            actor_id=actor_id,
            target_type="state_digests",
            target_id=str(digest["id"]),
            scope_space_id=digest["owner_id"] if digest["owner_type"] == "space" else None,
            object_id=digest["owner_id"] if digest["owner_type"] == "object" else None,
            output_data={"digest_type": digest["digest_type"], "status": digest["status"], "derived_not_fact": True},
            pending=pending,
            item=item,
            request_id=request_id,
        )
        return {"timeline_digest": digest}

    def _apply_timeline_update_in_uow(
        self,
        uow: SQLiteUnitOfWork,
        *,
        payload: dict[str, Any],
        actor_type: str,
        actor_id: str | None,
        request_id: str | None,
        pending: dict[str, Any] | None,
        item: dict[str, Any] | None,
    ) -> dict[str, Any]:
        assert uow.alive_memory is not None
        digest_id = str(payload.get("digest_id") or "")
        try:
            before = uow.alive_memory.require_state_digest(digest_id)
        except KeyError as exc:
            raise AppError("PTA-MEM01-TIMELINE-0404", "Timeline digest was not found.", 404) from exc
        if str(before.get("digest_type")) not in {"timeline_daily", "timeline_weekly", "timeline_monthly", "project_phase"}:
            raise AppError("PTA-MEM01-TIMELINE-0400", "Digest is not a timeline digest.", 400)
        self._validate_timeline_update(
            title=payload.get("title"),
            content_text=payload.get("content_text"),
            source_snapshot=payload.get("source_snapshot"),
            status=payload.get("status"),
            stale_after=payload.get("stale_after"),
            metadata=payload.get("metadata"),
        )
        after = uow.alive_memory.update_state_digest(
            digest_id,
            title=payload.get("title"),
            content_text=payload.get("content_text"),
            source_snapshot=payload.get("source_snapshot"),
            status=payload.get("status"),
            stale_after=payload.get("stale_after"),
            metadata=payload.get("metadata"),
        )
        self._write_mutation_audit(
            uow,
            action_type="memory.timeline_digest.update" if payload.get("status") != "archived" else "memory.timeline_digest.suppress",
            event_name="memory.timeline_digest.updated.v2",
            actor_type=actor_type,
            actor_id=actor_id,
            target_type="state_digests",
            target_id=digest_id,
            scope_space_id=after["owner_id"] if after["owner_type"] == "space" else None,
            object_id=after["owner_id"] if after["owner_type"] == "object" else None,
            output_data={"status": after["status"], "digest_type": after["digest_type"]},
            pending=pending,
            item=item,
            request_id=request_id,
        )
        return {"timeline_digest": after}

    @staticmethod
    def _write_mutation_audit(
        uow: SQLiteUnitOfWork,
        *,
        action_type: str,
        event_name: str,
        actor_type: str,
        actor_id: str | None,
        target_type: str,
        target_id: str | None,
        output_data: dict[str, Any],
        pending: dict[str, Any] | None,
        item: dict[str, Any] | None,
        scope_space_id: str | None = None,
        object_id: str | None = None,
        request_id: str | None = None,
    ) -> None:
        assert uow.audit_logs is not None
        uow.audit_logs.insert_event(
            log_type="memory_write_log",
            action_type=action_type,
            event_name=event_name,
            actor_type=actor_type,
            actor_id=actor_id,
            target_type=target_type,
            target_id=target_id,
            scope_space_id=scope_space_id,
            object_id=object_id,
            risk_level=str(pending.get("risk_level") or "green") if pending else "green",
            decision="confirm" if pending else "allow",
            status="success",
            request_id=request_id,
            user_confirmed=bool(pending),
            output_data=output_data,
            metadata={
                "content_logged": False,
                "source_snapshot_logged": False,
                "formal_write_gateway": "perm01" if pending else "trusted_internal",
                "pending_change_id": pending.get("id") if pending else None,
                "pending_action_item_id": item.get("id") if item else None,
            },
        )

    def _decay_preview(
        self,
        *,
        card: dict[str, Any],
        config: dict[str, Any],
        now: datetime,
        decay_rate: float | None,
    ) -> dict[str, Any]:
        created = self._parse_datetime(str(card.get("created_at") or card.get("updated_at") or now.isoformat()))
        age_days = max(0.0, (now - created).total_seconds() / 86400.0)
        rate = float(config.get("decay_rate") if decay_rate is None else decay_rate)
        importance = float(card.get("signal_importance") or 0.0)
        activation = int(card.get("activation_count") or 0)
        protected = bool(card.get("protected_flag"))
        dont_surface = bool(card.get("dont_surface"))
        decay_score = importance + math.log(activation + 1) + (2.0 if protected else 0.0) - age_days * rate - (2.0 if dont_surface else 0.0)
        if protected:
            life_state = "protected"
        elif decay_score < float(config.get("archive_threshold") or 0.0):
            life_state = "archived"
        elif decay_score < float(config.get("fading_threshold") or 1.0):
            life_state = "fading"
        else:
            life_state = "active"
        return {"decay_score": round(decay_score, 6), "memory_life_state": life_state, "as_of": now.isoformat()}

    def _validate_future_hook_input(
        self,
        *,
        owner_type: str,
        owner_id: str,
        title: str,
        trigger_type: str,
        trigger_at: str | None,
    ) -> None:
        if owner_type not in _FUTURE_HOOK_OWNER_TYPES:
            raise AppError("PTA-MEM01-HOOK-1000", "Invalid future hook owner_type.", 400)
        if not owner_id.strip() or not title.strip():
            raise AppError("PTA-MEM01-HOOK-1003", "Future hook owner_id and title are required.", 400)
        if trigger_type not in _FUTURE_HOOK_TRIGGER_TYPES:
            raise AppError("PTA-MEM01-HOOK-1001", "Invalid future hook trigger_type.", 400)
        if trigger_at:
            self._parse_datetime(str(trigger_at))

    def _validate_future_hook_due(self, hook: dict[str, Any]) -> None:
        if hook["status"] in {"dismissed", "completed", "archived"}:
            raise AppError("PTA-MEM01-HOOK-0409", "Future hook is not active.", 409)
        now = datetime.now(timezone.utc)
        if hook.get("trigger_at") and self._parse_datetime(str(hook["trigger_at"])) > now and hook["trigger_type"] != "manual":
            raise AppError("PTA-MEM01-HOOK-0410", "Future hook is not due yet.", 409)

    def _validate_timeline_create(
        self,
        *,
        digest_type: str,
        owner_type: str,
        owner_id: str,
        title: str,
        content_text: str,
        stale_after: str | None,
    ) -> None:
        if digest_type not in {"timeline_daily", "timeline_weekly", "timeline_monthly", "project_phase"}:
            raise AppError("PTA-MEM01-TIMELINE-1000", "Invalid timeline digest type.", 400)
        if owner_type not in {"space", "object", "project", "conversation", "global"}:
            raise AppError("PTA-MEM01-TIMELINE-1001", "Invalid timeline owner type.", 400)
        if not owner_id.strip() or not title.strip() or not content_text.strip():
            raise AppError("PTA-MEM01-TIMELINE-1003", "Timeline owner_id, title and content_text are required.", 400)
        if stale_after:
            self._parse_datetime(str(stale_after))

    def _validate_timeline_update(
        self,
        *,
        title: str | None,
        content_text: str | None,
        source_snapshot: dict[str, Any] | None,
        status: str | None,
        stale_after: str | None,
        metadata: dict[str, Any] | None,
    ) -> None:
        if all(value is None for value in (title, content_text, source_snapshot, status, stale_after, metadata)):
            raise AppError("PTA-MEM01-TIMELINE-1004", "Timeline update must change at least one field.", 400)
        if title is not None and not title.strip():
            raise AppError("PTA-MEM01-TIMELINE-1005", "Timeline title cannot be empty.", 400)
        if content_text is not None and not content_text.strip():
            raise AppError("PTA-MEM01-TIMELINE-1006", "Timeline content_text cannot be empty.", 400)
        if status is not None and status not in {"active", "stale", "archived", "superseded", "candidate"}:
            raise AppError("PTA-MEM01-TIMELINE-1002", "Invalid timeline digest status.", 400)
        if stale_after:
            self._parse_datetime(str(stale_after))

    def _score_card(
        self,
        *,
        card: dict[str, Any],
        query: str,
        terms: list[str],
        requested_emotions: set[str],
        edge_weight: float,
        manual: bool,
        config: dict[str, Any],
    ) -> tuple[dict[str, Any], list[str]]:
        title = str(card.get("title") or "").lower()
        summary = str(card.get("summary") or "").lower()
        content = str(card.get("content") or "").lower()
        tags = [str(item).lower() for item in (card.get("tags") or [])]
        haystack = " ".join([title, summary, content, " ".join(tags)])
        keyword_hits = sum(1 for term in terms if term in haystack)
        exact = 1.0 if query and query.lower() in haystack else 0.0
        keyword_score = min(1.0, exact * 0.65 + (keyword_hits / max(1, len(terms))) * 0.35) if query else 0.0
        card_emotions = {str(item).lower() for item in (card.get("signal_emotion_tags") or [])}
        emotion_score = len(card_emotions & requested_emotions) / max(1, len(requested_emotions)) if requested_emotions else 0.0
        importance_score = min(1.0, max(0.0, float(card.get("signal_importance") or 0.0) / 10.0))
        activation_score = min(1.0, math.log(int(card.get("activation_count") or 0) + 1) / math.log(11))
        updated = self._parse_datetime(str(card.get("updated_at") or card.get("created_at") or datetime.now(timezone.utc).isoformat()))
        age_days = max(0.0, (datetime.now(timezone.utc) - updated).total_seconds() / 86400.0)
        recency_score = 1.0 / (1.0 + age_days / 30.0)
        edge_score = min(1.0, max(0.0, edge_weight / 10.0))
        manual_boost = 2.0 if manual else (0.15 if bool(card.get("anchor_flag")) else 0.0)
        life_state = str(card.get("memory_life_state") or "active")
        decay_penalty = 0.5 if life_state == "archived" else 0.2 if life_state == "fading" else 0.0
        if bool(card.get("dont_surface")):
            decay_penalty += 0.2
        semantic_score = 0.0
        weights = dict(_DEFAULT_WEIGHTS)
        weights.update({key: float(value) for key, value in (config.get("weights") or {}).items() if key in weights})
        final_score = (
            semantic_score * weights["semantic_score"]
            + keyword_score * weights["keyword_score"]
            + emotion_score * weights["emotion_score"]
            + importance_score * weights["importance_score"]
            + activation_score * weights["activation_score"]
            + recency_score * weights["recency_score"]
            + edge_score * weights["edge_score"]
            - decay_penalty
            + manual_boost * weights["manual_boost"]
        )
        channels: list[str] = []
        if keyword_score > 0:
            channels.append("keyword")
        if emotion_score > 0:
            channels.append("emotion")
        if recency_score > 0:
            channels.append("recency")
        if importance_score > 0:
            channels.append("importance")
        if activation_score > 0:
            channels.append("activation")
        if edge_score > 0:
            channels.append("memory_edge")
        if manual:
            channels.append("manual")
        if bool(card.get("anchor_flag")):
            channels.append("anchor")
        breakdown = {
            "semantic_score": round(semantic_score, 6),
            "keyword_score": round(keyword_score, 6),
            "emotion_score": round(emotion_score, 6),
            "recency_score": round(recency_score, 6),
            "importance_score": round(importance_score, 6),
            "activation_score": round(activation_score, 6),
            "edge_score": round(edge_score, 6),
            "manual_boost": round(manual_boost, 6),
            "decay_penalty": round(decay_penalty, 6),
            "permission_result": "allowed",
            "final_score": round(final_score, 6),
            "not_sent_reason": "",
        }
        return breakdown, channels

    @staticmethod
    def _source_layer(card: dict[str, Any]) -> str:
        scope = str(card.get("owner_scope") or "")
        return {
            "object": "object_memory",
            "cabinet": "space_memory",
            "app_room": "space_memory",
            "public_core": "public_core_memory",
        }.get(scope, "space_memory")

    @staticmethod
    def _association_reason(channels: list[str], breakdown: dict[str, Any]) -> str:
        meaningful = [item for item in channels if item not in {"recency", "importance"}]
        if meaningful:
            return "+".join(meaningful[:3])
        if float(breakdown.get("importance_score") or 0) > 0:
            return "importance"
        return "recency"

    @staticmethod
    def _public_result(item: dict[str, Any], *, run_id: str) -> dict[str, Any]:
        return {
            "recall_run_id": run_id,
            "memory_card_id": item["memory_card_id"],
            "memory_card_version": item["memory_card_version"],
            "source_layer": item["source_layer"],
            "title": item["title"],
            "summary": item["summary"],
            "tags": item["tags"],
            "delivery_granularity": item["delivery_granularity"],
            "association_reason": item["association_reason"],
            "recall_channels": item["recall_channels"],
            "scoring_breakdown": item["scoring_breakdown"],
            "final_score": item["final_score"],
            "rank": item["rank"],
            "not_sent_reason": item["not_sent_reason"],
            "used_degradation_chain": item["used_degradation_chain"],
            "memory_life_state": item["memory_life_state"],
            "last_activated_at": item["last_activated_at"],
        }

    @staticmethod
    def _query_terms(query: str) -> list[str]:
        terms = [item for item in re.split(r"[^\w\u4e00-\u9fff]+", query.lower()) if len(item) >= 2]
        return list(dict.fromkeys(terms))[:30]

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        try:
            resolved = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise AppError("PTA-MEM01-TIME-1000", "Invalid ISO datetime.", 400) from exc
        if resolved.tzinfo is None:
            resolved = resolved.replace(tzinfo=timezone.utc)
        return resolved.astimezone(timezone.utc)
