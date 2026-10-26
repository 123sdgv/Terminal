"""V42 PERM-01 pending action state machine and scoped permission kernel."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.policy_service import PolicyService
from private_ai_terminal.services.redaction_service import RedactionService
from private_ai_terminal.services.request_scope_service import RequestScopeService

CONFIRMATION_WINDOW_MINUTES = 30


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class PendingChangeService:
    """Separates formal write proposals, item-level approval, execution, and review."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._policy = PolicyService(settings)
        self._redaction = RedactionService()
        self._scope = RequestScopeService(settings)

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
        idempotency_scope: str | None = None,
        request_fingerprint: str | None = None,
        item_mode: str | None = None,
        items: list[dict[str, Any]] | None = None,
        expires_at: str | None = None,
        before: dict[str, Any] | None = None,
        proposed_after: dict[str, Any] | None = None,
        apply_payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        if request_context is not None:
            actor_type = request_context.actor_type
            actor_id = request_context.actor_id
            # Public callers cannot self-assert a model/system identity. Internal services
            # that possess a trusted invocation call this service without request_context.
            system_identity_type = None
            core_ai_binding = None
            runtime_role = None
            model_instance_id = None
            scope_space_id = scope_space_id or request_context.active_space_id
            self._assert_scope_access(request_context, scope_space_id, mutation=True)
            idempotency_scope = idempotency_scope or self.idempotency_scope_for_context(request_context)
        resolved_scope = idempotency_scope or "legacy-global"
        normalized_items = self._normalize_items(
            change_type=change_type,
            target_type=target_type,
            target_id=target_id,
            before=before,
            proposed_after=proposed_after,
            apply_payload=apply_payload,
            metadata=metadata,
            items=items,
        )
        resolved_item_mode = item_mode or ("single" if len(normalized_items) == 1 else "partial")
        if resolved_item_mode not in {"single", "all", "partial"}:
            raise AppError("PTA-PENDING-ITEM-1000", "Invalid pending action item mode.", 400)
        if resolved_item_mode == "single" and len(normalized_items) != 1:
            raise AppError("PTA-PENDING-ITEM-1001", "single item mode requires exactly one action item.", 400)

        fingerprint_payload = {
            "change_type": change_type,
            "target_type": target_type,
            "target_id": target_id,
            "scope_space_id": scope_space_id,
            "operation": operation,
            "item_mode": resolved_item_mode,
            "items": normalized_items,
        }
        resolved_fingerprint = request_fingerprint or _canonical_hash(fingerprint_payload)
        existing = self._find_by_idempotency_key(idempotency_key, idempotency_scope=resolved_scope)
        if existing is not None:
            if str(existing.get("request_fingerprint") or "") not in {"", resolved_fingerprint}:
                raise AppError(
                    "PTA-IDEMPOTENCY-0409",
                    "The idempotency key was already used for a different write request.",
                    409,
                    details={"pending_change_id": existing["id"]},
                )
            return self._result_for_pending(existing, idempotent_replay=True)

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
        safe_items = [
            {
                **item,
                "before": self._redaction.redact_snapshot(item.get("before"), privacy_level="redacted_snapshot"),
                "proposed_after": self._redaction.redact_snapshot(item.get("proposed_after"), privacy_level="redacted_snapshot"),
                "apply_payload": self._redaction.redact_snapshot(item.get("apply_payload"), privacy_level="redacted_snapshot"),
                "metadata": self._redaction.redact_snapshot(item.get("metadata"), privacy_level="redacted_snapshot"),
            }
            for item in normalized_items
        ]
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.pending_action_items is not None
            assert uow.write_command_receipts is not None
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
                idempotency_scope=resolved_scope,
                request_fingerprint=resolved_fingerprint,
                item_mode=resolved_item_mode,
                expires_at=resolved_expires_at,
                before=safe_before,
                proposed_after=safe_after,
                apply_payload=safe_payload,
                metadata=safe_metadata,
            )
            if not uow.pending_action_items.list_for_pending(str(pending["id"])):
                uow.pending_action_items.create_many(str(pending["id"]), safe_items)
            if idempotency_key and uow.write_command_receipts.get(
                idempotency_scope=resolved_scope,
                idempotency_key=idempotency_key,
            ) is None:
                uow.write_command_receipts.create(
                    idempotency_scope=resolved_scope,
                    idempotency_key=idempotency_key,
                    request_fingerprint=resolved_fingerprint,
                    operation=operation,
                    pending_change_id=str(pending["id"]),
                    status="proposed",
                    metadata={"target_type": target_type, "scope_space_id": scope_space_id},
                )
            uow.audit_logs.insert_event(
                log_type="mutation_log",
                action_type="pending_change.propose",
                event_name="pending_change.proposed.v2",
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
                input_data={
                    "change_type": change_type,
                    "operation": operation,
                    "target_type": target_type,
                    "item_count": len(safe_items),
                    "request_fingerprint": resolved_fingerprint,
                },
                output_data={"pending_change_id": pending["id"], "status": pending["status"]},
                metadata=safe_metadata,
            )
            uow.commit()
        return self._result_for_pending(pending, policy_decision=decision, idempotent_replay=False)

    def confirm_change(
        self,
        *,
        pending_change_id: str,
        actor_type: str = "user",
        actor_id: str | None = None,
        confirmation_kind: str = "explicit",
        expires_at: str | None = None,
        metadata: dict[str, Any] | None = None,
        approved_item_keys: list[str] | None = None,
        rejected_item_keys: list[str] | None = None,
        reason: str = "",
        request_id: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        if request_context is not None:
            actor_type = request_context.actor_type
            actor_id = request_context.actor_id
            pending_scope = self._pending_scope_for_access(pending_change_id)
            self._assert_scope_access(request_context, pending_scope, mutation=True)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.pending_action_items is not None
            assert uow.permission_confirmations is not None
            assert uow.permission_confirmation_items is not None
            assert uow.write_command_receipts is not None
            assert uow.audit_logs is not None
            pending = self._require_pending(uow, pending_change_id)
            if pending["status"] in {"applied", "rejected", "expired", "failed"}:
                uow.commit()
                return self._result_for_pending_in_uow(uow, pending, confirmation=None, idempotent_replay=True)
            if pending["risk_level"] == "red":
                raise AppError("PTA-POLICY-0403", "Red-zone changes cannot be confirmed.", 403)
            self._raise_if_pending_expired(uow, pending)
            active = uow.permission_confirmations.active_for_pending_change(pending_change_id)
            if active is not None:
                if str(active.get("expires_at") or "") <= utc_now():
                    uow.permission_confirmations.mark_expired_for_pending_change(pending_change_id)
                else:
                    uow.commit()
                    return self._result_for_pending_in_uow(uow, pending, confirmation=active, idempotent_replay=True)

            items = uow.pending_action_items.list_for_pending(pending_change_id)
            item_by_key = {str(item["item_key"]): item for item in items}
            approved = set(approved_item_keys or [])
            rejected = set(rejected_item_keys or [])
            if not approved and not rejected:
                approved = set(item_by_key)
            if approved & rejected:
                raise AppError("PTA-PENDING-ITEM-1002", "An item cannot be both approved and rejected.", 400)
            unknown = (approved | rejected) - set(item_by_key)
            if unknown:
                raise AppError(
                    "PTA-PENDING-ITEM-0404",
                    "One or more pending action item keys do not exist.",
                    404,
                    details={"unknown_item_keys": sorted(unknown)},
                )
            undecided = set(item_by_key) - approved - rejected
            if pending.get("item_mode") == "partial":
                rejected |= undecided
            elif undecided:
                approved |= undecided
            if not approved:
                raise AppError("PTA-PENDING-ITEM-1003", "At least one action item must be approved.", 409)
            required_rejections = sorted(
                key for key in rejected if bool(item_by_key[key].get("is_required"))
            )
            if required_rejections:
                raise AppError(
                    "PTA-PENDING-ITEM-1004",
                    "Required action items cannot be rejected in a partial approval.",
                    409,
                    details={"required_item_keys": required_rejections},
                )
            confirmation = uow.permission_confirmations.create(
                pending_change_id=pending_change_id,
                policy_decision_id=pending["policy_decision_id"],
                request_id=request_id,
                actor_type=actor_type,
                actor_id=actor_id,
                confirmation_kind=confirmation_kind,
                expires_at=expires_at or pending["expires_at"] or self._default_expires_at(),
                metadata={
                    **(metadata or {}),
                    "approved_item_keys": sorted(approved),
                    "rejected_item_keys": sorted(rejected),
                    "selection_hash": _canonical_hash({"approved": sorted(approved), "rejected": sorted(rejected)}),
                },
            )
            approved_rows = [item_by_key[key] for key in sorted(approved)]
            rejected_rows = [item_by_key[key] for key in sorted(rejected)]
            uow.permission_confirmation_items.create_decisions(
                confirmation_id=str(confirmation["id"]),
                pending_change_id=pending_change_id,
                approved_items=approved_rows,
                rejected_items=rejected_rows,
                reason=reason,
            )
            uow.pending_action_items.set_decisions(
                pending_change_id,
                approved_keys=approved,
                rejected_keys=rejected,
            )
            transitioned = uow.pending_changes.transition_status(
                pending_change_id,
                expected_statuses={"proposed", "awaiting_confirmation"},
                status="approved",
                confirmation_id=str(confirmation["id"]),
            )
            if not transitioned:
                latest = self._require_pending(uow, pending_change_id)
                uow.commit()
                return self._result_for_pending_in_uow(uow, latest, confirmation=confirmation, idempotent_replay=True)
            updated = self._require_pending(uow, pending_change_id)
            uow.write_command_receipts.update_status(
                pending_change_id=pending_change_id,
                status="approved",
            )
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="pending_change.confirm",
                event_name="permission.confirmation.created.v2",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="pending_changes",
                target_id=pending_change_id,
                scope_space_id=updated["scope_space_id"],
                risk_level=updated["risk_level"],
                decision="confirm",
                privacy_level="redacted_snapshot",
                status="success",
                reason="User explicitly confirmed selected pending action items.",
                user_confirmed=True,
                confirmed_at=confirmation["confirmed_at"],
                request_id=request_id,
                output_data={
                    "confirmation_id": confirmation["id"],
                    "approved_item_keys": sorted(approved),
                    "rejected_item_keys": sorted(rejected),
                },
                metadata=metadata,
            )
            uow.commit()
        return self._result_for_pending(updated, confirmation=confirmation, idempotent_replay=False)

    def reject_change(
        self,
        *,
        pending_change_id: str,
        actor_type: str = "user",
        actor_id: str | None = None,
        reason: str = "",
        request_id: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        if request_context is not None:
            actor_type = request_context.actor_type
            actor_id = request_context.actor_id
            pending_scope = self._pending_scope_for_access(pending_change_id)
            self._assert_scope_access(request_context, pending_scope, mutation=True)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.pending_action_items is not None
            assert uow.permission_confirmations is not None
            assert uow.write_command_receipts is not None
            assert uow.audit_logs is not None
            pending = self._require_pending(uow, pending_change_id)
            if pending["status"] == "rejected":
                uow.commit()
                return self._result_for_pending_in_uow(uow, pending, idempotent_replay=True)
            if pending["status"] in {"applied", "applying"}:
                raise AppError("PTA-PENDING-1005", "Applied or applying changes cannot be rejected.", 409)
            uow.permission_confirmations.revoke_for_pending_change(pending_change_id)
            remaining = uow.pending_action_items.list_for_pending(pending_change_id)
            uow.pending_action_items.set_decisions(
                pending_change_id,
                approved_keys=set(),
                rejected_keys={str(item["item_key"]) for item in remaining if item["status"] in {"pending", "approved"}},
                allow_redecision=True,
            )
            uow.pending_changes.set_status(pending_change_id, status="rejected")
            updated = self._require_pending(uow, pending_change_id)
            uow.write_command_receipts.update_status(pending_change_id=pending_change_id, status="rejected")
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="pending_change.reject",
                event_name="pending_change.rejected.v2",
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
        result = self._result_for_pending(updated, idempotent_replay=False)
        self._discard_staged_credentials(result.get("action_items") or [])
        return result

    def apply_change(
        self,
        *,
        pending_change_id: str,
        actor_type: str = "system",
        actor_id: str | None = None,
        request_id: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        if request_context is not None:
            actor_type = request_context.actor_type
            actor_id = request_context.actor_id
            pending_scope = self._pending_scope_for_access(pending_change_id)
            self._assert_scope_access(request_context, pending_scope, mutation=True)
        deferred_error: AppError | None = None
        updated: dict[str, Any] | None = None
        review: dict[str, Any] | None = None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.connection is not None
            assert uow.pending_changes is not None
            assert uow.pending_action_items is not None
            assert uow.permission_confirmations is not None
            assert uow.pending_execution_reviews is not None
            assert uow.write_command_receipts is not None
            assert uow.audit_logs is not None
            pending = self._require_pending(uow, pending_change_id)
            if pending["status"] == "applied":
                uow.commit()
                return self._result_for_pending_in_uow(uow, pending, idempotent_replay=True)
            if pending["risk_level"] == "red":
                raise AppError("PTA-POLICY-0403", "Red-zone changes cannot be applied.", 403)
            self._raise_if_pending_expired(uow, pending)
            confirmation = uow.permission_confirmations.active_for_pending_change(pending_change_id)
            if confirmation is not None and str(confirmation.get("expires_at") or "") <= utc_now():
                uow.permission_confirmations.mark_expired_for_pending_change(pending_change_id)
                confirmation = None
            if pending["risk_level"] == "yellow" and confirmation is None:
                raise AppError("PTA-PENDING-1001", "Yellow-zone pending change must be confirmed before apply.", 409)
            if pending["status"] not in {"proposed", "approved", "awaiting_confirmation", "failed"}:
                raise AppError("PTA-PENDING-1002", "Pending change is not in an applicable state.", 409)
            if pending["risk_level"] == "yellow" and pending["status"] == "awaiting_confirmation":
                raise AppError("PTA-PENDING-1001", "Yellow-zone pending change must be confirmed before apply.", 409)

            items = uow.pending_action_items.list_for_pending(pending_change_id)
            if pending["risk_level"] == "green" and all(item["status"] == "pending" for item in items):
                uow.pending_action_items.set_decisions(
                    pending_change_id,
                    approved_keys={str(item["item_key"]) for item in items},
                    rejected_keys=set(),
                )
                items = uow.pending_action_items.list_for_pending(pending_change_id)
            approved_items = [item for item in items if item["status"] == "approved"]
            if not approved_items:
                raise AppError("PTA-PENDING-ITEM-1005", "No approved action items are available to apply.", 409)
            transitioned = uow.pending_changes.transition_status(
                pending_change_id,
                expected_statuses={"proposed", "approved", "failed"},
                status="applying",
                increment_attempts=True,
            )
            if not transitioned:
                latest = self._require_pending(uow, pending_change_id)
                if latest["status"] == "applied":
                    uow.commit()
                    return self._result_for_pending_in_uow(uow, latest, idempotent_replay=True)
                raise AppError("PTA-PENDING-CONFLICT-0409", "Pending change is already being applied by another request.", 409)
            uow.write_command_receipts.update_status(pending_change_id=pending_change_id, status="applying")
            uow.connection.execute("SAVEPOINT perm01_apply_items")
            failing_item: dict[str, Any] | None = None
            item_results: list[dict[str, Any]] = []
            external_hooks: list[dict[str, Any]] = []
            try:
                for item in approved_items:
                    failing_item = item
                    uow.pending_action_items.set_status(str(item["id"]), status="applying")
                    result = self._apply_registered_item(uow, pending, item, item_count=len(items))
                    internal_hooks = dict(result.pop("_perm_internal_hooks", {}) or {})
                    if internal_hooks:
                        external_hooks.append(internal_hooks)
                    uow.pending_action_items.set_status(str(item["id"]), status="applied", apply_result=result)
                    item_results.append({"item_key": item["item_key"], "result": result})
                uow.connection.execute("RELEASE SAVEPOINT perm01_apply_items")
            except Exception as exc:  # rollback partial domain writes before recording failure
                uow.connection.execute("ROLLBACK TO SAVEPOINT perm01_apply_items")
                uow.connection.execute("RELEASE SAVEPOINT perm01_apply_items")
                self._run_perm_internal_hooks(external_hooks, phase="rollback")
                uow.pending_action_items.reset_applying_to_approved(pending_change_id)
                if isinstance(exc, AppError):
                    app_error = exc
                else:
                    app_error = AppError("PTA-PENDING-0500", "Pending action execution failed.", 500)
                if failing_item is not None:
                    uow.pending_action_items.set_status(
                        str(failing_item["id"]),
                        status="failed",
                        error_code=app_error.code,
                        error_message=app_error.public_message,
                    )
                uow.pending_changes.set_status(
                    pending_change_id,
                    status="failed",
                    error_code=app_error.code,
                    error_message=app_error.public_message,
                )
                counts = uow.pending_action_items.counts(pending_change_id)
                snapshot = {
                    "pending_change_id": pending_change_id,
                    "status": "failed",
                    "counts": counts,
                    "error_code": app_error.code,
                    "failed_item_key": failing_item.get("item_key") if failing_item else None,
                }
                snapshot_hash = _canonical_hash(snapshot)
                review = uow.pending_execution_reviews.create(
                    pending_change_id=pending_change_id,
                    status="failed",
                    counts=counts,
                    result_snapshot=snapshot,
                    result_snapshot_hash=snapshot_hash,
                    reviewed_by_actor_type=actor_type,
                    reviewed_by_actor_id=actor_id,
                    metadata={"rolled_back_to_savepoint": True},
                )
                uow.pending_changes.set_verification(
                    pending_change_id,
                    status="failed",
                    snapshot=snapshot,
                    snapshot_hash=snapshot_hash,
                    reviewed_by_actor_id=actor_id,
                )
                uow.write_command_receipts.update_status(
                    pending_change_id=pending_change_id,
                    status="failed",
                    response=snapshot,
                    response_hash=snapshot_hash,
                )
                uow.audit_logs.insert_event(
                    log_type="error_log",
                    action_type="pending_change.apply",
                    event_name="pending_change.apply.failed.v2",
                    actor_type=actor_type,
                    actor_id=actor_id,
                    target_type="pending_changes",
                    target_id=pending_change_id,
                    scope_space_id=pending["scope_space_id"],
                    risk_level=pending["risk_level"],
                    decision="confirm" if pending["risk_level"] == "yellow" else "allow",
                    privacy_level="redacted_snapshot",
                    status="failure",
                    error_code=app_error.code,
                    error_message=app_error.public_message,
                    request_id=request_id,
                    output_data={"review_id": review["id"], "rolled_back": True},
                )
                updated = self._require_pending(uow, pending_change_id)
                deferred_error = app_error
                uow.commit()
            else:
                if confirmation is not None:
                    uow.permission_confirmations.mark_used(str(confirmation["id"]))
                counts = uow.pending_action_items.counts(pending_change_id)
                if len(item_results) == 1 and (pending.get("item_mode") or "single") == "single":
                    # Preserve the historic single-change apply_result contract while
                    # adding PERM-01 item/review metadata around it.
                    parent_result = {
                        **dict(item_results[0]["result"]),
                        "item_mode": "single",
                        "item_results": item_results,
                        "applied_item_count": counts["applied"],
                        "rejected_item_count": counts["rejected"],
                    }
                else:
                    parent_result = {
                        "applied": True,
                        "item_mode": pending.get("item_mode") or "single",
                        "item_results": item_results,
                        "applied_item_count": counts["applied"],
                        "rejected_item_count": counts["rejected"],
                    }
                verification_status = "partial" if counts["rejected"] else "passed"
                snapshot = {
                    "pending_change_id": pending_change_id,
                    "status": "applied",
                    "verification_status": verification_status,
                    "counts": counts,
                    "item_result_hashes": [
                        {"item_key": row["item_key"], "result_hash": _canonical_hash(row["result"])}
                        for row in item_results
                    ],
                }
                snapshot_hash = _canonical_hash(snapshot)
                uow.pending_changes.set_status(
                    pending_change_id,
                    status="applied",
                    confirmation_id=str(confirmation["id"]) if confirmation is not None else None,
                    apply_result=parent_result,
                )
                review = uow.pending_execution_reviews.create(
                    pending_change_id=pending_change_id,
                    status=verification_status,
                    counts=counts,
                    result_snapshot=snapshot,
                    result_snapshot_hash=snapshot_hash,
                    reviewed_by_actor_type=actor_type,
                    reviewed_by_actor_id=actor_id,
                    metadata={"post_execution_review": True},
                )
                uow.pending_changes.set_verification(
                    pending_change_id,
                    status=verification_status,
                    snapshot=snapshot,
                    snapshot_hash=snapshot_hash,
                    reviewed_by_actor_id=actor_id,
                )
                updated = self._require_pending(uow, pending_change_id)
                uow.write_command_receipts.update_status(
                    pending_change_id=pending_change_id,
                    status="applied",
                    response=parent_result,
                    response_hash=_canonical_hash(parent_result),
                )
                uow.audit_logs.insert_event(
                    log_type="mutation_log",
                    action_type="pending_change.apply",
                    event_name="pending_change.applied.v2",
                    actor_type=actor_type,
                    actor_id=actor_id,
                    target_type="pending_changes",
                    target_id=pending_change_id,
                    scope_space_id=updated["scope_space_id"],
                    risk_level=updated["risk_level"],
                    decision="confirm" if updated["risk_level"] == "yellow" else "allow",
                    privacy_level="redacted_snapshot",
                    status="success",
                    reason="Approved pending action items applied and post-execution review was frozen.",
                    user_confirmed=updated["risk_level"] == "yellow",
                    confirmed_at=confirmation["confirmed_at"] if confirmation is not None else None,
                    request_id=request_id,
                    idempotency_key=updated["idempotency_key"],
                    output_data={"apply_result": parent_result, "review_id": review["id"], "review_hash": snapshot_hash},
                )
                try:
                    uow.commit()
                except Exception:
                    self._run_perm_internal_hooks(external_hooks, phase="rollback")
                    raise
                self._run_perm_internal_hooks(external_hooks, phase="post_commit")
        if deferred_error is not None:
            raise deferred_error
        assert updated is not None
        return self._result_for_pending(updated, review=review, idempotent_replay=False)

    def list_changes(
        self,
        *,
        status: str | None = None,
        scope_space_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
        request_context: RequestContext | None = None,
    ) -> list[dict[str, Any]]:
        if request_context is not None and scope_space_id is not None:
            self._assert_scope_access(request_context, scope_space_id, mutation=False)
        visible = self._scope.visible_space_ids(request_context) if request_context is not None else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            rows = uow.pending_changes.list(status=status, scope_space_id=scope_space_id, limit=500, offset=0)
            if visible is not None:
                rows = [row for row in rows if row.get("scope_space_id") in visible]
            rows = rows[offset : offset + limit]
            uow.commit()
        return rows

    def get_change(self, pending_change_id: str, *, request_context: RequestContext | None = None) -> dict[str, Any]:
        return self.get_change_details(pending_change_id, request_context=request_context)["pending_change"]

    def get_change_details(
        self,
        pending_change_id: str,
        *,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            pending = self._require_pending(uow, pending_change_id)
            uow.commit()
        if request_context is not None:
            self._assert_scope_access(request_context, pending.get("scope_space_id"), mutation=False)
        return self._result_for_pending(pending)

    def get_review(self, pending_change_id: str, *, request_context: RequestContext | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            pending = self._require_pending(uow, pending_change_id)
            assert uow.pending_execution_reviews is not None
            review = uow.pending_execution_reviews.latest_for_pending(pending_change_id)
            uow.commit()
        if request_context is not None:
            self._assert_scope_access(request_context, pending.get("scope_space_id"), mutation=False)
        if review is None:
            raise AppError("PTA-PENDING-REVIEW-0404", "Pending execution review not found.", 404)
        return review

    def expire_due_changes(
        self,
        *,
        request_id: str | None = None,
        request_context: RequestContext | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        expired_ids: list[str] = []
        expired_stage_handles: list[str] = []
        visible = self._scope.visible_space_ids(request_context) if request_context is not None else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            assert uow.pending_action_items is not None
            assert uow.permission_confirmations is not None
            assert uow.write_command_receipts is not None
            assert uow.audit_logs is not None
            candidates = uow.pending_changes.list(status="awaiting_confirmation", limit=500)
            for pending in candidates:
                if visible is not None and pending.get("scope_space_id") not in visible:
                    continue
                expires_at = pending.get("expires_at")
                if expires_at and str(expires_at) <= now:
                    pending_id = str(pending["id"])
                    uow.permission_confirmations.mark_expired_for_pending_change(pending_id)
                    remaining = uow.pending_action_items.list_for_pending(pending_id)
                    for item in remaining:
                        if item.get("action_type") == "api_key_ref.create":
                            stage_handle = str((item.get("apply_payload") or {}).get("stage_handle") or "")
                            if stage_handle:
                                expired_stage_handles.append(stage_handle)
                    uow.pending_action_items.set_decisions(
                        pending_id,
                        approved_keys=set(),
                        rejected_keys={str(item["item_key"]) for item in remaining if item["status"] == "pending"},
                    )
                    uow.pending_changes.set_status(pending_id, status="expired")
                    uow.write_command_receipts.update_status(pending_change_id=pending_id, status="expired")
                    expired_ids.append(pending_id)
            if expired_ids:
                uow.audit_logs.insert_event(
                    log_type="permission_log",
                    action_type="pending_change.expire_due",
                    event_name="pending_change.expired.v2",
                    actor_type=request_context.actor_type if request_context else "system",
                    actor_id=request_context.actor_id if request_context else None,
                    target_type="pending_changes",
                    risk_level="yellow",
                    decision="not_applicable",
                    privacy_level="redacted_snapshot",
                    status="success",
                    request_id=request_id,
                    output_data={"expired_ids": expired_ids},
                )
            uow.commit()
        if expired_stage_handles:
            from private_ai_terminal.services.api_key_service import ApiKeyService

            key_service = ApiKeyService(self._settings)
            for stage_handle in expired_stage_handles:
                key_service.discard_pending_stage(stage_handle)
        return {"expired_count": len(expired_ids), "expired_ids": expired_ids}

    @staticmethod
    def idempotency_scope_for_context(context: RequestContext) -> str:
        session_hash = hashlib.sha256(context.session_id.encode("utf-8")).hexdigest()[:24]
        return f"session:{session_hash}:scope:{context.active_space_id}"

    def _find_by_idempotency_key(self, idempotency_key: str | None, *, idempotency_scope: str) -> dict[str, Any] | None:
        if not idempotency_key:
            return None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.pending_changes is not None
            existing = uow.pending_changes.get_by_idempotency_key(idempotency_key, idempotency_scope=idempotency_scope)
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
            assert uow.write_command_receipts is not None
            pending_id = str(pending["id"])
            uow.permission_confirmations.mark_expired_for_pending_change(pending_id)
            uow.pending_changes.set_status(pending_id, status="expired")
            uow.write_command_receipts.update_status(pending_change_id=pending_id, status="expired")
            raise AppError("PTA-PENDING-1003", "Pending change confirmation window expired.", 409)

    def _pending_scope_for_access(self, pending_change_id: str) -> str | None:
        # SQLiteUnitOfWork starts BEGIN IMMEDIATE. Resolve and validate scope before
        # the mutation UoW so a nested scope lookup cannot self-block on SQLite.
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            pending = self._require_pending(uow, pending_change_id)
            scope_space_id = pending.get("scope_space_id")
            uow.commit()
        return str(scope_space_id) if scope_space_id is not None else None

    def _require_pending(self, uow: SQLiteUnitOfWork, pending_change_id: str) -> dict[str, Any]:
        assert uow.pending_changes is not None
        pending = uow.pending_changes.get(pending_change_id)
        if pending is None:
            raise AppError("PTA-PENDING-0404", "Pending change not found.", 404)
        return pending

    def _result_for_pending(
        self,
        pending: dict[str, Any],
        *,
        policy_decision: dict[str, Any] | None = None,
        confirmation: dict[str, Any] | None = None,
        review: dict[str, Any] | None = None,
        idempotent_replay: bool | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            result = self._result_for_pending_in_uow(
                uow,
                pending,
                policy_decision=policy_decision,
                confirmation=confirmation,
                review=review,
                idempotent_replay=idempotent_replay,
            )
            uow.commit()
        return result

    @staticmethod
    def _result_for_pending_in_uow(
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        *,
        policy_decision: dict[str, Any] | None = None,
        confirmation: dict[str, Any] | None = None,
        review: dict[str, Any] | None = None,
        idempotent_replay: bool | None = None,
    ) -> dict[str, Any]:
        assert uow.pending_action_items is not None
        assert uow.pending_execution_reviews is not None
        items = uow.pending_action_items.list_for_pending(str(pending["id"]))
        latest_review = review or uow.pending_execution_reviews.latest_for_pending(str(pending["id"]))
        result: dict[str, Any] = {
            "pending_change": pending,
            "action_items": items,
            "execution_review": latest_review,
        }
        if policy_decision is not None:
            result["policy_decision"] = policy_decision
        if confirmation is not None or idempotent_replay is not None:
            result["confirmation"] = confirmation
        if idempotent_replay is not None:
            result["idempotent_replay"] = idempotent_replay
        return result

    def _assert_scope_access(self, context: RequestContext, scope_space_id: str | None, *, mutation: bool) -> None:
        if context.is_root_scope:
            return
        if not scope_space_id:
            if mutation:
                raise AppError("PTA-PENDING-SCOPE-0403", "Unscoped pending changes require Root Chat.", 403)
            raise AppError("PTA-PENDING-0404", "Pending change not found.", 404)
        try:
            self._scope.assert_space_access(context, str(scope_space_id), mutation=mutation)
        except AppError as exc:
            if mutation:
                raise AppError("PTA-PENDING-SCOPE-0403", "Pending change is outside the active caller scope.", 403) from exc
            raise AppError("PTA-PENDING-0404", "Pending change not found.", 404) from exc

    @staticmethod
    def _normalize_items(
        *,
        change_type: str,
        target_type: str,
        target_id: str | None,
        before: dict[str, Any] | None,
        proposed_after: dict[str, Any] | None,
        apply_payload: dict[str, Any] | None,
        metadata: dict[str, Any] | None,
        items: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        source = items or [
            {
                "item_key": "default",
                "action_type": change_type,
                "target_type": target_type,
                "target_id": target_id,
                "before": before or {},
                "proposed_after": proposed_after or {},
                "apply_payload": apply_payload or {},
                "metadata": metadata or {},
                "is_required": True,
            }
        ]
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, raw in enumerate(source):
            item_key = str(raw.get("item_key") or f"item-{index + 1}").strip()
            if not item_key or item_key in seen:
                raise AppError("PTA-PENDING-ITEM-1006", "Pending action item keys must be non-empty and unique.", 400)
            seen.add(item_key)
            action_type = str(raw.get("action_type") or "").strip()
            if not action_type:
                raise AppError("PTA-PENDING-ITEM-1007", "Pending action item action_type is required.", 400)
            normalized.append(
                {
                    "item_key": item_key,
                    "action_type": action_type,
                    "target_type": str(raw.get("target_type") or target_type),
                    "target_id": raw.get("target_id", target_id),
                    "before": dict(raw.get("before") or {}),
                    "proposed_after": dict(raw.get("proposed_after") or {}),
                    "apply_payload": dict(raw.get("apply_payload") or {}),
                    "metadata": dict(raw.get("metadata") or {}),
                    "is_required": bool(raw.get("is_required", False)),
                }
            )
        return normalized

    def _run_perm_internal_hooks(self, hook_groups: list[dict[str, Any]], *, phase: str) -> None:
        if not hook_groups:
            return
        from private_ai_terminal.services.api_key_service import ApiKeyService

        key_service = ApiKeyService(self._settings)
        for group in hook_groups:
            for hook in list(group.get(phase) or []):
                key_service.cleanup_pending_hook(dict(hook), phase=phase)

    def _discard_staged_credentials(self, items: list[dict[str, Any]]) -> None:
        tokens = [
            str((item.get("apply_payload") or {}).get("stage_handle") or "")
            for item in items
            if item.get("action_type") == "api_key_ref.create"
        ]
        if not any(tokens):
            return
        from private_ai_terminal.services.api_key_service import ApiKeyService

        service = ApiKeyService(self._settings)
        for token in tokens:
            if token:
                service.discard_pending_stage(token)

    def _apply_registered_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
        *,
        item_count: int,
    ) -> dict[str, Any]:
        action_type = str(item["action_type"])
        if action_type == "noop.audit_only":
            return {
                "applied": True,
                "framework": "noop.audit_only",
                "target_type": item["target_type"],
                "target_id": item.get("target_id"),
            }
        if action_type.startswith("api_key_ref."):
            from private_ai_terminal.services.api_key_service import ApiKeyService

            return ApiKeyService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("space."):
            from private_ai_terminal.services.space_service import SpaceService

            return SpaceService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("prompt."):
            from private_ai_terminal.services.prompt_service import PromptService

            return PromptService.apply_pending_item(uow, pending, item)
        if action_type.startswith("model_instance."):
            from private_ai_terminal.services.model_instance_service import ModelInstanceService

            return ModelInstanceService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("provider_group.") or action_type.startswith("provider_config.") or action_type.startswith("model_role_assignment."):
            from private_ai_terminal.services.provider_role_service import ProviderRoleService

            return ProviderRoleService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("search_config."):
            from private_ai_terminal.services.search_service import SearchService

            return SearchService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("compression_config."):
            from private_ai_terminal.services.compression_worker_service import CompressionWorkerService

            return CompressionWorkerService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("project."):
            from private_ai_terminal.services.project_workspace_service import ProjectWorkspaceService

            return ProjectWorkspaceService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("mcp_server.") or action_type == "mcp_config.import":
            from private_ai_terminal.services.mcp_service import MCPService

            return MCPService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("media_config."):
            from private_ai_terminal.services.media_service import MediaService

            return MediaService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("capability_registry.") or action_type.startswith("capability_binding."):
            from private_ai_terminal.services.capability_service import CapabilityService

            return CapabilityService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("skill_definition.") or action_type.startswith("skill_binding."):
            from private_ai_terminal.services.skill_service import SkillService

            return SkillService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("worldbook_entry."):
            from private_ai_terminal.services.worldbook_service import WorldbookService

            return WorldbookService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("reflection_lesson."):
            from private_ai_terminal.services.reflection_service import ReflectionService

            return ReflectionService(self._settings).apply_pending_item(uow, pending, item)
        if action_type == "backup_transfer.authorize":
            from private_ai_terminal.services.backup_transfer_permission_service import BackupTransferPermissionService

            return BackupTransferPermissionService(self._settings).apply_pending_item(uow, pending, item)
        if action_type.startswith("memory.timeline_digest.") or action_type.startswith("memory.future_hook.") or action_type == "memory_card.decay.recalculate":
            from private_ai_terminal.services.memory_recall_service import MemoryRecallService

            return MemoryRecallService(self._settings).apply_pending_item(uow, pending, item)
        if action_type == "settings.set":
            assert uow.settings is not None
            assert uow.audit_logs is not None
            payload = item.get("apply_payload") or {}
            key = str(payload.get("key") or "").strip()
            scope_type = str(payload.get("scope_type") or "global")
            scope_id = payload.get("scope_id")
            if not key:
                raise AppError("PTA-SETTING-1000", "Setting key cannot be empty.", 400)
            if scope_type not in {"global", "system", "space", "object"}:
                raise AppError("PTA-SETTING-1001", "Invalid setting scope_type.", 400)
            if scope_type in {"space", "object"} and not scope_id:
                raise AppError("PTA-SETTING-1002", "space or object settings require scope_id.", 400)
            if scope_type in {"global", "system"} and scope_id:
                raise AppError("PTA-SETTING-1003", "global or system settings cannot have scope_id.", 400)
            before = uow.settings.get_row(key, scope_type=scope_type, scope_id=scope_id)
            setting_id = uow.settings.set_value(
                key,
                payload.get("value"),
                scope_type=scope_type,
                scope_id=scope_id,
                metadata=payload.get("metadata") or {},
                is_secret=False,
            )
            after = uow.settings.get_row(key, scope_type=scope_type, scope_id=scope_id)
            uow.audit_logs.insert_event(
                log_type="mutation_log",
                action_type="settings.set",
                event_name="settings.set.applied.v2",
                actor_type=str(pending.get("proposed_by_actor_type") or "system"),
                actor_id=pending.get("proposed_by_actor_id"),
                target_type="settings",
                target_id=setting_id,
                scope_space_id=pending.get("scope_space_id"),
                risk_level=str(pending.get("risk_level") or "yellow"),
                decision="confirm" if pending.get("risk_level") == "yellow" else "allow",
                privacy_level="redacted_snapshot",
                status="success",
                user_confirmed=pending.get("risk_level") == "yellow",
                before=self._redaction.redact_snapshot(before, privacy_level="redacted_snapshot"),
                after=self._redaction.redact_snapshot(after, privacy_level="redacted_snapshot"),
                metadata={"pending_change_id": pending["id"], "pending_action_item_id": item["id"]},
            )
            return {"applied": True, "framework": action_type, "setting_id": setting_id, "key": key}
        if item_count == 1 and action_type == str(pending["change_type"]):
            return self._apply_with_registered_framework(uow, pending)
        raise AppError("PTA-PENDING-ITEM-0501", "No registered applier exists for this pending action item.", 501)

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
        if pending["change_type"] == "cli_change_set":
            from private_ai_terminal.services.cli_change_application_service import CliChangeApplicationService

            return CliChangeApplicationService.apply_pending_change(self._settings, uow, pending)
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
