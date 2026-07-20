"""M03 Space tree service and hierarchy policy."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

CORE_AI_TYPES = {"gemini", "gpt", "claude", "grok"}
SPACE_TYPES = {
    "root",
    "core_ai_area",
    "core_ai_mainline",
    "core_ai_private_notebook",
    "public_core_memory_space",
    "app_room",
    "cabinet",
    "object",
    "document",
    "character",
    "world",
    "html_project",
    "task_group",
    "external_api_config_space",
    "local_compression_config_space",
    "system_memory_space",
}
SYSTEM_AREA_TYPES = {
    "core_ai_area",
    "public_core_memory_space",
    "system_memory_space",
    "local_compression_config_space",
}
WORK_OBJECT_TYPES = {"object", "document", "character", "world", "html_project", "task_group"}
CONTAINER_TYPES = {"app_room", "cabinet"}


class SpaceService:
    """Coordinates all tree mutations through validation and audit logging."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def get_space(self, space_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            space = uow.spaces.get(space_id)
            uow.commit()
        if space is None:
            raise AppError("PTA-SPACE-0404", "Space not found.", 404)
        return space

    def tree(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            spaces = uow.spaces.list_all(include_archived=include_archived)
            uow.commit()
        return self._build_tree(spaces)

    def create_space(
        self,
        *,
        parent_id: str | None,
        space_type: str,
        name: str,
        app_type: str | None = None,
        icon: str = "",
        description: str = "",
        default_memory_mode: int = 0,
        default_context_limit: int = 40,
        default_core_ai_policy: dict[str, Any] | None = None,
        default_external_api_policy: dict[str, Any] | None = None,
        default_local_compression_policy: dict[str, Any] | None = None,
        sort_order: int | None = None,
        metadata: dict[str, Any] | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_common(space_type, name, default_memory_mode, default_context_limit, sort_order)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            parent = self._load_parent(uow, parent_id, space_type)
            self._validate_parent_combo(space_type, parent)
            self._validate_core_metadata(space_type, default_core_ai_policy, metadata)
            space_id = uow.spaces.create(
                parent_id=parent_id,
                space_type=space_type,
                name=name.strip(),
                app_type=app_type,
                icon=icon,
                description=description,
                default_memory_mode=default_memory_mode,
                default_context_limit=default_context_limit,
                default_core_ai_policy=default_core_ai_policy,
                default_external_api_policy=default_external_api_policy,
                default_local_compression_policy=default_local_compression_policy,
                sort_order=sort_order,
                metadata=metadata,
            )
            created = uow.spaces.get(space_id)
            assert created is not None
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="green",
                after=created,
                request_id=request_id,
            )
            uow.commit()
        return created

    def move_space(
        self,
        *,
        space_id: str,
        new_parent_id: str,
        sort_order: int | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if sort_order is not None and sort_order < 0:
            raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            space = self._require_space(uow, space_id)
            if space["space_type"] == "root":
                raise AppError("PTA-SPACE-1005", "Root space cannot be moved.", 400)
            new_parent = self._require_space(uow, new_parent_id)
            if space_id == new_parent_id:
                raise AppError("PTA-SPACE-1001", "Space cannot be moved under itself.", 400)
            descendants = uow.spaces.descendant_ids(space_id)
            if new_parent_id in descendants:
                raise AppError("PTA-SPACE-1002", "Space cannot be moved under its descendant.", 400)
            self._validate_parent_combo(str(space["space_type"]), new_parent)
            resolved_sort = uow.spaces.next_sort_order(new_parent_id) if sort_order is None else sort_order
            before = dict(space)
            uow.spaces.update_parent_and_sort(space_id, new_parent_id, resolved_sort)
            moved = self._require_space(uow, space_id)
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.move",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="green",
                before=before,
                after=moved,
                request_id=request_id,
            )
            uow.commit()
        return moved

    def reorder_space(
        self,
        *,
        space_id: str,
        sort_order: int,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if sort_order < 0:
            raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            before = self._require_space(uow, space_id)
            uow.spaces.update_sort_order(space_id, sort_order)
            after = self._require_space(uow, space_id)
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.reorder",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def archive_space(self, *, space_id: str, actor_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        return self._set_archive(space_id=space_id, is_archived=True, actor_id=actor_id, request_id=request_id)

    def restore_space(self, *, space_id: str, actor_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        return self._set_archive(space_id=space_id, is_archived=False, actor_id=actor_id, request_id=request_id)

    def _set_archive(
        self,
        *,
        space_id: str,
        is_archived: bool,
        actor_id: str | None,
        request_id: str | None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            before = self._require_space(uow, space_id)
            if before["space_type"] == "root":
                raise AppError("PTA-SPACE-1006", "Root space cannot be archived.", 400)
            if not is_archived:
                parent_id = before["parent_id"]
                if parent_id is not None:
                    parent = self._require_space(uow, str(parent_id))
                    if parent["is_archived"]:
                        raise AppError("PTA-SPACE-1007", "Cannot restore a Space while its parent is archived.", 400)
            uow.spaces.set_archive_state(space_id, is_archived=is_archived)
            after = self._require_space(uow, space_id)
            assert uow.logs is not None
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.archive" if is_archived else "space.restore",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def _load_parent(self, uow: SQLiteUnitOfWork, parent_id: str | None, space_type: str) -> dict[str, Any] | None:
        if space_type == "root":
            if parent_id is not None:
                raise AppError("PTA-SPACE-1003", "Root space cannot have a parent.", 400)
            return None
        if parent_id is None:
            raise AppError("PTA-SPACE-1003", "Non-root Space must have a parent.", 400)
        return self._require_space(uow, parent_id)

    def _require_space(self, uow: SQLiteUnitOfWork, space_id: str) -> dict[str, Any]:
        assert uow.spaces is not None
        space = uow.spaces.get(space_id)
        if space is None:
            raise AppError("PTA-SPACE-0404", "Space not found.", 404)
        return space

    def _validate_common(
        self,
        space_type: str,
        name: str,
        default_memory_mode: int,
        default_context_limit: int,
        sort_order: int | None,
    ) -> None:
        if space_type not in SPACE_TYPES:
            raise AppError("PTA-SPACE-1000", "Invalid space_type.", 400, {"space_type": space_type})
        if not name.strip():
            raise AppError("PTA-SPACE-1008", "Space name cannot be empty.", 400)
        if default_memory_mode not in {0, 1, 2, 3}:
            raise AppError("PTA-SPACE-1009", "default_memory_mode must be 0, 1, 2, or 3.", 400)
        if default_context_limit < 1 or default_context_limit > 500:
            raise AppError("PTA-SPACE-1010", "default_context_limit must be between 1 and 500.", 400)
        if sort_order is not None and sort_order < 0:
            raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)

    def _validate_parent_combo(self, space_type: str, parent: dict[str, Any] | None) -> None:
        parent_type = None if parent is None else str(parent["space_type"])
        parent_app_type = None if parent is None else parent.get("app_type")
        allowed = False
        if space_type == "root":
            allowed = parent is None
        elif space_type in SYSTEM_AREA_TYPES:
            allowed = parent_type == "root"
        elif space_type in {"core_ai_mainline", "core_ai_private_notebook"}:
            allowed = parent_type == "core_ai_area"
        elif space_type == "app_room":
            allowed = parent_type == "root" or (parent_type == "system_memory_space" and parent_app_type == "app_room_area")
        elif space_type == "cabinet":
            allowed = parent_type in {"app_room", "cabinet"}
        elif space_type in WORK_OBJECT_TYPES:
            allowed = parent_type in {"app_room", "cabinet"}
        elif space_type == "external_api_config_space":
            allowed = parent_type in CONTAINER_TYPES | WORK_OBJECT_TYPES
        if not allowed:
            raise AppError(
                "PTA-SPACE-1011",
                "Illegal space_type and parent combination.",
                400,
                {"space_type": space_type, "parent_space_type": parent_type},
            )

    def _validate_core_metadata(
        self,
        space_type: str,
        default_core_ai_policy: dict[str, Any] | None,
        metadata: dict[str, Any] | None,
    ) -> None:
        if space_type not in {"core_ai_mainline", "core_ai_private_notebook"}:
            return
        binding = (default_core_ai_policy or {}).get("core_ai_binding") or (metadata or {}).get("core_ai_type")
        if binding not in CORE_AI_TYPES:
            raise AppError("PTA-SPACE-1012", "Core AI Space must declare a valid explicit core_ai_binding.", 400)

    def _build_tree(self, spaces: list[dict[str, Any]]) -> list[dict[str, Any]]:
        nodes = [{**space, "children": []} for space in spaces]
        by_id = {str(node["id"]): node for node in nodes}
        roots: list[dict[str, Any]] = []
        for node in nodes:
            parent_id = node.get("parent_id")
            if parent_id and str(parent_id) in by_id:
                by_id[str(parent_id)]["children"].append(node)
            else:
                roots.append(node)
        self._sort_tree(roots)
        return roots

    def _sort_tree(self, nodes: list[dict[str, Any]]) -> None:
        nodes.sort(key=lambda item: (int(item["sort_order"]), str(item["name"])))
        for node in nodes:
            self._sort_tree(node["children"])
