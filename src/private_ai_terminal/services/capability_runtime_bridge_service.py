"""Trusted internal bridge from real runtime execution to capability receipts."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.capability_result_service import CapabilityResultService
from private_ai_terminal.services.capability_service import CapabilityService

_FINAL_STATES = {"succeeded", "failed", "cancelled", "blocked"}


class CapabilityRuntimeBridgeService:
    """Idempotently closes invocation receipts and freezes successful results.

    This is an internal-only adapter boundary. Public HTTP clients cannot register
    a capability result body through this service.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._capabilities = CapabilityService(settings)
        self._results = CapabilityResultService(settings)

    def start(
        self,
        *,
        capability_key: str,
        space_id: str,
        turn_id: str,
        model_instance_id: str,
        actor_type: str,
        actor_id: str | None,
        input_data: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not model_instance_id.strip():
            raise AppError("PTA-RUNTIME-RECEIPT-1000", "model_instance_id is required.", 400)
        return self._capabilities.start_invocation(
            capability_key=capability_key,
            space_id=space_id,
            turn_id=turn_id,
            model_instance_id=model_instance_id,
            actor_type=actor_type,
            actor_id=actor_id,
            input_data=input_data,
            metadata={
                **dict(metadata or {}),
                "bridge": "CapabilityRuntimeBridgeService",
                "trusted_internal_adapter": True,
            },
        )

    def finish(
        self,
        *,
        invocation_id: str,
        status: str,
        output_data: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        source_type: str | None = None,
        source_id: str | None = None,
        source_version_id: str | None = None,
        context_text: str | None = None,
        context: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if status not in _FINAL_STATES:
            raise AppError("PTA-RUNTIME-RECEIPT-1001", "Invalid runtime receipt status.", 400)
        current = self._get_invocation(invocation_id)
        if current["status"] == "running":
            invocation = self._capabilities.finish_invocation(
                invocation_id,
                status=status,
                output_data=output_data,
                error_code=error_code,
                error_message=error_message,
            )
        elif current["status"] == status:
            invocation = current
        else:
            raise AppError(
                "PTA-RUNTIME-RECEIPT-0409",
                "Runtime invocation receipt is already final with a different status.",
                409,
                details={"invocation_id": invocation_id, "current_status": current["status"], "requested_status": status},
            )

        result: dict[str, Any] | None = None
        if status == "succeeded":
            if not source_type or not source_id or context_text is None:
                raise AppError(
                    "PTA-RUNTIME-RECEIPT-1002",
                    "Successful runtime receipts require a frozen source and context result.",
                    500,
                )
            result = self._results.register_result(
                invocation_id=invocation_id,
                source_type=source_type,
                source_id=source_id,
                source_version_id=source_version_id,
                context_text=context_text,
                context=context,
                metadata={
                    **dict(metadata or {}),
                    "trusted_internal_adapter": True,
                    "runtime_result_auto_granted": False,
                },
            )
        return {"capability_invocation": invocation, "capability_context_result": result}

    def _get_invocation(self, invocation_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.capability_invocations is not None
            invocation = uow.capability_invocations.get(invocation_id)
            uow.commit()
        if invocation is None:
            raise AppError("PTA-CAP-INVOKE-0404", "Capability invocation not found.", 404)
        return invocation
