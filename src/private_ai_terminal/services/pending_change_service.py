"""M07 pending change state machine and idempotent application framework."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.policy_service import PolicyService
from private_ai_terminal.services.redaction_service import RedactionService

CONFIRMATION_WINDOW_MINUTES = 30


class PendingChangeService:
    """Separates proposing a formal change from confirming and applying it."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._policy = PolicyService(settings)
        self._redaction = RedactionService()

    def propose_change(
        self,
        *,
        change_type: str,
        target_type: str,
        operation: str,
        target_id: str | None = None,
        scope_space_id: str | None = None,
        actor_type: str = "system",
        actor_id: str | None = None,
        system_identity_type: str | None = None,
        core_ai_binding: str | None = None,
        runtime_role: str | None = None,
        model_instance_id: str | None = None,
        idempotency_key: str | None = None,
        expires_at: str | None = None,
        before: dict[str, Any] | None = None,
        proposed_after: dict[str, Any] | None = None,
        apply_payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        existing = self._find_by_idempotency_key(idempotency_key)
        if existing is not None:
            return {"pending_change": existing, "idempotent_replay": True}
        decision = self._policy.decide(
            resource_type=target_type,
            resource_id=target_id,
            operation=operation,
            actor_type=actor_type,
            actor_id=actor_id,
            model_instance_id=model_instance_id,
            system_identity_type=system_identity_type,
            core_ai_binding=core_ai_binding,
            runtime_role=runtime_role,
            scope_space_id=scope_space_id,
            request_id=request_id,
            metadata={"change_type": change_type, **(metadata or {})},
        )
        if decision["decision"] == "deny":
            raise AppError("PTA-POLICY-0403", "Red-zone policy decision denied this change.", 403, details=decision)
        status = "awaiting_confirmation" if decision["requires_confirmation"] else "proposed"
        resolved_expires_at = expires_at or self._default_expires_at()
        safe_before = self._redaction.redact_snapshot(before, privacy_level="redacted_snapshot")
        safe_after = self._redaction.redact_snapshot(proposed_after, privacy_level="redacted_snapshot")
        safe_payload = self._redaction.redact_snapshot(apply_payload, privacy_level="redacted_snapshot")
        safe_metadata = self._redaction.redact_snapshot(metadata, privacy_level="redacted_snapshot")
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.audit_logs is not None
            pending = uow.pending_changes.create(
                change_type=change_type,
                status=status,
                risk_level=decision["risk_level"],
                scope_space_id=scope_space_id,
                target_type=target_type,
                target_id=target_id,
                proposed_by_actor_type=actor_type,
                proposed_by_actor_id=actor_id,
                policy_decision_id=str(decision["id"]),
                idempotency_key=idempotency_key,
                expires_at=resolved_expires_at,
                before=safe_before,
                proposed_after=safe_after,
                apply_payload=safe_payload,
                metadata=safe_metadata,
            )
            uow.audit_logs.insert_event(
                log_type="mutation_log",
                action_type="pending_change.propose",
                event_name="pending_change.proposed.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="pending_changes",
                target_id=str(pending["id"]),
                scope_space_id=scope_space_id,
                risk_level=decision["risk_level"],
                decision=decision["decision"],
                privacy_level="redacted_snapshot",
                status="pending" if status == "awaiting_confirmation" else "success",
                reason=decision["reason"],
                request_id=request_id,
                idempotency_key=idempotency_key,
                before=safe_before,
                after=safe_after,
                input_data={"change_type": change_type, "operation": operation, "target_type": target_type},
                output_data={"pending_change_id": pending["id"], "status": pending["status"]},
                metadata=safe_metadata,
            )
            uow.commit()
        return {"pending_change": pending, "policy_decision": decision, "idempotent_replay": False}

    def confirm_change(
        self,
        *,
        pending_change_id: str,
        actor_type: str = "user",
        actor_id: str | None = None,
        confirmation_kind: str = "explicit",
        expires_at: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.permission_confirmations is not None
            assert uow.audit_logs is not None
            pending = uow.pending_changes.require(pending_change_id)
            if pending["status"] in {"applied", "rejected", "expired", "failed"}:
                uow.commit()
                return {"pending_change": pending, "confirmation": None, "idempotent_replay": True}
            if pending["risk_level"] == "red":
                raise AppError("PTA-POLICY-0403", "Red-zone changes cannot be confirmed.", 403)
            self._raise_if_pending_expired(uow, pending)
            active = uow.permission_confirmations.active_for_pending_change(pending_change_id)
            if active is not None:
                uow.commit()
                return {"pending_change": pending, "confirmation": active, "idempotent_replay": True}
            confirmation = uow.permission_confirmations.create(
                pending_change_id=pending_change_id,
                policy_decision_id=pending["policy_decision_id"],
                request_id=request_id,
                actor_type=actor_type,
                actor_id=actor_id,
                confirmation_kind=confirmation_kind,
                expires_at=expires_at or pending["expires_at"] or self._default_expires_at(),
                metadata=metadata,
            )
            uow.pending_changes.set_status(pending_change_id, status="approved", confirmation_id=str(confirmation["id"]))
            updated = uow.pending_changes.require(pending_change_id)
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="pending_change.confirm",
                event_name="permission.confirmation.created.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="pending_changes",
                target_id=pending_change_id,
                scope_space_id=updated["scope_space_id"],
                risk_level=updated["risk_level"],
                decision="confirm",
                privacy_level="redacted_snapshot",
                status="success",
                reason="User explicitly confirmed the pending change.",
                user_confirmed=True,
                confirmed_at=confirmation["confirmed_at"],
                request_id=request_id,
                output_data={"confirmation_id": confirmation["id"]},
                metadata=metadata,
            )
            uow.commit()
        return {"pending_change": updated, "confirmation": confirmation, "idempotent_replay": False}

    def reject_change(
        self,
        *,
        pending_change_id: str,
        actor_type: str = "user",
        actor_id: str | None = None,
        reason: str = "",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.audit_logs is not None
            pending = uow.pending_changes.require(pending_change_id)
            if pending["status"] == "rejected":
                uow.commit()
                return {"pending_change": pending, "idempotent_replay": True}
            if pending["status"] == "applied":
                raise AppError("PTA-PENDING-1005", "Applied changes cannot be rejected.", 409)
            uow.pending_changes.set_status(pending_change_id, status="rejected")
            updated = uow.pending_changes.require(pending_change_id)
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="pending_change.reject",
                event_name="pending_change.rejected.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="pending_changes",
                target_id=pending_change_id,
                scope_space_id=updated["scope_space_id"],
                risk_level=updated["risk_level"],
                decision="deny",
                privacy_level="redacted_snapshot",
                status="blocked",
                reason=reason or "User rejected the pending change.",
                request_id=request_id,
            )
            uow.commit()
        return {"pending_change": updated, "idempotent_replay": False}

    def apply_change(
        self,
        *,
        pending_change_id: str,
        actor_type: str = "system",
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        deferred_error: AppError | None = None
        updated: dict[str, Any] | None = None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.permission_confirmations is not None
            assert uow.audit_logs is not None
            pending = uow.pending_changes.require(pending_change_id)
            if pending["status"] == "applied":
                uow.commit()
                return {"pending_change": pending, "idempotent_replay": True}
            if pending["risk_level"] == "red":
                raise AppError("PTA-POLICY-0403", "Red-zone changes cannot be applied.", 403)
            self._raise_if_pending_expired(uow, pending)
            confirmation = uow.permission_confirmations.active_for_pending_change(pending_change_id)
            if pending["risk_level"] == "yellow" and confirmation is None:
                raise AppError("PTA-PENDING-1001", "Yellow-zone pending change must be confirmed before apply.", 409)
            if pending["status"] not in {"proposed", "approved", "awaiting_confirmation"}:
                raise AppError("PTA-PENDING-1002", "Pending change is not in an applicable state.", 409)
            if pending["risk_level"] == "yellow" and pending["status"] == "awaiting_confirmation":
                raise AppError("PTA-PENDING-1001", "Yellow-zone pending change must be confirmed before apply.", 409)
            uow.pending_changes.set_status(pending_change_id, status="applying")
            try:
                apply_result = self._apply_with_registered_framework(uow, pending)
            except AppError as exc:
                uow.pending_changes.set_status(
                    pending_change_id,
                    status="failed",
                    error_code=exc.code,
                    error_message=exc.public_message,
                )
                uow.audit_logs.insert_event(
                    log_type="error_log",
                    action_type="pending_change.apply",
                    event_name="pending_change.apply.failed.v1",
                    actor_type=actor_type,
                    actor_id=actor_id,
                    target_type="pending_changes",
                    target_id=pending_change_id,
                    scope_space_id=pending["scope_space_id"],
                    risk_level=pending["risk_level"],
                    decision="confirm" if pending["risk_level"] == "yellow" else "allow",
                    privacy_level="redacted_snapshot",
                    status="failure",
                    error_code=exc.code,
                    error_message=exc.public_message,
                    request_id=request_id,
                )
                updated = uow.pending_changes.require(pending_change_id)
                deferred_error = exc
                uow.commit()
            else:
                if confirmation is not None:
                    uow.permission_confirmations.mark_used(str(confirmation["id"]))
                uow.pending_changes.set_status(
                    pending_change_id,
                    status="applied",
                    confirmation_id=str(confirmation["id"]) if confirmation is not None else None,
                    apply_result=apply_result,
                )
                updated = uow.pending_changes.require(pending_change_id)
                uow.audit_logs.insert_event(
                    log_type="mutation_log",
                    action_type="pending_change.apply",
                    event_name="pending_change.applied.v1",
                    actor_type=actor_type,
                    actor_id=actor_id,
                    target_type="pending_changes",
                    target_id=pending_change_id,
                    scope_space_id=updated["scope_space_id"],
                    risk_level=updated["risk_level"],
                    decision="confirm" if updated["risk_level"] == "yellow" else "allow",
                    privacy_level="redacted_snapshot",
                    status="success",
                    reason="Pending change applied through M07 idempotent framework.",
                    user_confirmed=updated["risk_level"] == "yellow",
                    confirmed_at=confirmation["confirmed_at"] if confirmation is not None else None,
                    request_id=request_id,
                    idempotency_key=updated["idempotency_key"],
                    output_data=apply_result,
                )
                uow.commit()
        if deferred_error is not None:
            raise deferred_error
        assert updated is not None
        return {"pending_change": updated, "idempotent_replay": False}

    def list_changes(
        self,
        *,
        status: str | None = None,
        scope_space_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            rows = uow.pending_changes.list(status=status, scope_space_id=scope_space_id, limit=limit, offset=offset)
            uow.commit()
        return rows

    def get_change(self, pending_change_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            pending = uow.pending_changes.get(pending_change_id)
            uow.commit()
        if pending is None:
            raise AppError("PTA-PENDING-0404", "Pending change not found.", 404)
        return pending

    def expire_due_changes(self, *, request_id: str | None = None) -> dict[str, Any]:
        now = utc_now()
        expired_ids: list[str] = []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.permission_confirmations is not None
            assert uow.audit_logs is not None
            candidates = uow.pending_changes.list(status="awaiting_confirmation", limit=500)
            for pending in candidates:
                expires_at = pending.get("expires_at")
                if expires_at and str(expires_at) <= now:
                    pending_id = str(pending["id"])
                    uow.permission_confirmations.mark_expired_for_pending_change(pending_id)
                    uow.pending_changes.set_status(pending_id, status="expired")
                    expired_ids.append(pending_id)
            if expired_ids:
                uow.audit_logs.insert_event(
                    log_type="permission_log",
                    action_type="pending_change.expire_due",
                    event_name="pending_change.expired.v1",
                    target_type="pending_changes",
                    risk_level="yellow",
                    decision="not_applicable",
                    privacy_level="redacted_snapshot",
                    status="success",
                    request_id=request_id,
                    output_data={"expired_ids": expired_ids},
                )
            uow.commit()
        return {"expired_count": len(expired_ids), "expired_ids": expired_ids}

    def _find_by_idempotency_key(self, idempotency_key: str | None) -> dict[str, Any] | None:
        if not idempotency_key:
            return None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            existing = uow.pending_changes.get_by_idempotency_key(idempotency_key)
            uow.commit()
        return existing

    def _default_expires_at(self) -> str:
        expires = datetime.now(UTC) + timedelta(minutes=CONFIRMATION_WINDOW_MINUTES)
        return expires.isoformat(timespec="microseconds").replace("+00:00", "Z")

    def _raise_if_pending_expired(self, uow: SQLiteUnitOfWork, pending: dict[str, Any]) -> None:
        expires_at = pending.get("expires_at")
        if expires_at and str(expires_at) <= utc_now():
            assert uow.pending_changes is not None
            assert uow.permission_confirmations is not None
            pending_id = str(pending["id"])
            uow.permission_confirmations.mark_expired_for_pending_change(pending_id)
            uow.pending_changes.set_status(pending_id, status="expired")
            raise AppError("PTA-PENDING-1003", "Pending change confirmation window expired.", 409)

    def _apply_with_registered_framework(self, uow: SQLiteUnitOfWork, pending: dict[str, Any]) -> dict[str, Any]:
        if pending["change_type"] == "noop.audit_only":
            return {
                "applied": True,
                "framework": "noop.audit_only",
                "target_type": pending["target_type"],
                "target_id": pending["target_id"],
            }
        if str(pending["change_type"]).startswith("memory_card."):
            return self._apply_memory_card_change(uow, pending)
        if str(pending["change_type"]).startswith("private_notebook."):
            return self._apply_private_notebook_change(uow, pending)
        if str(pending["change_type"]).startswith("reference_bridge."):
            return self._apply_reference_bridge_change(uow, pending)
        if str(pending["change_type"]).startswith("external_api_config."):
            from private_ai_terminal.services.external_api_config_service import ExternalApiConfigService

            return ExternalApiConfigService.apply_pending_change(uow, pending)
        raise AppError("PTA-PENDING-1004", "No registered applier exists for this change type.", 501)


    def _apply_reference_bridge_change(self, uow: SQLiteUnitOfWork, pending: dict[str, Any]) -> dict[str, Any]:
        assert uow.reference_bridges is not None
        assert uow.audit_logs is not None
        change_type = str(pending["change_type"])
        payload = pending.get("apply_payload") or {}
        pending_id = str(pending["id"])
        if change_type == "reference_bridge.persist":
            bridge = uow.reference_bridges.create(
                source_type=str(payload["source_type"]),
                source_id=payload.get("source_id"),
                source_locator=payload.get("source_locator") or {},
                target_type=str(payload["target_type"]),
                target_id=payload.get("target_id"),
                target_locator=payload.get("target_locator") or {},
                direction=str(payload.get("direction") or "source_to_target"),
                granularity=str(payload["granularity"]),
                snapshot=payload.get("snapshot") or {},
                snapshot_hash=str(payload.get("snapshot_hash") or "pending-snapshot"),
                snapshot_source_version=payload.get("snapshot_source_version"),
                allowed_core_ai_bindings=list(payload.get("allowed_core_ai_bindings") or []),
                allowed_model_instance_ids=list(payload.get("allowed_model_instance_ids") or []),
                lifecycle=str(payload.get("lifecycle") or "persistent"),
                status="active",
                auto_update=bool(payload.get("auto_update") or False),
                writeback_policy=str(payload.get("writeback_policy") or "suggest_only"),
                expires_at=payload.get("expires_at"),
                created_by_actor_type=str(payload.get("created_by_actor_type") or "system"),
                created_by_actor_id=payload.get("created_by_actor_id"),
                created_by_model_instance_id=payload.get("created_by_model_instance_id"),
                created_via_pending_change_id=pending_id,
                metadata={"created_from_persistent_pending_change": True, **(payload.get("metadata") or {})},
            )
            uow.audit_logs.insert_event(
                log_type="reference_bridge_log",
                action_type="reference_bridge_create",
                event_name="reference_bridge.created_from_pending.v1",
                actor_type="system",
                target_type="reference_bridges",
                target_id=str(bridge["id"]),
                scope_space_id=bridge["target_id"] if bridge["target_type"] == "space" else None,
                risk_level=str(pending.get("risk_level") or "yellow"),
                decision="confirm",
                status="success",
                user_confirmed=True,
                request_id=pending.get("request_id"),
                idempotency_key=pending.get("idempotency_key"),
                output_data={"bridge_id": bridge["id"], "snapshot_hash": bridge["snapshot_hash"]},
                metadata={"pending_change_id": pending_id, "auto_writeback": False},
            )
            return {
                "applied": True,
                "framework": change_type,
                "reference_bridge_id": bridge["id"],
                "snapshot_hash": bridge["snapshot_hash"],
                "writeback_policy": bridge["writeback_policy"],
                "auto_writeback": False,
            }
        if change_type == "reference_bridge.writeback_suggestion":
            return {
                "applied": False,
                "framework": change_type,
                "suggestion_recorded_only": True,
                "auto_writeback": False,
                "reference_bridge_id": payload.get("bridge_id") or pending.get("target_id"),
            }
        raise AppError("PTA-PENDING-1004", "No registered Reference Bridge applier exists for this change type.", 501)

    def _apply_private_notebook_change(self, uow: SQLiteUnitOfWork, pending: dict[str, Any]) -> dict[str, Any]:
        assert uow.private_notebooks is not None
        assert uow.audit_logs is not None
        change_type = str(pending["change_type"])
        payload = pending.get("apply_payload") or {}
        pending_id = str(pending["id"])
        if change_type == "private_notebook.page.archive_important":
            page_id = str(payload.get("page_id") or "")
            if not page_id:
                raise AppError("PTA-NOTEBOOK-APPLY-1001", "Notebook archive payload is missing page_id.", 400)
            before = uow.private_notebooks.require_page(page_id)
            if before["importance"] != "important":
                raise AppError("PTA-NOTEBOOK-APPLY-1002", "Only important pages can use this applier.", 409)
            if before["status"] == "archived":
                return {
                    "applied": True,
                    "framework": change_type,
                    "page_id": page_id,
                    "idempotent_replay": True,
                }
            after = uow.private_notebooks.archive_page(page_id, pending_change_id=pending_id)
            notebook = uow.private_notebooks.require_notebook(str(after["notebook_id"]))
            uow.audit_logs.insert_event(
                log_type="notebook_delete_proposal",
                action_type="private_notebook.page.archive_important",
                event_name="private_notebook.page.archived.v1",
                actor_type="system",
                target_type="private_notebook_page",
                target_id=page_id,
                scope_space_id=notebook.get("space_id"),
                risk_level=str(pending.get("risk_level") or "yellow"),
                decision="confirm",
                privacy_level="redacted_snapshot",
                status="success",
                user_confirmed=True,
                request_id=pending.get("request_id"),
                idempotency_key=pending.get("idempotency_key"),
                before=before,
                after=after,
                metadata={"pending_change_id": pending_id, "notebook_id": notebook["id"]},
            )
            return {"applied": True, "framework": change_type, "page_id": page_id, "status": after["status"]}
        if change_type == "private_notebook.promote_to_public_core":
            page_id = str(payload.get("page_id") or "")
            shell = payload.get("public_core_shell") or {}
            if not page_id:
                raise AppError("PTA-NOTEBOOK-APPLY-1003", "Notebook promotion payload is missing page_id.", 400)
            page = uow.private_notebooks.require_page(page_id)
            if page["status"] != "active":
                raise AppError("PTA-NOTEBOOK-APPLY-1004", "Only active Notebook pages can be promoted.", 409)
            notebook = uow.private_notebooks.require_notebook(str(page["notebook_id"]))
            assert uow.memories is not None
            candidate = uow.memories.create_card(
                owner_scope="public_core",
                owner_space_id="space-public-core-memory",
                owner_object_id=None,
                title=str(shell.get("title") or page["title"]),
                summary=str(shell.get("summary") or page["summary"]),
                content=str(shell.get("content") or ""),
                status="candidate",
                card_type=str(shell.get("card_type") or "note"),
                tags=list(shell.get("tags") or ["private_notebook", notebook["core_ai_type"]]),
                visibility="public_core_shell",
                source_space_id=str(notebook.get("space_id") or ""),
                created_by_actor_type="system",
                created_via_pending_change_id=pending_id,
                metadata={
                    "m13_promoted_from_private_notebook": True,
                    "source_notebook_id": notebook["id"],
                    "source_page_id": page_id,
                    "promoted_status_must_remain_candidate": True,
                },
            )
            uow.memories.create_link(
                memory_card_id=str(candidate["id"]),
                link_type="promotion_source",
                target_type="private_notebook_pages",
                target_id=page_id,
                relation="promoted_from_private_notebook_page",
                snapshot_title=str(page["title"]),
                snapshot_summary=str(page["summary"]),
                metadata={"source_notebook_id": notebook["id"]},
            )
            uow.audit_logs.insert_event(
                log_type="notebook_promote_to_public_core",
                action_type="private_notebook.promote_to_public_core",
                event_name="private_notebook.promote.created_candidate.v1",
                actor_type="system",
                target_type="memory_cards",
                target_id=str(candidate["id"]),
                scope_space_id=notebook.get("space_id"),
                risk_level=str(pending.get("risk_level") or "yellow"),
                decision="confirm",
                privacy_level="redacted_snapshot",
                status="success",
                user_confirmed=True,
                request_id=pending.get("request_id"),
                idempotency_key=pending.get("idempotency_key"),
                before={"page": page},
                after=candidate,
                metadata={"pending_change_id": pending_id, "notebook_id": notebook["id"]},
            )
            return {
                "applied": True,
                "framework": change_type,
                "source_page_id": page_id,
                "promoted_memory_card_id": candidate["id"],
                "promoted_status": candidate["status"],
            }
        raise AppError("PTA-PENDING-1004", "No registered Notebook applier exists for this change type.", 501)

    def _apply_memory_card_change(self, uow: SQLiteUnitOfWork, pending: dict[str, Any]) -> dict[str, Any]:
        assert uow.memories is not None
        assert uow.audit_logs is not None
        change_type = str(pending["change_type"])
        payload = pending.get("apply_payload") or {}
        pending_id = str(pending["id"])
        if change_type == "memory_card.activate_candidate":
            card_id = str(payload.get("memory_card_id") or pending.get("target_id") or "")
            if not card_id:
                raise AppError("PTA-MEMORY-APPLY-1001", "Memory activation payload is missing memory_card_id.", 400)
            before = uow.memories.require_card(card_id)
            if before["status"] != "candidate":
                raise AppError("PTA-MEMORY-APPLY-1002", "Only candidate memory cards can be activated.", 409)
            visibility = "core_ai_only" if before["owner_scope"] == "public_core" else None
            after = uow.memories.set_status(card_id, status="active", pending_change_id=pending_id, visibility=visibility)
            public_chunks = []
            if after["owner_scope"] == "public_core":
                assert uow.public_memories is not None
                embedding_model = uow.public_memories.get_default_embedding_model()
                public_chunks = uow.public_memories.create_chunks_for_card(
                    card=after,
                    pending_change_id=pending_id,
                    embedding_model=embedding_model,
                )
            uow.memories.create_link(
                memory_card_id=card_id,
                link_type="pending_change",
                target_type="pending_changes",
                target_id=pending_id,
                relation="activated_by",
                snapshot_title=str(after["title"]),
                snapshot_summary=str(after["summary"]),
            )
            self._record_memory_apply_log(uow, pending, action_type="memory.card.activate_candidate", before=before, after=after)
            return {
                "applied": True,
                "framework": change_type,
                "memory_card_id": card_id,
                "status": after["status"],
                "public_memory_chunk_ids": [chunk["id"] for chunk in public_chunks],
            }
        if change_type == "memory_card.archive":
            card_id = str(payload.get("memory_card_id") or pending.get("target_id") or "")
            if not card_id:
                raise AppError("PTA-MEMORY-APPLY-1003", "Memory archive payload is missing memory_card_id.", 400)
            before = uow.memories.require_card(card_id)
            if before["status"] == "archived":
                return {"applied": True, "framework": change_type, "memory_card_id": card_id, "idempotent_replay": True}
            after = uow.memories.set_status(card_id, status="archived", pending_change_id=pending_id)
            if before["owner_scope"] == "public_core":
                assert uow.public_memories is not None
                uow.public_memories.mark_chunks_status(memory_card_id=card_id, status="archived")
            uow.memories.create_link(
                memory_card_id=card_id,
                link_type="pending_change",
                target_type="pending_changes",
                target_id=pending_id,
                relation="archived_by",
                snapshot_title=str(after["title"]),
                snapshot_summary=str(after["summary"]),
                metadata={"reason": payload.get("reason") or ""},
            )
            self._record_memory_apply_log(uow, pending, action_type="memory.card.archive", before=before, after=after)
            return {"applied": True, "framework": change_type, "memory_card_id": card_id, "status": after["status"]}
        if change_type == "memory_card.update":
            card_id = str(payload.get("memory_card_id") or pending.get("target_id") or "")
            updates = payload.get("updates") or {}
            if not card_id:
                raise AppError("PTA-MEMORY-APPLY-1004", "Memory update payload is missing memory_card_id.", 400)
            before = uow.memories.require_card(card_id)
            after = uow.memories.update_card(
                card_id,
                title=updates.get("title"),
                summary=updates.get("summary"),
                content=updates.get("content"),
                card_type=updates.get("card_type"),
                tags=updates.get("tags"),
                visibility=updates.get("visibility"),
                priority=updates.get("priority"),
                confidence=updates.get("confidence"),
                metadata=updates.get("metadata"),
                pending_change_id=pending_id,
            )
            public_chunks = []
            if after["owner_scope"] == "public_core" and after["status"] == "active":
                assert uow.public_memories is not None
                embedding_model = uow.public_memories.get_default_embedding_model()
                public_chunks = uow.public_memories.create_chunks_for_card(
                    card=after,
                    pending_change_id=pending_id,
                    embedding_model=embedding_model,
                )
            uow.memories.create_link(
                memory_card_id=card_id,
                link_type="pending_change",
                target_type="pending_changes",
                target_id=pending_id,
                relation="updated_by",
                snapshot_title=str(after["title"]),
                snapshot_summary=str(after["summary"]),
            )
            self._record_memory_apply_log(uow, pending, action_type="memory.card.update", before=before, after=after)
            return {
                "applied": True,
                "framework": change_type,
                "memory_card_id": card_id,
                "version": after["version"],
                "public_memory_chunk_ids": [chunk["id"] for chunk in public_chunks],
            }
        if change_type == "memory_card.promote_to_public_core_shell":
            source_id = str(payload.get("source_memory_card_id") or pending.get("target_id") or "")
            shell = payload.get("public_core_shell") or {}
            if not source_id:
                raise AppError("PTA-MEMORY-APPLY-1005", "Memory promotion payload is missing source card id.", 400)
            source = uow.memories.require_card(source_id)
            if source["status"] != "active":
                raise AppError("PTA-MEMORY-APPLY-1006", "Only active local memory can be promoted.", 409)
            promoted = uow.memories.create_card(
                owner_scope="public_core",
                owner_space_id="space-public-core-memory",
                owner_object_id=None,
                title=str(shell.get("title") or source["title"]),
                summary=str(shell.get("summary") or source["summary"]),
                content=str(shell.get("content") or source.get("content") or ""),
                status="candidate",
                card_type=str(shell.get("card_type") or source.get("card_type") or "note"),
                tags=list(shell.get("tags") or source.get("tags") or []),
                visibility="public_core_shell",
                source_space_id=source.get("owner_space_id") or source.get("owner_object_id"),
                created_by_actor_type="system",
                created_via_pending_change_id=pending_id,
                metadata={"m11_public_core_is_shell_only": True, "source_memory_card_id": source_id},
            )
            uow.memories.create_link(
                memory_card_id=str(promoted["id"]),
                link_type="promotion_source",
                target_type="memory_cards",
                target_id=source_id,
                relation="promoted_from",
                snapshot_title=str(source["title"]),
                snapshot_summary=str(source["summary"]),
            )
            uow.memories.create_link(
                memory_card_id=str(promoted["id"]),
                link_type="pending_change",
                target_type="pending_changes",
                target_id=pending_id,
                relation="created_by_promotion",
                snapshot_title=str(promoted["title"]),
                snapshot_summary=str(promoted["summary"]),
            )
            self._record_memory_apply_log(uow, pending, action_type="memory.card.promote_to_public_core_shell", before=source, after=promoted)
            return {
                "applied": True,
                "framework": change_type,
                "source_memory_card_id": source_id,
                "promoted_memory_card_id": promoted["id"],
                "promoted_status": promoted["status"],
                "m11_public_core_is_shell_only": True,
            }
        if change_type in {"memory_card.mark_deprecated", "memory_card.mark_conflicted"}:
            card_id = str(payload.get("memory_card_id") or pending.get("target_id") or "")
            status = "deprecated" if change_type.endswith("deprecated") else "conflicted"
            before = uow.memories.require_card(card_id)
            after = uow.memories.set_status(
                card_id,
                status=status,
                pending_change_id=pending_id,
                deprecated_by_card_id=payload.get("deprecated_by_card_id"),
                conflict_group_id=payload.get("conflict_group_id"),
            )
            if before["owner_scope"] == "public_core":
                assert uow.public_memories is not None
                uow.public_memories.mark_chunks_status(memory_card_id=card_id, status="stale")
            self._record_memory_apply_log(uow, pending, action_type=f"memory.card.{status}", before=before, after=after)
            return {"applied": True, "framework": change_type, "memory_card_id": card_id, "status": after["status"]}
        raise AppError("PTA-PENDING-1004", "No registered applier exists for this change type.", 501)

    def _record_memory_apply_log(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        *,
        action_type: str,
        before: dict[str, Any],
        after: dict[str, Any],
    ) -> None:
        assert uow.audit_logs is not None
        log_type = "memory_update_log"
        if action_type.endswith("archive"):
            log_type = "memory_archive_log"
        elif action_type.endswith("promote_to_public_core_shell"):
            log_type = "memory_promotion_log"
        elif action_type.endswith("activate_candidate"):
            log_type = "memory_write_log"
        uow.audit_logs.insert_event(
            log_type=log_type,
            action_type=action_type,
            event_name=f"{action_type}.applied.v1",
            actor_type="system",
            target_type="memory_cards",
            target_id=str(after.get("id") or before.get("id")),
            scope_space_id=after.get("owner_space_id") or after.get("owner_object_id") or before.get("owner_space_id") or before.get("owner_object_id"),
            object_id=after.get("owner_object_id") or before.get("owner_object_id"),
            risk_level=str(pending.get("risk_level") or "yellow"),
            decision="confirm" if pending.get("risk_level") == "yellow" else "allow",
            privacy_level="redacted_snapshot",
            status="success",
            user_confirmed=pending.get("risk_level") == "yellow",
            request_id=pending.get("request_id"),
            idempotency_key=pending.get("idempotency_key"),
            before=before,
            after=after,
            metadata={"pending_change_id": pending["id"], "change_type": pending["change_type"]},
        )
