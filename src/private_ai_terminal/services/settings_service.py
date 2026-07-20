"""Service layer for scoped settings API."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

VALID_SCOPE_TYPES = {"global", "system", "space", "object"}


class SettingsService:
    """Updates settings through repository, transaction, and audit boundaries."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def set_value(
        self,
        *,
        key: str,
        value: Any,
        scope_type: str = "global",
        scope_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        is_secret: bool = False,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_scope(scope_type, scope_id)
        if not key.strip():
            raise AppError("PTA-SETTING-1000", "Setting key cannot be empty.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.settings is not None
            before = uow.settings.get_row(key, scope_type=scope_type, scope_id=scope_id)
            setting_id = uow.settings.set_value(
                key.strip(),
                value,
                scope_type=scope_type,
                scope_id=scope_id,
                metadata=metadata,
                is_secret=is_secret,
            )
            after = uow.settings.get_row(key.strip(), scope_type=scope_type, scope_id=scope_id)
            assert after is not None
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="settings.set",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="settings",
                target_id=setting_id,
                risk_level="yellow" if is_secret else "green",
                before=self._redact_if_secret(before),
                after=self._redact_if_secret(after),
                request_id=request_id,
            )
            uow.commit()
        return self._redact_if_secret(after)

    def get_value(self, *, key: str, scope_type: str = "global", scope_id: str | None = None) -> dict[str, Any]:
        self._validate_scope(scope_type, scope_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.settings is not None
            row = uow.settings.get_row(key, scope_type=scope_type, scope_id=scope_id)
            uow.commit()
        if row is None:
            raise AppError("PTA-SETTING-0404", "Setting not found.", 404)
        return self._redact_if_secret(row)

    def list_values(self, *, scope_type: str | None = None, scope_id: str | None = None) -> list[dict[str, Any]]:
        if scope_type is not None:
            self._validate_scope(scope_type, scope_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.settings is not None
            rows = uow.settings.list_active(scope_type=scope_type, scope_id=scope_id)
            uow.commit()
        return [self._redact_if_secret(row) for row in rows]

    def _validate_scope(self, scope_type: str, scope_id: str | None) -> None:
        if scope_type not in VALID_SCOPE_TYPES:
            raise AppError("PTA-SETTING-1001", "Invalid setting scope_type.", 400)
        if scope_type in {"space", "object"} and not scope_id:
            raise AppError("PTA-SETTING-1002", "space or object settings require scope_id.", 400)
        if scope_type in {"global", "system"} and scope_id:
            raise AppError("PTA-SETTING-1003", "global or system settings cannot have scope_id.", 400)

    def _redact_if_secret(self, row: dict[str, Any] | None) -> dict[str, Any]:
        if row is None:
            return {}
        safe = dict(row)
        if safe.get("is_secret"):
            safe["value_json"] = {"redacted": True}
        return safe
