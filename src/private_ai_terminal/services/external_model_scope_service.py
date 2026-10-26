"""M15 backend-only scope checks for room external and tool models."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.domain.errors import AppError

EXTERNAL_IDENTITIES = {"room_external_model", "tool_model"}
EXTERNAL_SCOPE_TYPES = {"app_room_scoped", "cabinet_scoped", "object_scoped", "one_turn_scoped", "tool_scoped"}
PROTECTED_SOURCES = {"public_core_memory", "private_notebook", "corridor_notes"}


class ExternalModelScopeService:
    """Computes external-model access using persisted model_instance fields only."""

    def describe_access(
        self,
        *,
        model_instance: dict[str, Any],
        space_id: str | None,
        object_id: str | None,
        requested_sources: tuple[str, ...] | list[str],
    ) -> dict[str, Any]:
        identity = str(model_instance.get("system_identity_type") or "")
        if identity not in EXTERNAL_IDENTITIES:
            return {
                "applies": False,
                "allowed_sources": list(requested_sources),
                "denied_sources": [],
                "reason": "Model is not a room external or tool model.",
            }
        allowed: list[str] = []
        denied: list[str] = []
        reasons: dict[str, str] = {}
        for source in requested_sources:
            allowed_source, reason = self.is_source_allowed(
                model_instance=model_instance,
                source=str(source),
                space_id=space_id,
                object_id=object_id,
            )
            if allowed_source:
                allowed.append(str(source))
            else:
                denied.append(str(source))
                reasons[str(source)] = reason
        return {
            "applies": True,
            "system_identity_type": identity,
            "core_ai_binding": model_instance.get("core_ai_binding"),
            "runtime_role": model_instance.get("runtime_role"),
            "owner_scope_type": model_instance.get("owner_scope_type"),
            "owner_space_id": model_instance.get("owner_space_id"),
            "owner_object_id": model_instance.get("owner_object_id"),
            "allowed_memory_layers": list(model_instance.get("allowed_memory_layers") or []),
            "allowed_object_ids": list(model_instance.get("allowed_object_ids") or []),
            "allowed_tools": list(model_instance.get("allowed_tools") or []),
            "allowed_sources": allowed,
            "denied_sources": denied,
            "denied_reasons": reasons,
        }

    def is_source_allowed(
        self,
        *,
        model_instance: dict[str, Any],
        source: str,
        space_id: str | None,
        object_id: str | None,
    ) -> tuple[bool, str]:
        identity = str(model_instance.get("system_identity_type") or "")
        if identity not in EXTERNAL_IDENTITIES:
            return True, "Source is not governed by external model scope."
        if model_instance.get("core_ai_binding") is not None:
            return False, "External model instances cannot carry core_ai_binding."
        if source in PROTECTED_SOURCES:
            return False, "External models cannot read public core memory or private notebooks."
        if source in {"system_identity", "messages"}:
            return True, "Always available within the current conversation."
        if source == "reference_bridge":
            return True, "Allowed only after ReferenceBridgeService explicit bridge resolution."
        if source == "space_memory":
            if "space_memory" not in (model_instance.get("allowed_memory_layers") or []):
                return False, "External model is not authorized for space_memory."
            return self._space_scope_allows(model_instance, space_id)
        if source == "object_memory":
            if "object_memory" not in (model_instance.get("allowed_memory_layers") or []):
                return False, "External model is not authorized for object_memory."
            scope_ok, reason = self._space_scope_allows(model_instance, space_id)
            if not scope_ok:
                return scope_ok, reason
            return self._object_scope_allows(model_instance, object_id)
        if source == "worldbook":
            scope_ok, reason = self._space_scope_allows(model_instance, space_id)
            if not scope_ok:
                return scope_ok, reason
            if str(model_instance.get("owner_scope_type") or "") == "object_scoped":
                return self._object_scope_allows(model_instance, object_id)
            return True, "Worldbook entries are limited to proven current Room, Project, or Object owners."
        if source == "tool_results":
            return ("tool_results" in (model_instance.get("allowed_tools") or []), "Tool results require an explicit allowed_tools grant.")
        if source == "project_files":
            return ("project_files" in (model_instance.get("allowed_tools") or []), "Project files require an explicit allowed_tools grant.")
        if source == "python_sandbox":
            return ("python_sandbox" in (model_instance.get("allowed_tools") or []), "Python sandbox results require an explicit allowed_tools grant.")
        if source == "web_search":
            return ("web_search" in (model_instance.get("allowed_tools") or []), "Search evidence requires an explicit allowed_tools grant.")
        if source == "media_assets":
            return ("media_assets" in (model_instance.get("allowed_tools") or []), "Media assets require an explicit allowed_tools grant.")
        if source == "mcp_tool_results":
            return ("mcp_tool_results" in (model_instance.get("allowed_tools") or []), "MCP tool results require an explicit allowed_tools grant.")
        if source == "state_digest":
            return ("state_digest" in (model_instance.get("allowed_tools") or []), "State digests require an explicit allowed_tools grant and remain derived context, not facts.")
        if source == "compression_layer":
            return False, "External room models do not invoke compression_layer as a readable source in M15."
        return False, "Unknown or unsupported source for external model scope."

    def require_model_in_scope(
        self,
        *,
        model_instance: dict[str, Any],
        space_id: str | None,
        object_id: str | None,
    ) -> None:
        identity = str(model_instance.get("system_identity_type") or "")
        if identity not in EXTERNAL_IDENTITIES:
            return
        scope_ok, reason = self._space_scope_allows(model_instance, space_id)
        if not scope_ok:
            raise AppError("PTA-M15-SCOPE-0403", reason, 403)
        if str(model_instance.get("owner_scope_type") or "") == "object_scoped":
            obj_ok, obj_reason = self._object_scope_allows(model_instance, object_id)
            if not obj_ok:
                raise AppError("PTA-M15-SCOPE-0403", obj_reason, 403)

    def _space_scope_allows(self, model_instance: dict[str, Any], space_id: str | None) -> tuple[bool, str]:
        scope_type = str(model_instance.get("owner_scope_type") or "")
        owner_space_id = model_instance.get("owner_space_id")
        if scope_type in {"app_room_scoped", "cabinet_scoped", "object_scoped"}:
            if not owner_space_id or owner_space_id != space_id:
                return False, "External model can only read its owner space."
        if scope_type == "one_turn_scoped" and owner_space_id and owner_space_id != space_id:
            return False, "One-turn external model is bound to a different space."
        return True, "Space scope allowed."

    def _object_scope_allows(self, model_instance: dict[str, Any], object_id: str | None) -> tuple[bool, str]:
        scope_type = str(model_instance.get("owner_scope_type") or "")
        owner_object_id = model_instance.get("owner_object_id")
        allowed_object_ids = set(str(value) for value in (model_instance.get("allowed_object_ids") or []))
        if scope_type == "object_scoped":
            if not object_id or owner_object_id != object_id:
                return False, "Object-scoped external model can only read its owner object."
            return True, "Object scope allowed."
        if object_id and allowed_object_ids and object_id not in allowed_object_ids:
            return False, "External model is not authorized for this object."
        if object_id and not allowed_object_ids:
            return False, "External model object memory requires explicit allowed_object_ids."
        return True, "Object scope allowed."
