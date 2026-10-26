"""M03 Space tree service with v4.2 trusted Root/Room scope enforcement."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext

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
ROOM_CREATABLE_TYPES = {"cabinet", "external_api_config_space"} | WORK_OBJECT_TYPES
ROOT_ONLY_TYPES = {"root", "app_room", "core_ai_area", "core_ai_mainline", "core_ai_private_notebook"} | SYSTEM_AREA_TYPES


class SpaceService:
    """Coordinates tree mutations through hierarchy and trusted caller policy."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def get_space(self, space_id: str, *, request_context: RequestContext | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            space = uow.spaces.get(space_id)
            if space is not None and request_context is not None:
                self._assert_scope_contains(uow, request_context, space_id, mutation=False)
            uow.commit()
        if space is None:
            raise AppError("PTA-SPACE-0404", "Space not found.", 404)
        return space

    def tree(
        self,
        *,
        include_archived: bool = False,
        request_context: RequestContext | None = None,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            spaces = uow.spaces.list_all(include_archived=include_archived)
            if request_context is not None and not request_context.is_root_scope:
                boundary_id = self._scope_boundary_id(request_context)
                allowed_ids = {boundary_id} | uow.spaces.descendant_ids(
                    boundary_id,
                    include_archived=include_archived,
                )
                spaces = [space for space in spaces if str(space["id"]) in allowed_ids]
            uow.commit()
        return self._build_tree(spaces)

    def preflight_create(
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
        request_context: RequestContext,
    ) -> dict[str, Any]:
        """Validate a public Space create request without mutating formal state."""
        self._validate_common(space_type, name, default_memory_mode, default_context_limit, sort_order)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            parent = self._load_parent(uow, parent_id, space_type)
            self._authorize_create(uow, request_context, parent_id=parent_id, space_type=space_type)
            self._validate_parent_combo(space_type, parent)
            self._validate_core_metadata(space_type, default_core_ai_policy, metadata)
            resolved_sort = (
                uow.spaces.next_sort_order(parent_id)
                if sort_order is None and parent_id is not None
                else (0 if sort_order is None else sort_order)
            )
            uow.commit()
        return {
            "parent_id": parent_id,
            "space_type": space_type,
            "name": name.strip(),
            "app_type": app_type,
            "icon": icon,
            "description": description,
            "default_memory_mode": default_memory_mode,
            "default_context_limit": default_context_limit,
            "default_core_ai_policy": default_core_ai_policy or {},
            "default_external_api_policy": default_external_api_policy or {},
            "default_local_compression_policy": default_local_compression_policy or {},
            "sort_order": resolved_sort,
            "metadata": metadata or {},
        }

    def preflight_existing_mutation(
        self,
        *,
        action_type: str,
        space_id: str,
        request_context: RequestContext,
        new_parent_id: str | None = None,
        sort_order: int | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate a public move/sort/archive/restore request without writing."""
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            before = self._require_space(uow, space_id)
            self._authorize_existing_mutation(uow, request_context, before)
            proposed = dict(before)
            if action_type == "space.move":
                if sort_order is not None and sort_order < 0:
                    raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
                if before["space_type"] == "root":
                    raise AppError("PTA-SPACE-1005", "Root space cannot be moved.", 400)
                if not new_parent_id:
                    raise AppError("PTA-SPACE-1003", "Non-root Space must have a parent.", 400)
                self._assert_scope_contains(uow, request_context, new_parent_id, mutation=True)
                new_parent = self._require_space(uow, new_parent_id)
                if space_id == new_parent_id:
                    raise AppError("PTA-SPACE-1001", "Space cannot be moved under itself.", 400)
                if new_parent_id in uow.spaces.descendant_ids(space_id):
                    raise AppError("PTA-SPACE-1002", "Space cannot be moved under its descendant.", 400)
                self._validate_parent_combo(str(before["space_type"]), new_parent)
                proposed["parent_id"] = new_parent_id
                proposed["sort_order"] = uow.spaces.next_sort_order(new_parent_id) if sort_order is None else sort_order
            elif action_type == "space.reorder":
                if sort_order is None or sort_order < 0:
                    raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
                proposed["sort_order"] = sort_order
            elif action_type in {"space.archive", "space.restore"}:
                if before["space_type"] == "root":
                    raise AppError("PTA-SPACE-1006", "Root space cannot be archived.", 400)
                is_archived = action_type == "space.archive"
                if not is_archived and before["parent_id"] is not None:
                    parent = self._require_space(uow, str(before["parent_id"]))
                    if parent["is_archived"]:
                        raise AppError("PTA-SPACE-1007", "Cannot restore a Space while its parent is archived.", 400)
                proposed["is_archived"] = is_archived
            else:
                raise AppError("PTA-SPACE-PENDING-1000", "Unsupported Space mutation preflight.", 400)
            uow.commit()
        return before, proposed

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        """Apply an approved Space action inside the Permission Kernel transaction."""
        assert uow.spaces is not None
        assert uow.logs is not None
        action_type = str(item.get("action_type") or "")
        payload = dict(item.get("apply_payload") or {})
        actor_type = str(pending.get("proposed_by_actor_type") or "system")
        actor_id = pending.get("proposed_by_actor_id")
        log_metadata = {
            "pending_change_id": pending["id"],
            "pending_action_item_id": item["id"],
            "formal_write_gateway": "perm01",
        }
        if action_type == "space.create":
            space_type = str(payload.get("space_type") or "")
            parent_id = payload.get("parent_id")
            self._validate_common(
                space_type,
                str(payload.get("name") or ""),
                int(payload.get("default_memory_mode", 0)),
                int(payload.get("default_context_limit", 40)),
                payload.get("sort_order"),
            )
            parent = self._load_parent(uow, parent_id, space_type)
            self._assert_pending_create_scope(uow, pending, parent_id=parent_id, space_type=space_type)
            self._validate_parent_combo(space_type, parent)
            self._validate_core_metadata(
                space_type,
                dict(payload.get("default_core_ai_policy") or {}),
                dict(payload.get("metadata") or {}),
            )
            space_id = uow.spaces.create(
                parent_id=parent_id,
                space_type=space_type,
                name=str(payload["name"]).strip(),
                app_type=payload.get("app_type"),
                icon=str(payload.get("icon") or ""),
                description=str(payload.get("description") or ""),
                default_memory_mode=int(payload.get("default_memory_mode", 0)),
                default_context_limit=int(payload.get("default_context_limit", 40)),
                default_core_ai_policy=dict(payload.get("default_core_ai_policy") or {}),
                default_external_api_policy=dict(payload.get("default_external_api_policy") or {}),
                default_local_compression_policy=dict(payload.get("default_local_compression_policy") or {}),
                sort_order=payload.get("sort_order"),
                metadata=dict(payload.get("metadata") or {}),
            )
            after = self._require_space(uow, space_id)
            before: dict[str, Any] = {}
        else:
            space_id = str(payload.get("space_id") or item.get("target_id") or "")
            before = self._require_space(uow, space_id)
            self._assert_item_not_stale(item, before)
            self._assert_pending_existing_scope(uow, pending, before)
            if action_type == "space.move":
                new_parent_id = str(payload.get("new_parent_id") or "")
                sort_order = payload.get("sort_order")
                if sort_order is not None and int(sort_order) < 0:
                    raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
                if before["space_type"] == "root":
                    raise AppError("PTA-SPACE-1005", "Root space cannot be moved.", 400)
                self._assert_pending_scope_contains(uow, pending, new_parent_id)
                new_parent = self._require_space(uow, new_parent_id)
                if space_id == new_parent_id:
                    raise AppError("PTA-SPACE-1001", "Space cannot be moved under itself.", 400)
                if new_parent_id in uow.spaces.descendant_ids(space_id):
                    raise AppError("PTA-SPACE-1002", "Space cannot be moved under its descendant.", 400)
                self._validate_parent_combo(str(before["space_type"]), new_parent)
                resolved_sort = uow.spaces.next_sort_order(new_parent_id) if sort_order is None else int(sort_order)
                uow.spaces.update_parent_and_sort(space_id, new_parent_id, resolved_sort)
            elif action_type == "space.reorder":
                sort_order = int(payload.get("sort_order", -1))
                if sort_order < 0:
                    raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
                uow.spaces.update_sort_order(space_id, sort_order)
            elif action_type in {"space.archive", "space.restore"}:
                if before["space_type"] == "root":
                    raise AppError("PTA-SPACE-1006", "Root space cannot be archived.", 400)
                is_archived = action_type == "space.archive"
                if not is_archived and before["parent_id"] is not None:
                    parent = self._require_space(uow, str(before["parent_id"]))
                    if parent["is_archived"]:
                        raise AppError("PTA-SPACE-1007", "Cannot restore a Space while its parent is archived.", 400)
                uow.spaces.set_archive_state(space_id, is_archived=is_archived)
            else:
                raise AppError("PTA-SPACE-PENDING-0501", "Unsupported Space pending action.", 501)
            after = self._require_space(uow, space_id)
        uow.logs.insert(
            log_type="mutation_log",
            action_type=action_type,
            actor_type=actor_type,
            actor_id=actor_id,
            target_type="spaces",
            target_id=space_id,
            risk_level=str(pending.get("risk_level") or "yellow"),
            before=before,
            after=after,
            metadata=log_metadata,
        )
        return {"applied": True, "space": after}

    def _assert_pending_create_scope(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        *,
        parent_id: str | None,
        space_type: str,
    ) -> None:
        scope_id = str(pending.get("scope_space_id") or "space-root")
        if space_type in ROOT_ONLY_TYPES and scope_id != "space-root":
            raise AppError("PTA-SPACE-SCOPE-0403", "Only Root Chat can create this Space type.", 403)
        if scope_id == "space-root":
            return
        if space_type not in ROOM_CREATABLE_TYPES or parent_id is None:
            raise AppError("PTA-SPACE-SCOPE-0403", "This Space type is not creatable inside the pending scope.", 403)
        self._assert_pending_scope_contains(uow, pending, str(parent_id))

    def _assert_pending_existing_scope(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        space: dict[str, Any],
    ) -> None:
        scope_id = str(pending.get("scope_space_id") or "space-root")
        if scope_id == "space-root":
            return
        space_id = str(space["id"])
        self._assert_pending_scope_contains(uow, pending, space_id)
        if space_id == scope_id or space["space_type"] in ROOT_ONLY_TYPES:
            raise AppError("PTA-SPACE-SCOPE-0403", "The pending scope cannot mutate this Space.", 403)

    @staticmethod
    def _assert_item_not_stale(item: dict[str, Any], current: dict[str, Any]) -> None:
        expected = dict(item.get("before") or {})
        if expected and expected != current:
            raise AppError(
                "PTA-PENDING-STALE-0409",
                "The Space changed after this action was proposed; create a new proposal.",
                409,
            )

    @staticmethod
    def _assert_pending_scope_contains(
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        target_space_id: str,
    ) -> None:
        scope_id = str(pending.get("scope_space_id") or "space-root")
        if scope_id == "space-root" or target_space_id == scope_id:
            return
        assert uow.spaces is not None
        if target_space_id in uow.spaces.descendant_ids(scope_id):
            return
        raise AppError("PTA-SPACE-SCOPE-0403", "The pending Space operation is outside its approved scope.", 403)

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
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_common(space_type, name, default_memory_mode, default_context_limit, sort_order)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            parent = self._load_parent(uow, parent_id, space_type)
            if request_context is not None:
                self._authorize_create(uow, request_context, parent_id=parent_id, space_type=space_type)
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
            actor_type, trusted_actor_id, log_metadata = self._actor_log_fields(request_context, actor_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.create",
                actor_type=actor_type,
                actor_id=trusted_actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="yellow" if space_type in ROOT_ONLY_TYPES else "green",
                after=created,
                request_id=request_id,
                metadata=log_metadata,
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
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if sort_order is not None and sort_order < 0:
            raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            space = self._require_space(uow, space_id)
            if request_context is not None:
                self._authorize_existing_mutation(uow, request_context, space)
                self._assert_scope_contains(uow, request_context, new_parent_id, mutation=True)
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
            actor_type, trusted_actor_id, log_metadata = self._actor_log_fields(request_context, actor_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.move",
                actor_type=actor_type,
                actor_id=trusted_actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="yellow" if space["space_type"] == "app_room" else "green",
                before=before,
                after=moved,
                request_id=request_id,
                metadata=log_metadata,
            )
            uow.commit()
        return moved

    def reorder_space(
        self,
        *,
        space_id: str,
        sort_order: int,
        actor_id: str | None = None,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if sort_order < 0:
            raise AppError("PTA-SPACE-1004", "sort_order must be greater than or equal to zero.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            before = self._require_space(uow, space_id)
            if request_context is not None:
                self._authorize_existing_mutation(uow, request_context, before)
            uow.spaces.update_sort_order(space_id, sort_order)
            after = self._require_space(uow, space_id)
            assert uow.logs is not None
            actor_type, trusted_actor_id, log_metadata = self._actor_log_fields(request_context, actor_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.reorder",
                actor_type=actor_type,
                actor_id=trusted_actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="yellow" if before["space_type"] == "app_room" else "green",
                before=before,
                after=after,
                request_id=request_id,
                metadata=log_metadata,
            )
            uow.commit()
        return after

    def archive_space(
        self,
        *,
        space_id: str,
        actor_id: str | None = None,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return self._set_archive(
            space_id=space_id,
            is_archived=True,
            actor_id=actor_id,
            request_context=request_context,
            request_id=request_id,
        )

    def restore_space(
        self,
        *,
        space_id: str,
        actor_id: str | None = None,
        request_context: RequestContext | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return self._set_archive(
            space_id=space_id,
            is_archived=False,
            actor_id=actor_id,
            request_context=request_context,
            request_id=request_id,
        )

    def _set_archive(
        self,
        *,
        space_id: str,
        is_archived: bool,
        actor_id: str | None,
        request_context: RequestContext | None,
        request_id: str | None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            before = self._require_space(uow, space_id)
            if request_context is not None:
                self._authorize_existing_mutation(uow, request_context, before)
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
            actor_type, trusted_actor_id, log_metadata = self._actor_log_fields(request_context, actor_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="space.archive" if is_archived else "space.restore",
                actor_type=actor_type,
                actor_id=trusted_actor_id,
                target_type="spaces",
                target_id=space_id,
                risk_level="yellow" if before["space_type"] == "app_room" else "green",
                before=before,
                after=after,
                request_id=request_id,
                metadata=log_metadata,
            )
            uow.commit()
        return after

    def _authorize_create(
        self,
        uow: SQLiteUnitOfWork,
        context: RequestContext,
        *,
        parent_id: str | None,
        space_type: str,
    ) -> None:
        if space_type in ROOT_ONLY_TYPES:
            if not context.is_root_scope:
                raise AppError(
                    "PTA-SPACE-SCOPE-0403",
                    "Only Root Chat can create or configure a top-level Room or system Space.",
                    403,
                )
            return
        if context.is_root_scope:
            return
        if space_type not in ROOM_CREATABLE_TYPES:
            raise AppError("PTA-SPACE-SCOPE-0403", "This Space type is not creatable inside a Room scope.", 403)
        if parent_id is None:
            raise AppError("PTA-SPACE-SCOPE-0403", "Room-scoped creation requires an in-scope parent.", 403)
        self._assert_scope_contains(uow, context, parent_id, mutation=True)

    def _authorize_existing_mutation(
        self,
        uow: SQLiteUnitOfWork,
        context: RequestContext,
        space: dict[str, Any],
    ) -> None:
        space_id = str(space["id"])
        if context.is_root_scope:
            return
        self._assert_scope_contains(uow, context, space_id, mutation=True)
        if space_id == self._scope_boundary_id(context):
            raise AppError(
                "PTA-SPACE-SCOPE-0403",
                "A Room, Project, or Object caller cannot move, reorder, archive, or restore its own scope root.",
                403,
            )
        if space["space_type"] in ROOT_ONLY_TYPES:
            raise AppError("PTA-SPACE-SCOPE-0403", "Only Root Chat can mutate this Space.", 403)

    def _assert_scope_contains(
        self,
        uow: SQLiteUnitOfWork,
        context: RequestContext,
        target_space_id: str,
        *,
        mutation: bool,
    ) -> None:
        if context.is_root_scope:
            return
        boundary_id = self._scope_boundary_id(context)
        if target_space_id == boundary_id:
            return
        assert uow.spaces is not None
        if target_space_id in uow.spaces.descendant_ids(boundary_id):
            return
        if mutation:
            raise AppError(
                "PTA-SPACE-SCOPE-0403",
                "The requested Space operation is outside the active caller scope.",
                403,
                details={"active_scope": context.scope_type},
            )
        # Read queries deliberately look like a missing object to prevent ID enumeration.
        raise AppError("PTA-SPACE-0404", "Space not found.", 404)

    @staticmethod
    def _scope_boundary_id(context: RequestContext) -> str:
        if context.scope_type == "room":
            if context.owning_room_id is None:
                raise AppError("PTA-AUTH-SCOPE-0500", "Room caller scope is invalid.", 500)
            return context.owning_room_id
        if context.scope_type in {"project", "object"}:
            return context.active_space_id
        return "space-root"

    @staticmethod
    def _actor_log_fields(
        context: RequestContext | None,
        legacy_actor_id: str | None,
    ) -> tuple[str, str | None, dict[str, Any]]:
        if context is None:
            return ("user" if legacy_actor_id else "system", legacy_actor_id, {})
        return (
            context.actor_type,
            context.actor_id,
            {
                "caller_scope_type": context.scope_type,
                "caller_active_space_id": context.active_space_id,
                "caller_owning_room_id": context.owning_room_id,
                "actor_source": "trusted_request_context",
            },
        )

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
