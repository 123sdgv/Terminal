"""V42 CAP-01 capability registry and effective-capability kernel."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.request_scope_service import RequestScopeService

CAPABILITY_KINDS = {"tool", "mcp", "skill", "api", "model", "sandbox", "runtime", "memory", "media", "file"}
LIFECYCLE_STATES = {"configured", "shell", "available", "production_ready", "disabled"}
RISK_LEVELS = {"green", "yellow", "red"}
INVOCATION_FINAL_STATES = {"succeeded", "failed", "cancelled", "blocked"}
EXTERNAL_MODEL_TYPES = {"room_external_model", "compression_worker", "tool_model"}
_SAFE_SUMMARY_KEYS = {
    "operation",
    "provider",
    "status",
    "item_count",
    "result_count",
    "source_count",
    "duration_ms",
    "error_code",
    "mode",
    "kind",
}


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _safe_summary(value: dict[str, Any] | None) -> dict[str, Any]:
    """Store shape and approved metadata, never arbitrary tool input/output bodies."""

    source = dict(value or {})
    summary: dict[str, Any] = {"keys": sorted(str(key) for key in source)}
    field_types: dict[str, str] = {}
    sizes: dict[str, int] = {}
    for key, item in source.items():
        name = str(key)
        if item is None:
            field_types[name] = "null"
        elif isinstance(item, bool):
            field_types[name] = "boolean"
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            field_types[name] = "number"
        elif isinstance(item, str):
            field_types[name] = "string"
            sizes[name] = len(item)
        elif isinstance(item, list):
            field_types[name] = "array"
            sizes[name] = len(item)
        elif isinstance(item, dict):
            field_types[name] = "object"
            sizes[name] = len(item)
        else:
            field_types[name] = type(item).__name__
        if name in _SAFE_SUMMARY_KEYS and isinstance(item, (str, int, float, bool)):
            summary[name] = item
    summary["field_types"] = field_types
    if sizes:
        summary["sizes"] = sizes
    return summary


class CapabilityService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._scope = RequestScopeService(settings)

    def list_registry(
        self,
        *,
        request_context: RequestContext,
        enabled: bool | None = None,
        capability_kind: str | None = None,
        lifecycle_state: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_root(request_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capabilities is not None
            values = uow.capabilities.list(
                enabled=enabled,
                capability_kind=capability_kind,
                lifecycle_state=lifecycle_state,
            )
            uow.commit()
        return values

    def get_registry_item(self, capability_key: str, *, request_context: RequestContext) -> dict[str, Any]:
        self._require_root(request_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capabilities is not None
            value = uow.capabilities.get_by_key(capability_key)
            uow.commit()
        if value is None:
            raise AppError("PTA-CAP-0404", "Capability not found.", 404)
        return value

    def preflight_create(self, payload: dict[str, Any], *, request_context: RequestContext) -> dict[str, Any]:
        self._require_root(request_context)
        normalized = self._normalize_registry_payload(payload, partial=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capabilities is not None
            if uow.capabilities.get_by_key(str(normalized["capability_key"])) is not None:
                raise AppError("PTA-CAP-0409", "Capability key already exists.", 409)
            uow.commit()
        return normalized

    def preflight_update(
        self,
        capability_key: str,
        payload: dict[str, Any],
        *,
        request_context: RequestContext,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self._require_root(request_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capabilities is not None
            before = uow.capabilities.get_by_key(capability_key)
            uow.commit()
        if before is None:
            raise AppError("PTA-CAP-0404", "Capability not found.", 404)
        updates = self._normalize_registry_payload(payload, partial=True)
        proposed = {**before, **updates}
        proposed.pop("metadata_json", None)
        return before, proposed

    def preflight_binding(
        self,
        *,
        space_id: str,
        capability_key: str,
        enabled: bool,
        binding_policy: dict[str, Any] | None,
        metadata: dict[str, Any] | None,
        request_context: RequestContext,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capabilities is not None
            assert uow.space_capability_bindings is not None
            capability = uow.capabilities.get_by_key(capability_key)
            if capability is None:
                raise AppError("PTA-CAP-0404", "Capability not found.", 404)
            before = uow.space_capability_bindings.get_for_space_capability(space_id, str(capability["id"]))
            uow.commit()
        if enabled and (not capability["enabled"] or capability["lifecycle_state"] == "disabled"):
            raise AppError("PTA-CAP-1004", "Disabled capabilities cannot be mounted.", 400)
        proposed = {
            "space_id": space_id,
            "capability_id": capability["id"],
            "capability_key": capability["capability_key"],
            "enabled": bool(enabled),
            "binding_policy": dict(binding_policy or {}),
            "metadata": dict(metadata or {}),
        }
        return before, proposed

    def list_bindings(
        self,
        *,
        space_id: str,
        request_context: RequestContext,
        enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        self._scope.assert_space_access(request_context, space_id, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.space_capability_bindings is not None
            values = uow.space_capability_bindings.list_for_space(space_id, enabled=enabled)
            uow.commit()
        return values

    def replace_turn_selection(
        self,
        *,
        turn_id: str,
        space_id: str,
        capability_keys: list[str],
        request_context: RequestContext,
        metadata: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if not turn_id.strip():
            raise AppError("PTA-CAP-TURN-1000", "turn_id is required.", 400)
        self._scope.assert_space_access(request_context, space_id, mutation=True)
        unique_keys = list(dict.fromkeys(key.strip() for key in capability_keys if key.strip()))
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capabilities is not None
            assert uow.space_capability_bindings is not None
            assert uow.turn_capability_selections is not None
            capability_ids: list[str] = []
            for capability_key in unique_keys:
                capability = uow.capabilities.get_by_key(capability_key)
                if capability is None:
                    raise AppError("PTA-CAP-0404", f"Capability not found: {capability_key}", 404)
                binding = uow.space_capability_bindings.get_for_space_capability(space_id, str(capability["id"]))
                if (
                    binding is None
                    or not binding["enabled"]
                    or not capability["enabled"]
                    or capability["lifecycle_state"] == "disabled"
                ):
                    raise AppError(
                        "PTA-CAP-TURN-0403",
                        "A turn can enable only capabilities explicitly mounted in the same Space.",
                        403,
                        details={"capability_key": capability_key, "space_id": space_id},
                    )
                capability_ids.append(str(capability["id"]))
            values = uow.turn_capability_selections.replace(
                turn_id=turn_id,
                space_id=space_id,
                capability_ids=capability_ids,
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                metadata=metadata or {},
            )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type="capability.turn_selection.replace",
                event_name="capability.turn_selection.replaced.v1",
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                target_type="turn_capability_selections",
                target_id=turn_id,
                scope_space_id=space_id,
                risk_level="green",
                decision="allow",
                privacy_level="index_only",
                status="success",
                input_data={"capability_keys": unique_keys, "count": len(unique_keys)},
                output_data={"turn_id": turn_id, "selected_count": len(values)},
                metadata={"capability_bodies_recorded": False},
            )
            uow.commit()
        return values

    def get_turn_selection(
        self,
        *,
        turn_id: str,
        space_id: str,
        request_context: RequestContext,
    ) -> list[dict[str, Any]]:
        self._scope.assert_space_access(request_context, space_id, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.turn_capability_selections is not None
            values = uow.turn_capability_selections.list(turn_id=turn_id, space_id=space_id)
            uow.commit()
        return values

    def calculate_effective(
        self,
        *,
        space_id: str,
        turn_id: str | None = None,
        model_instance_id: str | None = None,
        request_context: RequestContext | None = None,
        persist_snapshot: bool = False,
    ) -> dict[str, Any]:
        if request_context is not None:
            self._scope.assert_space_access(request_context, space_id, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.space_capability_bindings is not None
            assert uow.turn_capability_selections is not None
            assert uow.capability_invocations is not None
            assert uow.capability_snapshots is not None
            bindings = uow.space_capability_bindings.list_for_space(space_id)
            selected_keys = {
                row["capability_key"]
                for row in (uow.turn_capability_selections.list(turn_id=turn_id, space_id=space_id) if turn_id else [])
                if row["enabled"]
            }
            model: dict[str, Any] | None = None
            if model_instance_id is not None:
                assert uow.model_instances is not None
                model = uow.model_instances.get(model_instance_id)
                if model is None:
                    raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
            invocation_keys: set[str] = set()
            if turn_id:
                invocation_keys = {
                    row["capability_key"]
                    for row in uow.capability_invocations.list(space_id=space_id, turn_id=turn_id, limit=1000)
                    if row["status"] in {"running", "succeeded", "failed", "cancelled"}
                }
            entries: list[dict[str, Any]] = []
            for binding in bindings:
                key = str(binding["capability_key"])
                configured = bool(binding["capability_enabled"]) and binding["lifecycle_state"] != "disabled"
                mounted = bool(binding["enabled"])
                turn_enabled = True if turn_id is None else key in selected_keys
                model_allowed = self._model_allows(model, key)
                usable = configured and mounted and turn_enabled and model_allowed
                reasons: list[str] = []
                if not configured:
                    reasons.append("capability_disabled")
                if not mounted:
                    reasons.append("binding_disabled")
                if not turn_enabled:
                    reasons.append("not_enabled_for_turn")
                if not model_allowed:
                    reasons.append("model_not_granted")
                entries.append(
                    {
                        "capability_id": binding["capability_id"],
                        "capability_key": key,
                        "display_name": binding["display_name"],
                        "capability_kind": binding["capability_kind"],
                        "lifecycle_state": binding["lifecycle_state"],
                        "risk_level": binding["risk_level"],
                        "requires_network": binding["requires_network"],
                        "requires_confirmation": binding["requires_confirmation"],
                        "binding_id": binding["id"],
                        "configured": configured,
                        "mounted": mounted,
                        "turn_enabled": turn_enabled,
                        "model_allowed": model_allowed,
                        "effective": usable,
                        "actual_called": key in invocation_keys,
                        "denial_reasons": reasons,
                    }
                )
            snapshot = {
                "space_id": space_id,
                "turn_id": turn_id,
                "model_instance_id": model_instance_id,
                "inheritance": "none",
                "configured_count": sum(1 for item in entries if item["configured"]),
                "mounted_count": sum(1 for item in entries if item["mounted"]),
                "turn_enabled_count": sum(1 for item in entries if item["turn_enabled"]),
                "effective_count": sum(1 for item in entries if item["effective"]),
                "actual_called_count": sum(1 for item in entries if item["actual_called"]),
                "capabilities": entries,
            }
            snapshot_hash = _canonical_hash(snapshot)
            result: dict[str, Any] = {**snapshot, "snapshot_hash": snapshot_hash}
            if persist_snapshot:
                frozen = uow.capability_snapshots.create(
                    space_id=space_id,
                    turn_id=turn_id,
                    model_instance_id=model_instance_id,
                    snapshot=snapshot,
                    snapshot_hash=snapshot_hash,
                    metadata={"source": "CapabilityService.calculate_effective", "content_bodies_recorded": False},
                )
                result["snapshot_id"] = frozen["id"]
            uow.commit()
        return result

    def start_invocation(
        self,
        *,
        capability_key: str,
        space_id: str,
        turn_id: str,
        model_instance_id: str | None = None,
        actor_type: str = "system",
        actor_id: str | None = None,
        input_data: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        effective = self.calculate_effective(
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            persist_snapshot=True,
        )
        entry = next((item for item in effective["capabilities"] if item["capability_key"] == capability_key), None)
        if entry is None or not entry["effective"]:
            raise AppError(
                "PTA-CAP-INVOKE-0403",
                "Capability invocation requires an enabled registry item, an explicit same-Space mount, and turn enablement.",
                403,
                details={"capability_key": capability_key, "space_id": space_id, "turn_id": turn_id},
            )
        raw_input = dict(input_data or {})
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_invocations is not None
            assert uow.audit_logs is not None
            invocation = uow.capability_invocations.create(
                capability_id=str(entry["capability_id"]),
                binding_id=str(entry["binding_id"]),
                space_id=space_id,
                turn_id=turn_id,
                model_instance_id=model_instance_id,
                actor_type=actor_type,
                actor_id=actor_id,
                input_summary=_safe_summary(raw_input),
                input_hash=_canonical_hash(raw_input),
                metadata={**dict(metadata or {}), "effective_snapshot_hash": effective["snapshot_hash"]},
            )
            uow.audit_logs.insert_event(
                log_type="execution_log",
                action_type="capability.invoke",
                event_name="capability.invocation.started.v1",
                actor_type=actor_type,
                actor_id=actor_id,
                target_type="capability_invocations",
                target_id=invocation["id"],
                scope_space_id=space_id,
                risk_level=str(entry["risk_level"]),
                decision="allow",
                privacy_level="index_only",
                status="pending",
                input_data={"capability_key": capability_key, "turn_id": turn_id, "input_hash": invocation["input_hash"]},
                output_data={"invocation_id": invocation["id"]},
                metadata={"raw_input_recorded": False, "effective_snapshot_hash": effective["snapshot_hash"]},
            )
            uow.commit()
        return invocation

    def finish_invocation(
        self,
        invocation_id: str,
        *,
        status: str,
        output_data: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        if status not in INVOCATION_FINAL_STATES:
            raise AppError("PTA-CAP-INVOKE-1002", "Invalid final invocation status.", 400)
        raw_output = dict(output_data or {})
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_invocations is not None
            assert uow.audit_logs is not None
            current = uow.capability_invocations.get(invocation_id)
            if current is None:
                raise AppError("PTA-CAP-INVOKE-0404", "Capability invocation not found.", 404)
            if current["status"] != "running":
                raise AppError("PTA-CAP-INVOKE-0409", "Capability invocation is already final.", 409)
            invocation = uow.capability_invocations.finish(
                invocation_id,
                status=status,
                output_summary=_safe_summary(raw_output),
                output_hash=_canonical_hash(raw_output),
                error_code=error_code,
                error_message=(error_message or "")[:500] or None,
            )
            uow.audit_logs.insert_event(
                log_type="execution_log",
                action_type="capability.invoke.finish",
                event_name="capability.invocation.finished.v1",
                actor_type=str(current["requested_by_actor_type"]),
                actor_id=current.get("requested_by_actor_id"),
                target_type="capability_invocations",
                target_id=invocation_id,
                scope_space_id=str(current["space_id"]),
                risk_level="green",
                decision="allow",
                privacy_level="index_only",
                status="success" if status == "succeeded" else ("blocked" if status == "blocked" else "failure"),
                input_data={"capability_key": current["capability_key"], "turn_id": current["turn_id"]},
                output_data={"status": status, "output_hash": invocation["output_hash"], "error_code": error_code},
                metadata={"raw_output_recorded": False},
            )
            uow.commit()
        return invocation

    def list_invocations(
        self,
        *,
        space_id: str,
        request_context: RequestContext,
        turn_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        self._scope.assert_space_access(request_context, space_id, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_invocations is not None
            values = uow.capability_invocations.list(space_id=space_id, turn_id=turn_id, limit=limit)
            uow.commit()
        return values

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        assert uow.capabilities is not None
        assert uow.space_capability_bindings is not None
        assert uow.audit_logs is not None
        action_type = str(item["action_type"])
        payload = dict(item.get("apply_payload") or {})
        if action_type == "capability_registry.create":
            created = uow.capabilities.create(**payload)
            result = {"capability": created}
        elif action_type == "capability_registry.update":
            capability = uow.capabilities.get_by_key(str(payload.get("capability_key") or ""))
            if capability is None:
                raise AppError("PTA-CAP-0404", "Capability not found.", 404)
            updates = dict(payload.get("updates") or {})
            updated = uow.capabilities.update(str(capability["id"]), **updates)
            result = {"capability": updated}
        elif action_type in {"capability_binding.mount", "capability_binding.unmount"}:
            capability = uow.capabilities.get_by_key(str(payload.get("capability_key") or ""))
            if capability is None:
                raise AppError("PTA-CAP-0404", "Capability not found.", 404)
            enabled = action_type == "capability_binding.mount"
            if enabled and (not capability["enabled"] or capability["lifecycle_state"] == "disabled"):
                raise AppError("PTA-CAP-1004", "Disabled capabilities cannot be mounted.", 400)
            binding = uow.space_capability_bindings.upsert(
                space_id=str(payload["space_id"]),
                capability_id=str(capability["id"]),
                enabled=enabled,
                binding_policy=dict(payload.get("binding_policy") or {}),
                mounted_by_pending_change_id=str(pending["id"]),
                metadata=dict(payload.get("metadata") or {}),
            )
            result = {"binding": binding}
        else:
            raise AppError("PTA-CAP-APPLY-0501", "Unsupported capability pending action.", 501)
        uow.audit_logs.insert_event(
            log_type="mutation_log",
            action_type=action_type,
            event_name=f"{action_type}.applied.v1",
            actor_type=str(pending.get("proposed_by_actor_type") or "system"),
            actor_id=pending.get("proposed_by_actor_id"),
            target_type=str(item.get("target_type") or "capabilities"),
            target_id=item.get("target_id"),
            scope_space_id=pending.get("scope_space_id"),
            risk_level=str(pending.get("risk_level") or "yellow"),
            decision="confirm",
            privacy_level="redacted_snapshot",
            status="success",
            user_confirmed=True,
            before=item.get("before") or {},
            after=result,
            metadata={"pending_change_id": pending["id"], "pending_action_item_id": item["id"]},
        )
        return {"applied": True, "framework": action_type, **result}

    @staticmethod
    def _model_allows(model: dict[str, Any] | None, capability_key: str) -> bool:
        if model is None:
            return True
        if model.get("system_identity_type") not in EXTERNAL_MODEL_TYPES:
            return True
        return capability_key in set(model.get("allowed_tools") or [])

    @staticmethod
    def _require_root(context: RequestContext) -> None:
        if not context.is_root_scope or not context.can_manage_root:
            raise AppError("PTA-CAP-SCOPE-0403", "Only Root Chat may manage the global capability registry.", 403)

    @staticmethod
    def _normalize_registry_payload(payload: dict[str, Any], *, partial: bool) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if not partial or "capability_key" in payload:
            key = str(payload.get("capability_key") or "").strip()
            if not key or any(character not in "abcdefghijklmnopqrstuvwxyz0123456789._-" for character in key):
                raise AppError("PTA-CAP-1000", "capability_key must use lowercase letters, numbers, dot, dash, or underscore.", 400)
            result["capability_key"] = key
        if not partial or "display_name" in payload:
            name = str(payload.get("display_name") or "").strip()
            if not name:
                raise AppError("PTA-CAP-1001", "display_name is required.", 400)
            result["display_name"] = name
        if not partial or "capability_kind" in payload:
            kind = str(payload.get("capability_kind") or "")
            if kind not in CAPABILITY_KINDS:
                raise AppError("PTA-CAP-1002", "Invalid capability_kind.", 400)
            result["capability_kind"] = kind
        if not partial or "lifecycle_state" in payload:
            state = str(payload.get("lifecycle_state") or "configured")
            if state not in LIFECYCLE_STATES:
                raise AppError("PTA-CAP-1003", "Invalid lifecycle_state.", 400)
            result["lifecycle_state"] = state
        if not partial or "risk_level" in payload:
            risk = str(payload.get("risk_level") or "green")
            if risk not in RISK_LEVELS:
                raise AppError("PTA-CAP-1005", "Invalid risk_level.", 400)
            result["risk_level"] = risk
        for key, default in (
            ("enabled", True),
            ("requires_network", False),
            ("requires_confirmation", False),
        ):
            if not partial or key in payload:
                result[key] = bool(payload.get(key, default))
        for key, default in (
            ("implementation_ref", ""),
            ("description", ""),
            ("version", "v1"),
        ):
            if not partial or key in payload:
                result[key] = str(payload.get(key, default) or default)
        if not partial or "metadata" in payload:
            result["metadata"] = dict(payload.get("metadata") or {})
        return result
