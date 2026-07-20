"""M08 Core AI identity resolver."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.model_instance_service import CORE_AI_BINDINGS


class CoreAIResolver:
    """Resolves a core identity through explicit bindings only."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def resolve(self, core_ai_type: str) -> dict[str, Any]:
        if core_ai_type not in CORE_AI_BINDINGS:
            raise AppError("PTA-COREAI-1000", "Invalid Core AI type.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.core_ai_identities is not None
            assert uow.model_instances is not None
            identity = uow.core_ai_identities.get_by_type(core_ai_type)
            if identity is None:
                raise AppError("PTA-COREAI-0404", "Core AI identity not found.", 404)
            if not identity["is_active"]:
                raise AppError("PTA-COREAI-1001", "Core AI identity is inactive.", 400)
            model_instance_id = identity.get("current_model_instance_id")
            if not model_instance_id:
                raise AppError("PTA-COREAI-1002", "Core AI identity has no current model instance.", 409)
            model_instance = uow.model_instances.get(str(model_instance_id))
            uow.commit()
        if model_instance is None:
            raise AppError("PTA-COREAI-1003", "Current model instance was not found.", 409)
        self._validate_model_instance(core_ai_type, model_instance)
        return {
            "core_ai_type": core_ai_type,
            "identity": identity,
            "model_instance": model_instance,
            "model_identity": {
                "model_instance_id": model_instance["id"],
                "upstream_model_id": model_instance["upstream_model_id"],
                "user_display_name": model_instance["user_display_name"],
                "system_identity_type": model_instance["system_identity_type"],
                "core_ai_binding": model_instance["core_ai_binding"],
                "runtime_role": model_instance["runtime_role"],
            },
        }

    def _validate_model_instance(self, core_ai_type: str, model_instance: dict[str, Any]) -> None:
        if not model_instance["enabled"]:
            raise AppError("PTA-COREAI-1004", "Current model instance is disabled.", 409)
        if model_instance["system_identity_type"] != "core_ai":
            raise AppError("PTA-COREAI-1005", "Current model instance is not explicitly bound as Core AI.", 403)
        if model_instance.get("core_ai_binding") != core_ai_type:
            raise AppError("PTA-COREAI-1006", "Current model instance binding does not match requested Core AI.", 403)
        if model_instance["runtime_role"] != "main_chat":
            raise AppError("PTA-COREAI-1007", "Core AI chat requires runtime_role=main_chat.", 403)
