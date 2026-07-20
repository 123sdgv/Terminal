"""M07 unified audit log service."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.redaction_service import RedactionService

PRIVACY_LEVELS = {"full_snapshot", "redacted_snapshot", "index_only"}


class AuditLogService:
    """Single service entry point for audit writes and audit queries."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._redaction = RedactionService()

    def record(
        self,
        *,
        log_type: str,
        action_type: str,
        event_name: str = "",
        actor_type: str = "system",
        actor_id: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        scope_space_id: str | None = None,
        related_space_id: str | None = None,
        object_id: str | None = None,
        risk_level: str = "green",
        decision: str = "not_applicable",
        privacy_level: str = "redacted_snapshot",
        status: str = "success",
        error_code: str | None = None,
        error_message: str | None = None,
        reason: str = "",
        user_confirmed: bool = False,
        confirmed_at: str | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if privacy_level not in PRIVACY_LEVELS:
            raise AppError("PTA-AUDIT-1001", "Invalid audit privacy level.", 400)
        redacted_before = self._redaction.redact_snapshot(before, privacy_level=privacy_level)
        redacted_after = self._redaction.redact_snapshot(after, privacy_level=privacy_level)
        redacted_input = self._redaction.redact_snapshot(input_data, privacy_level=privacy_level)
        redacted_output = self._redaction.redact_snapshot(output_data, privacy_level=privacy_level)
        redacted_metadata = self._redaction.redact_snapshot(metadata, privacy_level=privacy_level)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            log_id = uow.audit_logs.insert_event(
                log_type=log_type,
                action_type=action_type,
                event_name=event_name,
                actor_type=actor_type,
                actor_id=actor_id,
                target_type=target_type,
                target_id=target_id,
                scope_space_id=scope_space_id,
                related_space_id=related_space_id,
                object_id=object_id,
                risk_level=risk_level,
                decision=decision,
                privacy_level=privacy_level,
                status=status,
                error_code=error_code,
                error_message=error_message,
                reason=reason,
                user_confirmed=user_confirmed,
                confirmed_at=confirmed_at,
                request_id=request_id,
                idempotency_key=idempotency_key,
                before=redacted_before,
                after=redacted_after,
                input_data=redacted_input,
                output_data=redacted_output,
                metadata=redacted_metadata,
            )
            event = uow.audit_logs.get_event(log_id)
            uow.commit()
        assert event is not None
        return event

    def list_events(
        self,
        *,
        scope_space_id: str | None = None,
        log_type: str | None = None,
        action_type: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        request_id: str | None = None,
        status: str | None = None,
        risk_level: str | None = None,
        privacy_level: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            events = uow.audit_logs.list_events(
                scope_space_id=scope_space_id,
                log_type=log_type,
                action_type=action_type,
                target_type=target_type,
                target_id=target_id,
                request_id=request_id,
                status=status,
                risk_level=risk_level,
                privacy_level=privacy_level,
                created_from=created_from,
                created_to=created_to,
                limit=limit,
                offset=offset,
            )
            uow.commit()
        return events

    def get_event(self, log_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            event = uow.audit_logs.get_event(log_id)
            uow.commit()
        if event is None:
            raise AppError("PTA-AUDIT-0404", "Audit log not found.", 404)
        return event
