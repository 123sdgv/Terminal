"""M11 Space/Object local memory card service."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.policy_service import PolicyService
from private_ai_terminal.services.space_service import WORK_OBJECT_TYPES

OWNER_SCOPES = {"object", "cabinet", "app_room", "public_core"}
MEMORY_STATUSES = {"candidate", "active", "archived", "deprecated", "conflicted"}
LOCAL_CONTEXT_STATUSES = ["active"]


class MemoryService:
    """Coordinates local memory card reads, candidate writes, and pending formal mutations."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._policy = PolicyService(settings)

    def resolve_scope(self, *, space_id: str | None, object_id: str | None = None) -> dict[str, Any]:
        """Resolve current app_room/cabinet/object through the backend-owned space tree."""

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            current_space = uow.spaces.get(space_id) if space_id else None
            explicit_object = uow.spaces.get(object_id) if object_id else None
            if space_id and current_space is None:
                raise AppError("PTA-MEMORY-SPACE-0404", "Memory scope Space was not found.", 404)
            if object_id and explicit_object is None:
                raise AppError("PTA-MEMORY-OBJECT-0404", "Memory scope Object was not found.", 404)
            space_for_chain = explicit_object or current_space
            ancestors = self._ancestor_chain(uow, space_for_chain)
            uow.commit()
        resolved_object = None
        if explicit_object is not None:
            if str(explicit_object["space_type"]) not in WORK_OBJECT_TYPES:
                raise AppError("PTA-MEMORY-1001", "object_id must point to an Object-like Space.", 400)
            resolved_object = explicit_object
        elif current_space is not None and str(current_space["space_type"]) in WORK_OBJECT_TYPES:
            resolved_object = current_space
        cabinet = self._first_by_type(ancestors, "cabinet")
        app_room = self._first_by_type(ancestors, "app_room")
        return {
            "current_space": current_space,
            "current_object": resolved_object,
            "cabinet": cabinet,
            "app_room": app_room,
            "ancestor_ids": [item["id"] for item in ancestors],
        }

    def create_candidate(
        self,
        *,
        owner_scope: str,
        title: str,
        summary: str,
        content: str = "",
        owner_space_id: str | None = None,
        owner_object_id: str | None = None,
        card_type: str = "note",
        tags: list[str] | None = None,
        priority: int = 0,
        confidence: float | None = None,
        source_space_id: str | None = None,
        source_conversation_id: str | None = None,
        source_message_id: str | None = None,
        created_by_actor_type: str = "system",
        created_by_actor_id: str | None = None,
        created_by_model_instance_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_title_summary(title, summary)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            assert uow.audit_logs is not None
            resolved = self._validate_owner(uow, owner_scope=owner_scope, owner_space_id=owner_space_id, owner_object_id=owner_object_id)
            card = uow.memories.create_card(
                owner_scope=owner_scope,
                owner_space_id=resolved["owner_space_id"],
                owner_object_id=resolved["owner_object_id"],
                title=title,
                summary=summary,
                content=content,
                status="candidate",
                card_type=card_type,
                tags=tags or [],
                visibility="public_core_shell" if owner_scope == "public_core" else "local",
                priority=priority,
                confidence=confidence,
                source_space_id=source_space_id,
                source_conversation_id=source_conversation_id,
                source_message_id=source_message_id,
                created_by_actor_type=created_by_actor_type,
                created_by_actor_id=created_by_actor_id,
                created_by_model_instance_id=created_by_model_instance_id,
                metadata={"status_forced_by_backend": "candidate", **(metadata or {})},
            )
            if source_conversation_id:
                uow.memories.create_link(
                    memory_card_id=str(card["id"]),
                    link_type="source",
                    target_type="conversations",
                    target_id=source_conversation_id,
                    snapshot_title=title,
                    snapshot_summary=summary,
                )
            if source_message_id:
                uow.memories.create_link(
                    memory_card_id=str(card["id"]),
                    link_type="source",
                    target_type="messages",
                    target_id=source_message_id,
                    snapshot_title=title,
                    snapshot_summary=summary,
                )
            uow.audit_logs.insert_event(
                log_type="memory_write_log",
                action_type="memory.card.create_candidate",
                event_name="memory.card.candidate.created.v1",
                actor_type=created_by_actor_type,
                actor_id=created_by_actor_id,
                target_type="memory_cards",
                target_id=str(card["id"]),
                scope_space_id=resolved["owner_space_id"] or source_space_id,
                object_id=resolved["owner_object_id"],
                risk_level="green",
                status="success",
                request_id=request_id,
                after=self._public_card(card),
                metadata={"owner_scope": owner_scope},
            )
            uow.commit()
        return card

    def get_card(self, card_id: str, *, include_links: bool = False) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            card = uow.memories.get_card(card_id)
            if card is not None and include_links:
                card["links"] = uow.memories.list_links(card_id)
            uow.commit()
        if card is None:
            raise AppError("PTA-MEMORY-0404", "Memory card not found.", 404)
        return card

    def list_cards(
        self,
        *,
        space_id: str | None = None,
        object_id: str | None = None,
        owner_scope: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        statuses = self._parse_status(status)
        scope = self.resolve_scope(space_id=space_id, object_id=object_id) if (space_id or object_id) else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            cards: list[dict[str, Any]] = []
            if owner_scope:
                self._validate_owner_scope_value(owner_scope)
                owner_space_id, owner_object_id = self._ids_for_scope(scope, owner_scope) if scope else (None, None)
                if scope and owner_scope in {"object", "cabinet", "app_room"} and not (owner_space_id or owner_object_id):
                    cards = []
                else:
                    cards = uow.memories.list_cards(
                        owner_scope=owner_scope,
                        owner_space_id=owner_space_id,
                        owner_object_id=owner_object_id,
                        statuses=statuses,
                        include_public_core=owner_scope == "public_core",
                        limit=limit,
                        offset=offset,
                    )
            elif scope:
                cards = self._list_scope_cards(uow, scope=scope, statuses=statuses, memory_mode=3, limit=limit)
            else:
                cards = uow.memories.list_cards(statuses=statuses, limit=limit, offset=offset)
            uow.commit()
        return {
            "memory_cards": cards,
            "scope_resolution": self._compact_scope(scope),
            "allowed_actions": self._allowed_actions(),
        }

    def search_cards(
        self,
        *,
        query: str,
        space_id: str | None = None,
        object_id: str | None = None,
        status: str | None = "active",
        limit: int = 50,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not query.strip():
            raise AppError("PTA-MEMORY-1002", "Search query cannot be empty.", 400)
        statuses = self._parse_status(status)
        scope = self.resolve_scope(space_id=space_id, object_id=object_id) if (space_id or object_id) else None
        results: list[dict[str, Any]] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            assert uow.audit_logs is not None
            if scope:
                for owner_scope in ("object", "cabinet", "app_room"):
                    owner_space_id, owner_object_id = self._ids_for_scope(scope, owner_scope)
                    if not owner_space_id and not owner_object_id:
                        continue
                    results.extend(
                        uow.memories.search_cards(
                            query=query,
                            owner_scope=owner_scope,
                            owner_space_id=owner_space_id,
                            owner_object_id=owner_object_id,
                            statuses=statuses,
                            limit=limit,
                        )
                    )
            else:
                results = uow.memories.search_cards(query=query, statuses=statuses, limit=limit)
            deduped = self._dedupe(results)[: max(1, min(limit, 200))]
            uow.audit_logs.insert_event(
                log_type="memory_access_log",
                action_type="memory.card.search",
                event_name="memory.card.search.v1",
                actor_type="user",
                target_type="memory_cards",
                scope_space_id=space_id,
                object_id=object_id,
                risk_level="green",
                status="success",
                request_id=request_id,
                input_data={"query": query, "status": status},
                output_data={"count": len(deduped), "card_ids": [item["id"] for item in deduped]},
            )
            uow.commit()
        return {"memory_cards": deduped, "scope_resolution": self._compact_scope(scope)}

    def get_full_content(
        self,
        card_id: str,
        *,
        actor_type: str = "user",
        actor_id: str | None = None,
        model_instance_id: str | None = None,
        system_identity_type: str | None = None,
        core_ai_binding: str | None = None,
        runtime_role: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        card = self.get_card(card_id, include_links=True)
        resource_type = "public_core_memory" if card["owner_scope"] == "public_core" else "memory_cards"
        operation = "memory_card.read_full"
        if card["owner_scope"] == "public_core":
            operation = "read_full"
        elif system_identity_type in {"room_external_model", "tool_model", "compression_worker", "none"}:
            operation = "external_model.read_object_memory"
        decision = self._policy.decide(
            resource_type=resource_type,
            resource_id=card_id,
            operation=operation,
            actor_type=actor_type,
            actor_id=actor_id,
            model_instance_id=model_instance_id,
            system_identity_type=system_identity_type,
            core_ai_binding=core_ai_binding,
            runtime_role=runtime_role,
            scope_space_id=card.get("owner_space_id") or card.get("owner_object_id"),
            request_id=request_id,
            metadata={"delivery_mode": "full_content", "owner_scope": card["owner_scope"]},
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="memory_access_log",
                action_type="memory.card.read_full",
                event_name="memory.card.full_content.expanded.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type=resource_type,
                target_id=card_id,
                scope_space_id=card.get("owner_space_id"),
                object_id=card.get("owner_object_id"),
                risk_level=str(decision["risk_level"]),
                decision=str(decision["decision"]),
                status="success" if decision["decision"] != "deny" else "blocked",
                request_id=request_id,
                output_data={"delivery_mode": "full_content", "requires_confirmation": decision["requires_confirmation"]},
            )
            uow.commit()
        if decision["decision"] == "deny":
            raise AppError("PTA-MEMORY-0403", "Memory full-content read was denied by policy.", 403)
        return {"memory_card": card, "policy_decision": decision, "requires_confirmation": bool(decision["requires_confirmation"])}

    def propose_activate(self, *, card_id: str, actor_type: str = "user", actor_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        card = self.get_card(card_id)
        if card["status"] != "candidate":
            raise AppError("PTA-MEMORY-1003", "Only candidate memory cards can be activated.", 409)
        return PendingChangeService(self._settings).propose_change(
            change_type="memory_card.activate_candidate",
            target_type="memory_cards",
            target_id=card_id,
            operation="memory_card.activate_candidate",
            scope_space_id=card.get("owner_space_id") or card.get("owner_object_id"),
            actor_type=actor_type,
            actor_id=actor_id,
            before=self._public_card(card),
            proposed_after={**self._public_card(card), "status": "active"},
            apply_payload={"memory_card_id": card_id, "to_status": "active"},
            idempotency_key=f"memory.activate:{card_id}:{card['version']}",
            metadata={"owner_scope": card["owner_scope"]},
            request_id=request_id,
        )

    def propose_archive(self, *, card_id: str, reason: str = "", actor_type: str = "user", actor_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        card = self.get_card(card_id)
        if card["status"] == "archived":
            raise AppError("PTA-MEMORY-1004", "Memory card is already archived.", 409)
        return PendingChangeService(self._settings).propose_change(
            change_type="memory_card.archive",
            target_type="memory_cards",
            target_id=card_id,
            operation="memory_card.archive",
            scope_space_id=card.get("owner_space_id") or card.get("owner_object_id"),
            actor_type=actor_type,
            actor_id=actor_id,
            before=self._public_card(card),
            proposed_after={**self._public_card(card), "status": "archived"},
            apply_payload={"memory_card_id": card_id, "to_status": "archived", "reason": reason},
            idempotency_key=f"memory.archive:{card_id}:{card['version']}:{reason}",
            metadata={"owner_scope": card["owner_scope"], "reason": reason},
            request_id=request_id,
        )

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
        card = self.get_card(card_id)
        if card["status"] not in {"active", "candidate", "conflicted"}:
            raise AppError("PTA-MEMORY-1005", "Only active, candidate, or conflicted memory cards can be updated.", 409)
        proposed = self._public_card(card)
        if title is not None:
            proposed["title"] = title
        if summary is not None:
            proposed["summary"] = summary
        if content is not None:
            proposed["content"] = content
        if card_type is not None:
            proposed["card_type"] = card_type
        if tags is not None:
            proposed["tags"] = tags
        return PendingChangeService(self._settings).propose_change(
            change_type="memory_card.update",
            target_type="memory_cards",
            target_id=card_id,
            operation="memory_card.update",
            scope_space_id=card.get("owner_space_id") or card.get("owner_object_id"),
            actor_type=actor_type,
            actor_id=actor_id,
            before=self._public_card(card),
            proposed_after=proposed,
            apply_payload={"memory_card_id": card_id, "updates": proposed},
            idempotency_key=f"memory.update:{card_id}:{card['version']}:{hash(str(proposed))}",
            metadata={"owner_scope": card["owner_scope"]},
            request_id=request_id,
        )

    def propose_promote(
        self,
        *,
        card_id: str,
        actor_type: str = "user",
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        card = self.get_card(card_id)
        if card["status"] != "active":
            raise AppError("PTA-MEMORY-1006", "Only active local memory can be promoted.", 409)
        proposed_shell = {
            "owner_scope": "public_core",
            "status": "candidate",
            "title": card["title"],
            "summary": card["summary"],
            "content": card["content"],
            "card_type": card["card_type"],
            "tags": card["tags"],
            "visibility": "public_core_shell",
            "source_memory_card_id": card_id,
        }
        return PendingChangeService(self._settings).propose_change(
            change_type="memory_card.promote_to_public_core_shell",
            target_type="memory_cards",
            target_id=card_id,
            operation="memory_card.promote_to_public_core_shell",
            scope_space_id=card.get("owner_space_id") or card.get("owner_object_id"),
            actor_type=actor_type,
            actor_id=actor_id,
            before=self._public_card(card),
            proposed_after=proposed_shell,
            apply_payload={"source_memory_card_id": card_id, "public_core_shell": proposed_shell},
            idempotency_key=f"memory.promote_public_core_shell:{card_id}:{card['version']}",
            metadata={"owner_scope": card["owner_scope"], "m11_public_core_is_shell_only": True},
            request_id=request_id,
        )

    def context_cards_for_scope(
        self,
        *,
        space_id: str | None,
        object_id: str | None,
        memory_mode: int,
        limit_per_scope: int = 8,
    ) -> dict[str, Any]:
        scope = self.resolve_scope(space_id=space_id, object_id=object_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.memories is not None
            cards = self._list_scope_cards(uow, scope=scope, statuses=LOCAL_CONTEXT_STATUSES, memory_mode=memory_mode, limit=limit_per_scope)
            uow.commit()
        return {"cards": cards, "scope_resolution": self._compact_scope(scope)}

    def _list_scope_cards(
        self,
        uow: SQLiteUnitOfWork,
        *,
        scope: dict[str, Any],
        statuses: list[str] | None,
        memory_mode: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        assert uow.memories is not None
        if memory_mode <= 0:
            return []
        cards: list[dict[str, Any]] = []
        if scope.get("current_object") is not None:
            cards.extend(
                uow.memories.list_cards(
                    owner_scope="object",
                    owner_object_id=str(scope["current_object"]["id"]),
                    statuses=statuses,
                    limit=limit,
                )
            )
        if memory_mode >= 2:
            if scope.get("cabinet") is not None:
                cards.extend(
                    uow.memories.list_cards(
                        owner_scope="cabinet",
                        owner_space_id=str(scope["cabinet"]["id"]),
                        statuses=statuses,
                        limit=limit,
                    )
                )
            if scope.get("app_room") is not None:
                cards.extend(
                    uow.memories.list_cards(
                        owner_scope="app_room",
                        owner_space_id=str(scope["app_room"]["id"]),
                        statuses=statuses,
                        limit=limit,
                    )
                )
        return self._dedupe(cards)

    def _ids_for_scope(self, scope: dict[str, Any] | None, owner_scope: str) -> tuple[str | None, str | None]:
        if not scope:
            return None, None
        if owner_scope == "object" and scope.get("current_object"):
            return None, str(scope["current_object"]["id"])
        if owner_scope == "cabinet" and scope.get("cabinet"):
            return str(scope["cabinet"]["id"]), None
        if owner_scope == "app_room" and scope.get("app_room"):
            return str(scope["app_room"]["id"]), None
        return None, None

    def _validate_owner(self, uow: SQLiteUnitOfWork, *, owner_scope: str, owner_space_id: str | None, owner_object_id: str | None) -> dict[str, str | None]:
        assert uow.spaces is not None
        self._validate_owner_scope_value(owner_scope)
        if owner_scope == "object":
            if not owner_object_id:
                raise AppError("PTA-MEMORY-1007", "Object-scoped memory requires owner_object_id.", 400)
            obj = uow.spaces.get(owner_object_id)
            if obj is None or str(obj["space_type"]) not in WORK_OBJECT_TYPES:
                raise AppError("PTA-MEMORY-1008", "owner_object_id must point to an Object-like Space.", 400)
            return {"owner_space_id": None, "owner_object_id": owner_object_id}
        if owner_scope in {"cabinet", "app_room"}:
            if not owner_space_id:
                raise AppError("PTA-MEMORY-1009", f"{owner_scope} memory requires owner_space_id.", 400)
            space = uow.spaces.get(owner_space_id)
            if space is None or str(space["space_type"]) != owner_scope:
                raise AppError("PTA-MEMORY-1010", f"owner_space_id must point to a {owner_scope} Space.", 400)
            return {"owner_space_id": owner_space_id, "owner_object_id": None}
        return {"owner_space_id": owner_space_id, "owner_object_id": None}

    def _ancestor_chain(self, uow: SQLiteUnitOfWork, space: dict[str, Any] | None) -> list[dict[str, Any]]:
        assert uow.spaces is not None
        chain: list[dict[str, Any]] = []
        current = space
        seen: set[str] = set()
        while current is not None and str(current["id"]) not in seen:
            seen.add(str(current["id"]))
            chain.append(current)
            parent_id = current.get("parent_id")
            current = uow.spaces.get(str(parent_id)) if parent_id else None
        return chain

    def _first_by_type(self, chain: list[dict[str, Any]], space_type: str) -> dict[str, Any] | None:
        return next((item for item in chain if str(item["space_type"]) == space_type), None)

    def _validate_title_summary(self, title: str, summary: str) -> None:
        if not title.strip():
            raise AppError("PTA-MEMORY-1011", "Memory card title cannot be empty.", 400)
        if not summary.strip():
            raise AppError("PTA-MEMORY-1012", "Memory card summary cannot be empty.", 400)

    def _validate_owner_scope_value(self, owner_scope: str) -> None:
        if owner_scope not in OWNER_SCOPES:
            raise AppError("PTA-MEMORY-1013", "Invalid memory owner_scope.", 400)

    def _parse_status(self, status: str | None) -> list[str] | None:
        if not status:
            return None
        statuses = [item.strip() for item in status.split(",") if item.strip()]
        unknown = sorted(set(statuses) - MEMORY_STATUSES)
        if unknown:
            raise AppError("PTA-MEMORY-1014", "Invalid memory status filter.", 400, {"status": unknown})
        return statuses

    def _dedupe(self, cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for card in cards:
            card_id = str(card["id"])
            if card_id not in seen:
                seen.add(card_id)
                deduped.append(card)
        return deduped

    def _compact_scope(self, scope: dict[str, Any] | None) -> dict[str, Any]:
        if not scope:
            return {}
        return {
            "current_space_id": scope.get("current_space", {}).get("id") if scope.get("current_space") else None,
            "current_object_id": scope.get("current_object", {}).get("id") if scope.get("current_object") else None,
            "cabinet_id": scope.get("cabinet", {}).get("id") if scope.get("cabinet") else None,
            "app_room_id": scope.get("app_room", {}).get("id") if scope.get("app_room") else None,
        }

    def _allowed_actions(self) -> dict[str, Any]:
        return {
            "create_candidate": True,
            "activate_candidate_requires_pending_change": True,
            "update_requires_pending_change": True,
            "archive_requires_pending_change": True,
            "promote_public_core_shell_requires_pending_change": True,
            "delete_supported": False,
        }

    def _public_card(self, card: dict[str, Any]) -> dict[str, Any]:
        return {
            key: card.get(key)
            for key in (
                "id",
                "owner_scope",
                "owner_space_id",
                "owner_object_id",
                "card_type",
                "status",
                "title",
                "summary",
                "content",
                "tags",
                "visibility",
                "priority",
                "confidence",
                "version",
            )
        }
