"""M14 Reference Bridge service: authorized snapshots, not memory merge."""

from __future__ import annotations

import hashlib
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import to_json_text, utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.pending_change_service import PendingChangeService
from private_ai_terminal.services.policy_service import PolicyService

CORE_AI_BINDINGS = {"gemini", "gpt", "claude", "grok"}
LIFECYCLES = {"one_turn", "session", "persistent"}
DIRECTIONS = {"source_to_target", "target_to_source", "bidirectional"}
GRANULARITIES = {
    "title_only",
    "summary",
    "selected_cards",
    "selected_messages",
    "selected_segments",
    "document_excerpt",
    "full_summary",
    "profile",
}
WRITEBACK_POLICIES = {"suggest_only", "pending_change_only", "disabled"}
FORBIDDEN_BRIDGE_SOURCE_TYPES = {"public_core_memory", "public_core", "private_notebook", "core_ai_notebook"}
MAX_BRIDGE_DEPTH = 2


class ReferenceBridgeService:
    """Creates, resolves, and audits Reference Bridges without copying formal memory."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._policy = PolicyService(settings)

    def create_bridge(
        self,
        *,
        source_type: str,
        source_id: str | None,
        target_type: str,
        target_id: str | None,
        granularity: str,
        source_locator: dict[str, Any] | None = None,
        target_locator: dict[str, Any] | None = None,
        direction: str = "source_to_target",
        allowed_core_ai_bindings: list[str] | None = None,
        allowed_model_instance_ids: list[str] | None = None,
        lifecycle: str = "session",
        expires_at: str | None = None,
        auto_update: bool = False,
        writeback_policy: str = "suggest_only",
        actor_type: str = "user",
        actor_id: str | None = None,
        model_instance_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
        created_via_pending_change_id: str | None = None,
        force_active: bool = False,
    ) -> dict[str, Any]:
        self._validate_bridge_input(
            source_type=source_type,
            target_type=target_type,
            direction=direction,
            granularity=granularity,
            lifecycle=lifecycle,
            auto_update=auto_update,
            writeback_policy=writeback_policy,
            allowed_core_ai_bindings=allowed_core_ai_bindings or [],
        )
        snapshot = self._build_snapshot(
            source_type=source_type,
            source_id=source_id,
            source_locator=source_locator or {},
            granularity=granularity,
            request_id=request_id,
        )
        snapshot_hash = self._hash(snapshot)
        snapshot_source_version = str(snapshot.get("source_version") or snapshot.get("source_updated_at") or snapshot_hash)
        proposed = {
            "source_type": source_type,
            "source_id": source_id,
            "source_locator": source_locator or {},
            "target_type": target_type,
            "target_id": target_id,
            "target_locator": target_locator or {},
            "direction": direction,
            "granularity": granularity,
            "snapshot": snapshot,
            "snapshot_hash": snapshot_hash,
            "snapshot_source_version": snapshot_source_version,
            "allowed_core_ai_bindings": allowed_core_ai_bindings or [],
            "allowed_model_instance_ids": allowed_model_instance_ids or [],
            "lifecycle": lifecycle,
            "status": "active",
            "auto_update": auto_update,
            "writeback_policy": writeback_policy,
            "expires_at": expires_at,
            "created_by_actor_type": actor_type,
            "created_by_actor_id": actor_id,
            "created_by_model_instance_id": model_instance_id,
            "created_via_pending_change_id": created_via_pending_change_id,
            "metadata": {"m14_reference_bridge": True, **(metadata or {})},
        }
        model = self._model_snapshot(model_instance_id)
        policy = self._policy.decide(
            resource_type="reference_bridges",
            operation="reference_bridge.persist" if lifecycle == "persistent" else "reference_bridge.create",
            actor_type=actor_type,
            actor_id=actor_id,
            model_instance_id=model_instance_id,
            system_identity_type=model.get("system_identity_type") if model else None,
            core_ai_binding=model.get("core_ai_binding") if model else None,
            runtime_role=model.get("runtime_role") if model else None,
            scope_space_id=target_id if target_type == "space" else None,
            request_id=request_id,
            metadata={
                "source_type": source_type,
                "target_type": target_type,
                "granularity": granularity,
                "lifecycle": lifecycle,
                "auto_update": auto_update,
                "allowed_model_instance_ids": allowed_model_instance_ids or [],
                "writeback_policy": writeback_policy,
            },
        )
        if policy["decision"] == "deny":
            raise AppError("PTA-BRIDGE-0403", "Reference Bridge creation was denied by policy.", 403, details=policy)
        if lifecycle == "persistent" and not force_active:
            proposal = PendingChangeService(self._settings).propose_change(
                change_type="reference_bridge.persist",
                target_type="reference_bridges",
                operation="reference_bridge.persist",
                target_id=None,
                scope_space_id=target_id if target_type == "space" else None,
                actor_type=actor_type,
                actor_id=actor_id,
                system_identity_type=model.get("system_identity_type") if model else None,
                core_ai_binding=model.get("core_ai_binding") if model else None,
                runtime_role=model.get("runtime_role") if model else None,
                model_instance_id=model_instance_id,
                idempotency_key=str((metadata or {}).get("idempotency_key") or ""),
                expires_at=expires_at,
                before={},
                proposed_after=proposed,
                apply_payload=proposed,
                metadata={"source": "reference_bridge.create", "requires_persistent_confirmation": True},
                request_id=request_id,
            )
            self._log(
                action_type="reference_bridge_create",
                event_name="reference_bridge.create.pending.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_id=str(proposal["pending_change"]["id"]),
                status="pending",
                risk_level="yellow",
                request_id=request_id,
                output_data={"pending_change_id": proposal["pending_change"]["id"], "snapshot_hash": snapshot_hash},
            )
            return {"reference_bridge": None, "pending_change": proposal["pending_change"], "policy_decision": policy}
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridges is not None
            bridge = uow.reference_bridges.create(**proposed)
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="reference_bridge_log",
                action_type="reference_bridge_create",
                event_name="reference_bridge.created.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="reference_bridges",
                target_id=str(bridge["id"]),
                scope_space_id=target_id if target_type == "space" else None,
                risk_level="green" if lifecycle != "persistent" else "yellow",
                decision="allow" if lifecycle != "persistent" else "confirm",
                status="success",
                reason="Reference Bridge created as an authorized snapshot, not a memory merge.",
                request_id=request_id,
                output_data={"bridge_id": bridge["id"], "snapshot_hash": bridge["snapshot_hash"]},
                metadata={"granularity": granularity, "lifecycle": lifecycle, "auto_update": auto_update},
            )
            uow.commit()
        return {"reference_bridge": bridge, "pending_change": None, "policy_decision": policy}

    def list_bridges(
        self,
        *,
        source_type: str | None = None,
        source_id: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        status: str | None = None,
        lifecycle: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridges is not None
            bridges = uow.reference_bridges.list(
                source_type=source_type,
                source_id=source_id,
                target_type=target_type,
                target_id=target_id,
                status=status,
                lifecycle=lifecycle,
                limit=limit,
                offset=offset,
            )
            uow.commit()
        return {"reference_bridges": bridges}

    def get_bridge(self, bridge_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridges is not None
            bridge = uow.reference_bridges.get(bridge_id)
            uow.commit()
        if bridge is None:
            raise AppError("PTA-BRIDGE-0404", "Reference Bridge not found.", 404)
        return {"reference_bridge": bridge}

    def revoke_bridge(
        self,
        *,
        bridge_id: str,
        actor_type: str = "user",
        actor_id: str | None = None,
        reason: str = "",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridges is not None
            before = uow.reference_bridges.require(bridge_id)
            after = uow.reference_bridges.revoke(bridge_id, actor_type=actor_type, actor_id=actor_id, reason=reason)
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="reference_bridge_log",
                action_type="reference_bridge_revoke",
                event_name="reference_bridge.revoked.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="reference_bridges",
                target_id=bridge_id,
                scope_space_id=after["target_id"] if after["target_type"] == "space" else None,
                risk_level="yellow" if before["lifecycle"] == "persistent" else "green",
                decision="confirm" if before["lifecycle"] == "persistent" else "allow",
                status="success",
                reason=reason or "Reference Bridge revoked; new context builds must not use it.",
                request_id=request_id,
                before=before,
                after=after,
            )
            uow.commit()
        return {"reference_bridge": after}

    def expand_bridge(
        self,
        *,
        bridge_id: str,
        model_instance_id: str | None = None,
        actor_type: str = "user",
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        bridge = self._active_bridge_for_read(bridge_id=bridge_id, model_instance_id=model_instance_id, request_id=request_id)
        self._log(
            action_type="reference_bridge_expand",
            event_name="reference_bridge.expanded.v1",
            actor_type=actor_type,
            actor_id=actor_id,
            target_id=bridge_id,
            status="success",
            risk_level="green",
            request_id=request_id,
            output_data={"bridge_id": bridge_id, "snapshot_hash": bridge["snapshot_hash"], "granularity": bridge["granularity"]},
        )
        return {"reference_bridge": bridge, "snapshot": bridge["snapshot"]}

    def writeback_suggest(
        self,
        *,
        bridge_id: str,
        suggestion: dict[str, Any],
        actor_type: str = "user",
        actor_id: str | None = None,
        model_instance_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        bridge = self._active_bridge_for_read(bridge_id=bridge_id, model_instance_id=model_instance_id, request_id=request_id)
        if bridge["writeback_policy"] == "disabled":
            raise AppError("PTA-BRIDGE-1008", "Writeback suggestions are disabled for this bridge.", 409)
        if bridge["writeback_policy"] == "pending_change_only":
            pending = PendingChangeService(self._settings).propose_change(
                change_type="reference_bridge.writeback_suggestion",
                target_type="reference_bridges",
                operation="reference_bridge.writeback_suggest",
                target_id=bridge_id,
                scope_space_id=bridge["target_id"] if bridge["target_type"] == "space" else None,
                actor_type=actor_type,
                actor_id=actor_id,
                model_instance_id=model_instance_id,
                before={"bridge_snapshot_hash": bridge["snapshot_hash"]},
                proposed_after={"suggestion": suggestion, "no_auto_writeback": True},
                apply_payload={"bridge_id": bridge_id, "suggestion": suggestion, "apply_is_disabled": True},
                metadata={"writeback_policy": bridge["writeback_policy"]},
                request_id=request_id,
            )["pending_change"]
        else:
            pending = None
        self._log(
            action_type="reference_bridge_writeback_suggest",
            event_name="reference_bridge.writeback_suggested.v1",
            actor_type=actor_type,
            actor_id=actor_id,
            target_id=bridge_id,
            status="success",
            risk_level="yellow" if pending else "green",
            request_id=request_id,
            input_data={"suggestion": suggestion},
            output_data={"pending_change_id": pending["id"] if pending else None, "auto_writeback": False},
        )
        return {"suggestion": suggestion, "pending_change": pending, "auto_writeback": False}

    def refresh_snapshot(
        self,
        *,
        bridge_id: str,
        actor_type: str = "system",
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridges is not None
            bridge = uow.reference_bridges.require(bridge_id)
            if not bridge["auto_update"]:
                raise AppError("PTA-BRIDGE-1009", "Only auto_update=true bridges may refresh snapshots.", 409)
            before = bridge
            snapshot = self._build_snapshot(
                source_type=str(bridge["source_type"]),
                source_id=bridge.get("source_id"),
                source_locator=bridge.get("source_locator") or {},
                granularity=str(bridge["granularity"]),
                request_id=request_id,
            )
            after = uow.reference_bridges.refresh_snapshot(
                bridge_id,
                snapshot=snapshot,
                snapshot_hash=self._hash(snapshot),
                snapshot_source_version=str(snapshot.get("source_version") or snapshot.get("source_updated_at") or ""),
            )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="reference_bridge_log",
                action_type="reference_bridge_read",
                event_name="reference_bridge.snapshot_refreshed.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="reference_bridges",
                target_id=bridge_id,
                risk_level="yellow",
                decision="confirm",
                status="success",
                reason="auto_update=true bridge refreshed snapshot and logged the change.",
                request_id=request_id,
                before={"snapshot_hash": before["snapshot_hash"]},
                after={"snapshot_hash": after["snapshot_hash"]},
            )
            uow.commit()
        return {"reference_bridge": after}

    def resolve_for_context(
        self,
        *,
        target_type: str,
        target_id: str | None,
        model_instance: dict[str, Any],
        requested_bridge_ids: list[str] | None = None,
        request_id: str | None = None,
        depth: int = 1,
        visited_bridge_ids: set[str] | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        if depth > MAX_BRIDGE_DEPTH:
            return []
        visited = visited_bridge_ids or set()
        now = utc_now()
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridges is not None
            bridges = uow.reference_bridges.list_active_for_target(
                target_type=target_type,
                target_id=target_id,
                bridge_ids=requested_bridge_ids,
                now=now,
                limit=limit,
            )
            uow.commit()
        resolved: list[dict[str, Any]] = []
        for bridge in bridges:
            bridge_id = str(bridge["id"])
            if bridge_id in visited:
                self._log(
                    action_type="reference_bridge_expand",
                    event_name="reference_bridge.expand.blocked_cycle.v1",
                    target_id=bridge_id,
                    status="blocked",
                    risk_level="red",
                    request_id=request_id,
                    reason="Reference Bridge cycle detected.",
                )
                continue
            if not self._model_can_read_bridge(bridge, model_instance):
                continue
            if bridge["auto_update"]:
                try:
                    bridge = self.refresh_snapshot(bridge_id=bridge_id, request_id=request_id)["reference_bridge"]
                except AppError:
                    bridge = bridge
            self._log(
                action_type="reference_bridge_read",
                event_name="reference_bridge.read_for_context.v1",
                target_id=bridge_id,
                status="success",
                risk_level="green",
                request_id=request_id,
                output_data={"snapshot_hash": bridge["snapshot_hash"], "send_granularity": bridge["granularity"]},
            )
            resolved.append(
                {
                    "bridge": bridge,
                    "content": self._snapshot_content_for_context(bridge),
                    "depth": depth,
                }
            )
        return resolved

    def create_from_pending_payload(
        self,
        *,
        payload: dict[str, Any],
        pending_change_id: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return self.create_bridge(
            source_type=str(payload["source_type"]),
            source_id=payload.get("source_id"),
            source_locator=payload.get("source_locator") or {},
            target_type=str(payload["target_type"]),
            target_id=payload.get("target_id"),
            target_locator=payload.get("target_locator") or {},
            direction=str(payload.get("direction") or "source_to_target"),
            granularity=str(payload["granularity"]),
            allowed_core_ai_bindings=list(payload.get("allowed_core_ai_bindings") or []),
            allowed_model_instance_ids=list(payload.get("allowed_model_instance_ids") or []),
            lifecycle=str(payload.get("lifecycle") or "persistent"),
            expires_at=payload.get("expires_at"),
            auto_update=bool(payload.get("auto_update") or False),
            writeback_policy=str(payload.get("writeback_policy") or "suggest_only"),
            actor_type=str(payload.get("created_by_actor_type") or "system"),
            actor_id=payload.get("created_by_actor_id"),
            model_instance_id=payload.get("created_by_model_instance_id"),
            metadata=payload.get("metadata") or {},
            request_id=request_id,
            created_via_pending_change_id=pending_change_id,
            force_active=True,
        )["reference_bridge"]

    def _active_bridge_for_read(self, *, bridge_id: str, model_instance_id: str | None, request_id: str | None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridges is not None
            bridge = uow.reference_bridges.get(bridge_id)
            uow.commit()
        if bridge is None:
            raise AppError("PTA-BRIDGE-0404", "Reference Bridge not found.", 404)
        if bridge["status"] != "active":
            raise AppError("PTA-BRIDGE-0403", "Reference Bridge is not active.", 403)
        if bridge.get("expires_at") and str(bridge["expires_at"]) <= utc_now():
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.reference_bridges is not None
                bridge = uow.reference_bridges.mark_expired(bridge_id)
                uow.commit()
            raise AppError("PTA-BRIDGE-0403", "Reference Bridge has expired.", 403)
        model = self._model_snapshot(model_instance_id)
        if model and not self._model_can_read_bridge(bridge, model):
            raise AppError("PTA-BRIDGE-0403", "Model instance is not allowed to read this Reference Bridge.", 403)
        return bridge

    def _model_snapshot(self, model_instance_id: str | None) -> dict[str, Any] | None:
        if not model_instance_id:
            return None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            model = uow.model_instances.get(model_instance_id)
            uow.commit()
        return model

    def _model_can_read_bridge(self, bridge: dict[str, Any], model_instance: dict[str, Any] | None) -> bool:
        if str(bridge.get("source_type")) in FORBIDDEN_BRIDGE_SOURCE_TYPES:
            return False
        if model_instance is None:
            return True
        identity = str(model_instance.get("system_identity_type"))
        if identity == "compression_worker":
            return False
        if identity == "core_ai":
            allowed = set(str(item) for item in bridge.get("allowed_core_ai_bindings") or [])
            return not allowed or str(model_instance.get("core_ai_binding")) in allowed
        allowed_instances = set(str(item) for item in bridge.get("allowed_model_instance_ids") or [])
        return str(model_instance.get("id")) in allowed_instances

    def _validate_bridge_input(
        self,
        *,
        source_type: str,
        target_type: str,
        direction: str,
        granularity: str,
        lifecycle: str,
        auto_update: bool,
        writeback_policy: str,
        allowed_core_ai_bindings: list[str],
    ) -> None:
        if source_type in FORBIDDEN_BRIDGE_SOURCE_TYPES or target_type in FORBIDDEN_BRIDGE_SOURCE_TYPES:
            raise AppError("PTA-BRIDGE-0403", "Reference Bridge cannot target protected public core memory or private Notebook sources.", 403)
        if direction not in DIRECTIONS:
            raise AppError("PTA-BRIDGE-1001", "Invalid Reference Bridge direction.", 400)
        if granularity not in GRANULARITIES:
            raise AppError("PTA-BRIDGE-1002", "Invalid Reference Bridge granularity.", 400)
        if lifecycle not in LIFECYCLES:
            raise AppError("PTA-BRIDGE-1003", "Invalid Reference Bridge lifecycle.", 400)
        if writeback_policy not in WRITEBACK_POLICIES or writeback_policy == "auto_apply":
            raise AppError("PTA-BRIDGE-1004", "Invalid Reference Bridge writeback_policy.", 400)
        invalid = sorted(set(allowed_core_ai_bindings) - CORE_AI_BINDINGS)
        if invalid:
            raise AppError("PTA-BRIDGE-1005", "Invalid allowed_core_ai_bindings.", 400, details={"invalid": invalid})
        if lifecycle == "one_turn" and auto_update:
            raise AppError("PTA-BRIDGE-1006", "one_turn bridges cannot use auto_update.", 400)
        if source_type == target_type and source_type and target_type:
            # Same type is allowed, but exact same object is almost always accidental. Exact ID check is done by caller data.
            return

    def _build_snapshot(
        self,
        *,
        source_type: str,
        source_id: str | None,
        source_locator: dict[str, Any],
        granularity: str,
        request_id: str | None,
    ) -> dict[str, Any]:
        if source_type in FORBIDDEN_BRIDGE_SOURCE_TYPES:
            raise AppError("PTA-BRIDGE-0403", "Protected memory layers cannot be captured by Reference Bridge.", 403)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            if source_type in {"space", "object"}:
                assert uow.spaces is not None
                if not source_id:
                    raise AppError("PTA-BRIDGE-1007", "Space/Object bridge source requires source_id.", 400)
                space = uow.spaces.get(source_id)
                if space is None:
                    raise AppError("PTA-BRIDGE-0404", "Bridge source space not found.", 404)
                snapshot = self._snapshot_from_space(space=space, granularity=granularity, locator=source_locator)
            elif source_type == "memory_card":
                assert uow.memories is not None
                if not source_id:
                    raise AppError("PTA-BRIDGE-1007", "Memory card bridge source requires source_id.", 400)
                card = uow.memories.require_card(source_id)
                if card.get("owner_scope") == "public_core":
                    raise AppError("PTA-BRIDGE-0403", "Public core memory cannot be bridged to bypass permissions.", 403)
                snapshot = self._snapshot_from_memory_card(card=card, granularity=granularity)
            elif source_type in {"conversation", "selected_messages"}:
                assert uow.conversations is not None
                message_ids = list(source_locator.get("message_ids") or [])
                if not message_ids and source_id:
                    conversation = uow.conversations.get_conversation(source_id)
                    if conversation is None:
                        raise AppError("PTA-BRIDGE-0404", "Bridge source conversation not found.", 404)
                    branch_id = str(conversation["active_branch_id"])
                    messages = uow.conversations.list_messages_for_branch(str(conversation["id"]), branch_id)
                    message_ids = [str(item["id"]) for item in messages[-10:]]
                snapshot = self._snapshot_from_messages(uow, message_ids=message_ids, granularity=granularity)
            elif source_type in {"selected_segments", "document_excerpt", "profile"}:
                snapshot = self._snapshot_from_locator(source_type=source_type, source_id=source_id, locator=source_locator, granularity=granularity)
            else:
                snapshot = self._snapshot_from_locator(source_type=source_type, source_id=source_id, locator=source_locator, granularity=granularity)
            uow.commit()
        snapshot.update(
            {
                "source_type": source_type,
                "source_id": source_id,
                "granularity": granularity,
                "captured_at": utc_now(),
                "request_id": request_id,
                "m14_snapshot_not_memory_merge": True,
            }
        )
        return snapshot

    def _snapshot_from_space(self, *, space: dict[str, Any], granularity: str, locator: dict[str, Any]) -> dict[str, Any]:
        title = str(space.get("name") or space.get("id"))
        summary = str(space.get("description") or "")
        if granularity == "title_only":
            body = f"Space title: {title}"
        elif granularity == "summary":
            body = f"Space: {title}\nSummary: {summary or 'no summary'}"
        else:
            body = "\n".join(
                [
                    f"Space: {title}",
                    f"Type: {space.get('space_type')}",
                    f"App type: {space.get('app_type')}",
                    f"Summary: {summary or 'no summary'}",
                    "Full source content: not merged; Reference Bridge snapshot only.",
                ]
            )
        return {"title": title, "summary": summary, "content": body, "source_version": str(space.get("updated_at") or space.get("created_at") or "")}

    def _snapshot_from_memory_card(self, *, card: dict[str, Any], granularity: str) -> dict[str, Any]:
        title = str(card.get("title") or card.get("id"))
        summary = str(card.get("summary") or "")
        if granularity == "title_only":
            content = f"Memory title: {title}"
        elif granularity in {"summary", "selected_cards", "full_summary", "profile"}:
            content = f"Memory card: {title}\nSummary: {summary}"
        else:
            content = f"Memory card: {title}\nSummary: {summary}\nExcerpt: {str(card.get('content') or '')[:1200]}"
        return {
            "title": title,
            "summary": summary,
            "content": content,
            "memory_card_id": card.get("id"),
            "source_version": str(card.get("version") or 1),
            "source_updated_at": card.get("updated_at"),
        }

    def _snapshot_from_messages(self, uow: SQLiteUnitOfWork, *, message_ids: list[str], granularity: str) -> dict[str, Any]:
        assert uow.conversations is not None
        messages: list[dict[str, Any]] = []
        for message_id in message_ids:
            message = uow.conversations.get_message(str(message_id))
            if message is None:
                continue
            versions = uow.conversations.list_versions(str(message["id"]))
            active = next((item for item in versions if str(item["id"]) == str(message.get("active_version_id"))), None)
            if active is None:
                continue
            text = str(active.get("content") or "")
            if granularity == "title_only":
                text = text[:80]
            elif granularity == "summary":
                text = text[:240]
            else:
                text = text[:1600]
            messages.append({"message_id": message["id"], "role": message["role"], "content": text, "version_id": active["id"]})
        content = "\n".join(f"{item['role']}: {item['content']}" for item in messages)
        return {"title": "Selected messages", "summary": f"{len(messages)} selected messages", "content": content, "messages": messages}

    def _snapshot_from_locator(self, *, source_type: str, source_id: str | None, locator: dict[str, Any], granularity: str) -> dict[str, Any]:
        title = str(locator.get("title") or source_id or source_type)
        summary = str(locator.get("summary") or locator.get("description") or "")
        content = str(locator.get("content") or locator.get("excerpt") or summary or title)
        if granularity == "title_only":
            content = title
        elif granularity == "summary":
            content = f"{title}\nSummary: {summary or content[:240]}"
        else:
            content = content[:2000]
        return {"title": title, "summary": summary, "content": content, "locator_keys": sorted(locator.keys())}

    def _snapshot_content_for_context(self, bridge: dict[str, Any]) -> str:
        snapshot = bridge.get("snapshot") or {}
        return "\n".join(
            [
                "Reference Bridge snapshot:",
                f"bridge_id={bridge['id']}",
                f"source={bridge['source_type']}:{bridge.get('source_id') or ''}",
                f"target={bridge['target_type']}:{bridge.get('target_id') or ''}",
                f"granularity={bridge['granularity']}",
                f"snapshot_hash={bridge['snapshot_hash']}",
                str(snapshot.get("content") or snapshot.get("summary") or snapshot.get("title") or ""),
            ]
        )

    def _hash(self, value: dict[str, Any]) -> str:
        return hashlib.sha256(to_json_text(value).encode("utf-8")).hexdigest()

    def _log(
        self,
        *,
        action_type: str,
        event_name: str,
        actor_type: str = "system",
        actor_id: str | None = None,
        target_id: str | None = None,
        status: str = "success",
        risk_level: str = "green",
        request_id: str | None = None,
        reason: str = "",
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
    ) -> None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="reference_bridge_log",
                action_type=action_type,
                event_name=event_name,
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="reference_bridges",
                target_id=target_id,
                risk_level=risk_level,
                decision="deny" if status == "blocked" else "allow",
                status=status,
                reason=reason,
                request_id=request_id,
                input_data=input_data,
                output_data=output_data,
            )
            uow.commit()
