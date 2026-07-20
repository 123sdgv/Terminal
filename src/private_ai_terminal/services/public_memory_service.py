"""M12 Public Core long-term memory retrieval and embedding boundary service."""

from __future__ import annotations

import math
import re
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.providers.contracts import ProviderError
from private_ai_terminal.providers.utils import join_url, post_json
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.policy_service import CORE_AI_TYPES, PolicyService

PUBLIC_MEMORY_READ_OPERATION = "public_core_memory.retrieve"


class PublicMemoryService:
    """Coordinates public-core memory card shells, chunks, embeddings, and retrieval."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._policy = PolicyService(settings)

    def list_embedding_models(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.public_memories is not None
            models = uow.public_memories.list_embedding_models()
            uow.commit()
        return {"embedding_models": models}

    def list_cards(self, *, status: str | None = None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        return MemoryService(self._settings).list_cards(owner_scope="public_core", status=status, limit=limit, offset=offset)

    def create_candidate(
        self,
        *,
        title: str,
        summary: str,
        content: str = "",
        card_type: str = "note",
        tags: list[str] | None = None,
        priority: int = 0,
        confidence: float | None = None,
        source_space_id: str | None = None,
        source_conversation_id: str | None = None,
        source_message_id: str | None = None,
        created_by_actor_type: str = "user",
        created_by_actor_id: str | None = None,
        created_by_model_instance_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        card = MemoryService(self._settings).create_candidate(
            owner_scope="public_core",
            owner_space_id=None,
            owner_object_id=None,
            title=title,
            summary=summary,
            content=content,
            card_type=card_type,
            tags=tags or [],
            priority=priority,
            confidence=confidence,
            source_space_id=source_space_id,
            source_conversation_id=source_conversation_id,
            source_message_id=source_message_id,
            created_by_actor_type=created_by_actor_type,
            created_by_actor_id=created_by_actor_id,
            created_by_model_instance_id=created_by_model_instance_id,
            metadata={"m12_public_core_candidate": True, **(metadata or {})},
            request_id=request_id,
        )
        return {"memory_card": card, "public_core_candidate_only": True}

    def propose_activate(self, *, card_id: str, actor_type: str = "user", actor_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        card = MemoryService(self._settings).get_card(card_id)
        self._require_public_core_card(card)
        return MemoryService(self._settings).propose_activate(card_id=card_id, actor_type=actor_type, actor_id=actor_id, request_id=request_id)

    def propose_update(
        self,
        *,
        card_id: str,
        title: str | None = None,
        summary: str | None = None,
        content: str | None = None,
        card_type: str | None = None,
        tags: list[str] | None = None,
        actor_type: str = "user",
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        card = MemoryService(self._settings).get_card(card_id)
        self._require_public_core_card(card)
        return MemoryService(self._settings).propose_update(
            card_id=card_id,
            title=title,
            summary=summary,
            content=content,
            card_type=card_type,
            tags=tags,
            actor_type=actor_type,
            actor_id=actor_id,
            request_id=request_id,
        )

    def propose_archive(self, *, card_id: str, reason: str = "", actor_type: str = "user", actor_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        card = MemoryService(self._settings).get_card(card_id)
        self._require_public_core_card(card)
        return MemoryService(self._settings).propose_archive(card_id=card_id, reason=reason, actor_type=actor_type, actor_id=actor_id, request_id=request_id)

    def rebuild_chunks(self, *, card_id: str, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            assert uow.public_memories is not None
            assert uow.audit_logs is not None
            card = uow.memories.require_card(card_id)
            self._require_public_core_card(card)
            if card["status"] != "active":
                raise AppError("PTA-PUBLIC-MEMORY-1001", "Only active public_core memory can be chunked.", 409)
            embedding_model = uow.public_memories.get_default_embedding_model()
            chunks = uow.public_memories.create_chunks_for_card(card=card, embedding_model=embedding_model)
            uow.audit_logs.insert_event(
                log_type="memory_update_log",
                action_type="public_memory.chunks.rebuild",
                event_name="public_memory.chunks.rebuilt.v1",
                actor_type="system",
                target_type="public_core_memory",
                target_id=card_id,
                risk_level="yellow",
                status="success",
                request_id=request_id,
                output_data={"chunk_ids": [chunk["id"] for chunk in chunks], "embedding_model_key": embedding_model.get("model_key") if embedding_model else None},
            )
            uow.commit()
        return {"memory_card_id": card_id, "chunks": chunks, "embedding_model": embedding_model}

    def retrieve_for_context(
        self,
        *,
        query: str,
        model_instance_id: str,
        memory_mode: int,
        limit: int = 5,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if memory_mode < 3:
            return {
                "allowed": True,
                "degraded": False,
                "degraded_reason": "",
                "retrieval_mode": "skipped_memory_mode_below_3",
                "results": [],
                "embedding_model": None,
            }
        model_instance = self._require_model_instance(model_instance_id)
        decision = self._decide_public_read(model_instance=model_instance, request_id=request_id)
        if decision["decision"] == "deny":
            self._record_retrieval_log(
                model_instance=model_instance,
                request_id=request_id,
                query=query,
                decision=decision,
                status="blocked",
                results=[],
                degraded=True,
                degraded_reason="public_core_memory denied by backend policy",
                embedding_model=None,
            )
            raise AppError("PTA-PUBLIC-MEMORY-0403", "Public core memory retrieval was denied by backend policy.", 403, details=decision)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.public_memories is not None
            embedding_model = uow.public_memories.get_default_embedding_model()
            ready_embedding_count = uow.public_memories.ready_embedding_count(embedding_model_id=str(embedding_model["id"])) if embedding_model else 0
            chunks = uow.public_memories.list_active_chunks(limit=1000)
            uow.commit()
        degraded = embedding_model is None or ready_embedding_count <= 0
        degraded_reason = ""
        if embedding_model is None:
            degraded_reason = "No embedding model is configured; public_core_memory vector retrieval is unavailable."
        elif ready_embedding_count <= 0:
            degraded_reason = "BGE embedding model is configured, but no ready vectors exist; using explicit title/summary lexical degradation."
        scored = self._score_chunks(query=query, chunks=chunks)
        limited = scored[: max(1, min(limit, 20))]
        retrieval_mode = "title_summary_lexical_degraded" if degraded else "title_summary_then_embedding_chunk"
        payload = {
            "allowed": True,
            "degraded": degraded,
            "degraded_reason": degraded_reason,
            "retrieval_mode": retrieval_mode,
            "embedding_model": self._embedding_model_snapshot(embedding_model),
            "ready_embedding_count": ready_embedding_count,
            "results": limited,
            "policy_decision": decision,
        }
        self._record_retrieval_log(
            model_instance=model_instance,
            request_id=request_id,
            query=query,
            decision=decision,
            status="success",
            results=limited,
            degraded=degraded,
            degraded_reason=degraded_reason,
            embedding_model=embedding_model,
        )
        return payload

    def rebuild_embeddings(self, *, limit: int = 50, request_id: str | None = None) -> dict[str, Any]:
        """Best-effort Ollama embedding rebuild. Failure is recorded as unavailable, never faked."""

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.public_memories is not None
            embedding_model = uow.public_memories.get_default_embedding_model()
            chunks = uow.public_memories.list_active_chunks(limit=limit)
            uow.commit()
        if embedding_model is None:
            return {"status": "unavailable", "error_code": "PTA-PUBLIC-MEMORY-EMBEDDING-1001", "message": "No embedding model configured."}
        successes: list[str] = []
        failures: list[dict[str, str]] = []
        for chunk in chunks[: max(1, min(limit, 200))]:
            try:
                vector = self._call_ollama_embedding(embedding_model, str(chunk["content_snapshot"]))
            except AppError as exc:
                failures.append({"chunk_id": str(chunk["id"]), "error_code": exc.code, "message": exc.public_message})
                continue
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.public_memories is not None
                uow.public_memories.upsert_ready_embedding(chunk=chunk, embedding_model=embedding_model, vector=vector, metadata={"generated_by": "m12_ollama_best_effort"})
                uow.commit()
            successes.append(str(chunk["id"]))
        return {
            "status": "success" if successes and not failures else "partial" if successes else "unavailable",
            "embedding_model": self._embedding_model_snapshot(embedding_model),
            "success_count": len(successes),
            "failure_count": len(failures),
            "successful_chunk_ids": successes,
            "failures": failures,
            "no_fake_vector_results": True,
        }

    def _require_model_instance(self, model_instance_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            model = uow.model_instances.get(model_instance_id)
            uow.commit()
        if model is None:
            raise AppError("PTA-PUBLIC-MEMORY-0404", "Model instance not found for public memory retrieval.", 404)
        return model

    def _decide_public_read(self, *, model_instance: dict[str, Any], request_id: str | None) -> dict[str, Any]:
        return self._policy.decide(
            resource_type="public_core_memory",
            resource_id=None,
            operation=PUBLIC_MEMORY_READ_OPERATION,
            actor_type="system",
            actor_id=None,
            model_instance_id=str(model_instance["id"]),
            system_identity_type=str(model_instance["system_identity_type"]),
            core_ai_binding=model_instance.get("core_ai_binding"),
            runtime_role=str(model_instance["runtime_role"]),
            request_id=request_id,
            metadata={"m12_public_core_retrieval": True, "backend_hard_gate": True},
        )

    def _score_chunks(self, *, query: str, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        terms = self._query_terms(query)
        results: list[dict[str, Any]] = []
        by_card: dict[str, dict[str, Any]] = {}
        for chunk in chunks:
            card = chunk["memory_card"]
            score, evidence = self._lexical_score(query=query, terms=terms, chunk=chunk)
            if score <= 0:
                continue
            delivery_mode = "summary_only" if chunk["chunk_type"] == "title_summary" else "chunk"
            result = {
                "memory_card_id": str(card["id"]),
                "memory_card_version": int(card.get("version") or chunk.get("memory_card_version") or 1),
                "chunk_id": str(chunk["id"]),
                "chunk_type": str(chunk["chunk_type"]),
                "title": str(card.get("title") or chunk.get("title_snapshot") or ""),
                "summary": str(card.get("summary") or chunk.get("summary_snapshot") or ""),
                "content": self._delivered_content(card=card, chunk=chunk, delivery_mode=delivery_mode),
                "score": score,
                "score_kind": "lexical_title_summary_score",
                "delivery_mode": delivery_mode,
                "retrieval_mode": "title_summary_first_then_rule_expand",
                "evidence": evidence,
                "tags": card.get("tags") or [],
                "priority": int(card.get("priority") or 0),
                "memory_status": card.get("status"),
                "owner_scope": "public_core",
                "conflict_status": "none",
            }
            previous = by_card.get(str(card["id"]))
            if previous is None or (score, int(card.get("priority") or 0)) > (float(previous["score"]), int(previous.get("priority") or 0)):
                by_card[str(card["id"])] = result
        results = list(by_card.values())
        results.sort(key=lambda item: (float(item["score"]), int(item.get("priority") or 0), str(item["title"])), reverse=True)
        return results

    def _lexical_score(self, *, query: str, terms: list[str], chunk: dict[str, Any]) -> tuple[float, dict[str, Any]]:
        title = str(chunk.get("title_snapshot") or "").lower()
        summary = str(chunk.get("summary_snapshot") or "").lower()
        content = str(chunk.get("content_snapshot") or "").lower()
        q = query.strip().lower()
        if not q:
            return 0.0, {"reason": "empty_query"}
        score = 0.0
        evidence = {"title_hits": 0, "summary_hits": 0, "content_hits": 0, "exact_query_hit": False}
        if q and (q in title or q in summary):
            score += 0.65
            evidence["exact_query_hit"] = True
        elif q and q in content:
            score += 0.35
            evidence["exact_query_hit"] = True
        for term in terms:
            if term in title:
                score += 0.18
                evidence["title_hits"] += 1
            if term in summary:
                score += 0.12
                evidence["summary_hits"] += 1
            if term in content:
                score += 0.05
                evidence["content_hits"] += 1
        priority_bonus = min(0.1, max(0, int(chunk.get("memory_card", {}).get("priority") or 0)) / 1000)
        score = min(1.0, score + priority_bonus)
        return round(score, 4), evidence

    def _query_terms(self, query: str) -> list[str]:
        lowered = query.lower().strip()
        terms = [term for term in re.split(r"[^\w\u4e00-\u9fff]+", lowered) if len(term) >= 2]
        if not terms and lowered:
            terms = [lowered]
        return list(dict.fromkeys(terms))[:20]

    def _delivered_content(self, *, card: dict[str, Any], chunk: dict[str, Any], delivery_mode: str) -> str:
        if delivery_mode == "summary_only":
            return f"Public core memory: {card['title']}\nSummary: {card['summary']}\nFull content: not sent; summary_only mode."
        return f"Public core memory chunk: {card['title']}\nSummary: {card['summary']}\nChunk: {chunk['content_snapshot']}"

    def _record_retrieval_log(
        self,
        *,
        model_instance: dict[str, Any],
        request_id: str | None,
        query: str,
        decision: dict[str, Any],
        status: str,
        results: list[dict[str, Any]],
        degraded: bool,
        degraded_reason: str,
        embedding_model: dict[str, Any] | None,
    ) -> None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="memory_access_log",
                action_type="public_memory.retrieve",
                event_name="public_memory.retrieved.v1",
                actor_type="system",
                target_type="public_core_memory",
                risk_level=str(decision.get("risk_level") or "green"),
                decision=str(decision.get("decision") or "allow"),
                status=status,
                request_id=request_id,
                input_data={
                    "query_length": len(query),
                    "system_identity_type": model_instance.get("system_identity_type"),
                    "core_ai_binding": model_instance.get("core_ai_binding"),
                    "runtime_role": model_instance.get("runtime_role"),
                },
                output_data={
                    "count": len(results),
                    "card_ids": [item["memory_card_id"] for item in results],
                    "scores": {item["memory_card_id"]: item["score"] for item in results},
                    "delivery_modes": {item["memory_card_id"]: item["delivery_mode"] for item in results},
                    "degraded": degraded,
                    "degraded_reason": degraded_reason,
                    "embedding_model_key": embedding_model.get("model_key") if embedding_model else None,
                },
            )
            uow.commit()

    def _call_ollama_embedding(self, embedding_model: dict[str, Any], text: str) -> list[float]:
        if str(embedding_model.get("provider_name")) != "ollama":
            raise AppError("PTA-PUBLIC-MEMORY-EMBEDDING-1002", "Only Ollama embedding rebuild is supported in M12.", 409)
        base_url = str(embedding_model.get("provider_base_url") or "http://127.0.0.1:11434")
        model_name = str(embedding_model.get("provider_model_id") or embedding_model.get("model_key") or "")
        if not model_name:
            raise AppError("PTA-PUBLIC-MEMORY-EMBEDDING-1003", "Embedding provider model id is missing.", 409)
        try:
            parsed = post_json(join_url(base_url, "/api/embed"), payload={"model": model_name, "input": text}, api_key=None, timeout_seconds=15.0)
        except ProviderError:
            try:
                parsed = post_json(join_url(base_url, "/api/embeddings"), payload={"model": model_name, "prompt": text}, api_key=None, timeout_seconds=15.0)
            except ProviderError as exc:
                raise AppError("PTA-PUBLIC-MEMORY-EMBEDDING-1004", "Embedding model call failed; vectors were not faked.", 503) from exc
        vector: Any = None
        embeddings = parsed.get("embeddings")
        if isinstance(embeddings, list) and embeddings and isinstance(embeddings[0], list):
            vector = embeddings[0]
        elif isinstance(parsed.get("embedding"), list):
            vector = parsed.get("embedding")
        if not isinstance(vector, list) or not vector or not all(isinstance(item, (int, float)) and math.isfinite(float(item)) for item in vector):
            raise AppError("PTA-PUBLIC-MEMORY-EMBEDDING-1005", "Embedding provider returned an invalid vector.", 502)
        return [float(item) for item in vector]

    def _embedding_model_snapshot(self, embedding_model: dict[str, Any] | None) -> dict[str, Any] | None:
        if embedding_model is None:
            return None
        return {
            "id": embedding_model["id"],
            "model_key": embedding_model["model_key"],
            "provider_name": embedding_model["provider_name"],
            "provider_model_id": embedding_model.get("provider_model_id"),
            "version_label": embedding_model["version_label"],
            "distance_metric": embedding_model["distance_metric"],
            "status": embedding_model["status"],
        }

    def _require_public_core_card(self, card: dict[str, Any]) -> None:
        if str(card.get("owner_scope")) != "public_core":
            raise AppError("PTA-PUBLIC-MEMORY-1000", "This operation only accepts public_core memory cards.", 400)
