"""V42 CTX-01 frozen capability results and explicit context grants."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.request_scope_service import RequestScopeService

MAX_CONTEXT_TEXT_CHARS = 262_144


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class CapabilityResultService:
    """Owns the only context-safe result envelope backed by an invocation receipt."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._scope = RequestScopeService(settings)

    def register_result(
        self,
        *,
        invocation_id: str,
        source_type: str,
        source_id: str,
        context_text: str,
        context: dict[str, Any] | None = None,
        source_version_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        source_type = source_type.strip()
        source_id = source_id.strip()
        if not source_type or not source_id:
            raise AppError("PTA-CTX-RESULT-1000", "source_type and source_id are required.", 400)
        if len(context_text) > MAX_CONTEXT_TEXT_CHARS:
            raise AppError("PTA-CTX-RESULT-1001", "Context result text is too large.", 400)
        payload = {"text": context_text, "context": dict(context or {})}
        context_hash = _canonical_hash(payload)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_invocations is not None
            assert uow.capability_context_results is not None
            assert uow.audit_logs is not None
            invocation = uow.capability_invocations.get(invocation_id)
            if invocation is None:
                raise AppError("PTA-CAP-INVOKE-0404", "Capability invocation not found.", 404)
            if invocation["status"] != "succeeded":
                raise AppError(
                    "PTA-CTX-RESULT-0409",
                    "Only a succeeded capability invocation can produce a context result.",
                    409,
                )
            existing = uow.capability_context_results.get_by_invocation(invocation_id)
            if existing is not None:
                if existing["context_hash"] != context_hash:
                    raise AppError(
                        "PTA-CTX-RESULT-0409",
                        "The capability invocation already has a different frozen result.",
                        409,
                    )
                uow.commit()
                return existing
            result = uow.capability_context_results.create(
                capability_invocation_id=invocation_id,
                capability_id=str(invocation["capability_id"]),
                capability_key=str(invocation["capability_key"]),
                space_id=str(invocation["space_id"]),
                turn_id=str(invocation["turn_id"]),
                model_instance_id=invocation.get("model_instance_id"),
                source_type=source_type,
                source_id=source_id,
                source_version_id=source_version_id,
                context_text=context_text,
                context_json=dict(context or {}),
                context_hash=context_hash,
                metadata={
                    **dict(metadata or {}),
                    "frozen_from_succeeded_invocation": True,
                    "raw_invocation_body_recorded": False,
                },
            )
            uow.audit_logs.insert_event(
                log_type="context_build_log",
                action_type="capability.result.register",
                event_name="capability.context_result.registered.v1",
                actor_type=str(invocation["requested_by_actor_type"]),
                actor_id=invocation.get("requested_by_actor_id"),
                target_type="capability_context_results",
                target_id=str(result["id"]),
                scope_space_id=str(invocation["space_id"]),
                risk_level="green",
                decision="allow",
                privacy_level="index_only",
                status="success",
                input_data={
                    "capability_key": invocation["capability_key"],
                    "source_type": source_type,
                    "source_id": source_id,
                },
                output_data={"context_hash": context_hash, "context_status": "available"},
                metadata={"context_body_recorded_in_protected_result_table": True},
            )
            uow.commit()
        return result

    def get_result(self, result_id: str, *, request_context: RequestContext) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_context_results is not None
            result = uow.capability_context_results.get(result_id)
            uow.commit()
        if result is None:
            raise AppError("PTA-CTX-RESULT-0404", "Capability context result not found.", 404)
        self._scope.assert_space_access(request_context, str(result["space_id"]), mutation=False)
        return result

    def grant_context(self, result_id: str, *, request_context: RequestContext) -> dict[str, Any]:
        return self._set_context_status(result_id, status="granted", request_context=request_context)

    def revoke_context(self, result_id: str, *, request_context: RequestContext) -> dict[str, Any]:
        return self._set_context_status(result_id, status="revoked", request_context=request_context)

    def list_explicit_for_context(
        self,
        *,
        result_ids: list[str],
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        if not result_ids:
            return []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_context_results is not None
            values = uow.capability_context_results.list_explicit(
                result_ids=result_ids,
                space_id=space_id,
                turn_id=turn_id,
                limit=limit,
            )
            uow.commit()
        return [
            item
            for item in values
            if item["context_status"] == "granted"
            and item["invocation_status"] == "succeeded"
            and (item.get("model_instance_id") is None or item.get("model_instance_id") == model_instance_id)
        ]

    def _set_context_status(
        self,
        result_id: str,
        *,
        status: str,
        request_context: RequestContext,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_context_results is not None
            before = uow.capability_context_results.get(result_id)
            uow.commit()
        if before is None:
            raise AppError("PTA-CTX-RESULT-0404", "Capability context result not found.", 404)
        self._scope.assert_space_access(request_context, str(before["space_id"]), mutation=True)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_context_results is not None
            assert uow.audit_logs is not None
            current = uow.capability_context_results.get(result_id)
            if current is None:
                raise AppError("PTA-CTX-RESULT-0404", "Capability context result not found.", 404)
            after = uow.capability_context_results.set_context_status(
                result_id,
                status=status,
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
            )
            uow.audit_logs.insert_event(
                log_type="permission_log",
                action_type=f"capability.result.context_{status}",
                event_name=f"capability.context_result.{status}.v1",
                actor_type=request_context.actor_type,
                actor_id=request_context.actor_id,
                target_type="capability_context_results",
                target_id=result_id,
                scope_space_id=str(current["space_id"]),
                risk_level="green",
                decision="allow",
                privacy_level="index_only",
                status="success",
                input_data={"before_status": current["context_status"]},
                output_data={"context_status": after["context_status"]},
                metadata={"permission_grant": False, "context_selection_only": True},
            )
            uow.commit()
        return after

