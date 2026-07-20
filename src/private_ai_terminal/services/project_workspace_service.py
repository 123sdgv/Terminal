"""M25 Project, file registry, and Canvas state services."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

PROJECT_TOOL_DEFAULTS = {
    "search": False,
    "voice": False,
    "image_generation": False,
    "mcp": False,
    "sandbox": False,
    "file_library": True,
}


class ProjectWorkspaceService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            assert uow.project_files is not None
            projects = uow.projects.list(include_archived=True, limit=100)
            files = uow.project_files.list(include_archived=True, limit=500)
            uow.commit()
        return {
            "projects": projects,
            "project_files": files,
            "m25_boundaries": {
                "files_enter_context_automatically": False,
                "context_builder_records_project_files": True,
                "canvas_executes_code": False,
                "canvas_is_right_drawer_state": True,
            },
        }

    def create_project(
        self,
        *,
        name: str,
        description: str = "",
        default_space_id: str | None = None,
        default_model_instance_id: str | None = None,
        default_context_limit: int = 40,
        default_memory_mode: int = 1,
        tool_settings: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not name.strip():
            raise AppError("PTA-M25-PROJECT-1000", "Project name is required.", 400)
        if default_context_limit < 0 or default_context_limit > 500:
            raise AppError("PTA-M25-PROJECT-1001", "default_context_limit must be between 0 and 500.", 400)
        merged_tools = {**PROJECT_TOOL_DEFAULTS, **(tool_settings or {})}
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            if default_space_id is not None:
                assert uow.spaces is not None
                if uow.spaces.get(default_space_id) is None:
                    raise AppError("PTA-M25-PROJECT-1002", "Default space not found.", 400)
            if default_model_instance_id is not None:
                assert uow.model_instances is not None
                if uow.model_instances.get(default_model_instance_id) is None:
                    raise AppError("PTA-M25-PROJECT-1003", "Default model instance not found.", 400)
            project = uow.projects.create(
                name=name,
                description=description,
                default_space_id=default_space_id,
                default_model_instance_id=default_model_instance_id,
                default_context_limit=default_context_limit,
                default_memory_mode=default_memory_mode,
                tool_settings=merged_tools,
                metadata=metadata,
            )
            canvas = uow.canvas_states.ensure(owner_type="project", owner_id=str(project["id"]), metadata={"created_by": "m25_project_create"})
            uow.canvas_tabs.upsert(
                canvas_state_id=str(canvas["id"]),
                tab_key="project-home",
                title="Project Home",
                tab_kind="preview",
                source_type="project",
                source_id=str(project["id"]),
                content_snapshot=f"Project: {project['name']}\n{project['description']}",
                sort_order=0,
                is_pinned=True,
                metadata={"created_by": "m25_seed"},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="project.create",
                actor_type="user",
                target_type="projects",
                target_id=str(project["id"]),
                risk_level="green",
                after=project,
                request_id=request_id,
            )
            uow.commit()
        return {"project": project, "canvas_state": canvas}

    def list_projects(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            projects = uow.projects.list(include_archived=include_archived)
            uow.commit()
        return projects

    def update_project(
        self,
        *,
        project_id: str,
        name: str | None = None,
        description: str | None = None,
        default_context_limit: int | None = None,
        default_memory_mode: int | None = None,
        tool_settings: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if name is not None and not name.strip():
            raise AppError("PTA-M25-PROJECT-1000", "Project name is required.", 400)
        if default_context_limit is not None and (default_context_limit < 0 or default_context_limit > 500):
            raise AppError("PTA-M25-PROJECT-1001", "default_context_limit must be between 0 and 500.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            assert uow.logs is not None
            before = uow.projects.get(project_id)
            if before is None:
                raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            after = uow.projects.update_settings(
                project_id,
                name=name,
                description=description,
                default_context_limit=default_context_limit,
                default_memory_mode=default_memory_mode,
                tool_settings=tool_settings,
                metadata=metadata,
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="project.update",
                actor_type="user",
                target_type="projects",
                target_id=project_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"project": after}

    def archive_project(self, *, project_id: str, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            assert uow.logs is not None
            before = uow.projects.get(project_id)
            if before is None:
                raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            after = uow.projects.update_settings(project_id, status="deleted_soft")
            uow.logs.insert(
                log_type="mutation_log",
                action_type="project.delete_soft",
                actor_type="user",
                target_type="projects",
                target_id=project_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return {"project": after}

    def list_project_conversation_links(self, *, project_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            assert uow.conversations is not None
            assert uow.project_conversation_links is not None
            if uow.projects.get(project_id) is None:
                raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            links = uow.project_conversation_links.list_for_project(project_id)
            conversations = []
            for link in links:
                conversation = uow.conversations.get_conversation(str(link["conversation_id"]))
                if conversation is not None and conversation.get("status") == "active":
                    conversations.append({"link": link, "conversation": conversation})
            uow.commit()
        return {"links": links, "conversations": conversations}

    def link_conversation(
        self,
        *,
        project_id: str,
        conversation_id: str,
        link_type: str = "project_chat",
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            assert uow.conversations is not None
            assert uow.project_conversation_links is not None
            assert uow.canvas_states is not None
            assert uow.logs is not None
            if uow.projects.get(project_id) is None:
                raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            if uow.conversations.get_conversation(conversation_id) is None:
                raise AppError("PTA-M25-CHAT-0404", "Conversation not found.", 404)
            link = uow.project_conversation_links.link(
                project_id=project_id,
                conversation_id=conversation_id,
                link_type=link_type,
                metadata=metadata,
            )
            canvas = uow.canvas_states.ensure(owner_type="conversation", owner_id=conversation_id, metadata={"project_id": project_id})
            uow.logs.insert(
                log_type="mutation_log",
                action_type="project.conversation.link",
                actor_type="user",
                target_type="project_conversation_links",
                target_id=str(link["id"]),
                risk_level="green",
                after={"link": link, "canvas_state": canvas},
                request_id=request_id,
            )
            uow.commit()
        return {"link": link, "canvas_state": canvas}

    def register_file(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        display_name: str,
        original_filename: str = "",
        file_kind: str = "document",
        mime_type: str = "",
        size_bytes: int = 0,
        checksum_sha256: str = "",
        storage_ref: str = "",
        storage_status: str = "registered",
        content_summary: str = "",
        text_excerpt: str = "",
        context_enabled: bool = False,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not display_name.strip():
            raise AppError("PTA-M25-FILE-1000", "display_name is required.", 400)
        if project_id is None and conversation_id is None:
            raise AppError("PTA-M25-FILE-1001", "A file must belong to a project or conversation.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.project_files is not None
            assert uow.logs is not None
            if project_id is not None:
                assert uow.projects is not None
                if uow.projects.get(project_id) is None:
                    raise AppError("PTA-M25-PROJECT-0404", "Project not found.", 404)
            if conversation_id is not None:
                assert uow.conversations is not None
                if uow.conversations.get_conversation(conversation_id) is None:
                    raise AppError("PTA-M25-CHAT-0404", "Conversation not found.", 404)
            item = uow.project_files.create(
                project_id=project_id,
                conversation_id=conversation_id,
                display_name=display_name,
                original_filename=original_filename,
                file_kind=file_kind,
                mime_type=mime_type,
                size_bytes=size_bytes,
                checksum_sha256=checksum_sha256,
                storage_ref=storage_ref,
                storage_status=storage_status,
                content_summary=content_summary,
                text_excerpt=text_excerpt,
                context_enabled=context_enabled,
                metadata={**(metadata or {}), "raw_binary_stored_in_db": False},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="project_file.register",
                actor_type="user",
                target_type="project_files",
                target_id=str(item["id"]),
                risk_level="green",
                after=item,
                request_id=request_id,
                metadata={"raw_binary_stored_in_db": False},
            )
            uow.commit()
        return item

    def list_files(
        self,
        *,
        project_id: str | None = None,
        conversation_id: str | None = None,
        context_enabled: bool | None = None,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.project_files is not None
            files = uow.project_files.list(
                project_id=project_id,
                conversation_id=conversation_id,
                context_enabled=context_enabled,
                include_archived=include_archived,
            )
            uow.commit()
        return files

    def set_file_context_enabled(
        self,
        *,
        file_id: str,
        context_enabled: bool,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.project_files is not None
            assert uow.logs is not None
            before = uow.project_files.get(file_id)
            if before is None:
                raise AppError("PTA-M25-FILE-0404", "File not found.", 404)
            after = uow.project_files.set_context_enabled(file_id, context_enabled=context_enabled)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="project_file.context.enable" if context_enabled else "project_file.context.disable",
                actor_type="user",
                target_type="project_files",
                target_id=file_id,
                risk_level="yellow" if context_enabled else "green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def get_canvas(self, *, owner_type: str, owner_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            state = uow.canvas_states.ensure(owner_type=owner_type, owner_id=owner_id, metadata={"created_by": "m25_get_canvas"})
            tabs = uow.canvas_tabs.list_for_state(str(state["id"]))
            uow.commit()
        return {"canvas_state": state, "canvas_tabs": tabs}

    def upsert_canvas_tab(
        self,
        *,
        owner_type: str,
        owner_id: str,
        tab_key: str,
        title: str,
        tab_kind: str = "preview",
        source_type: str = "",
        source_id: str | None = None,
        content_snapshot: str = "",
        sort_order: int = 100,
        is_pinned: bool = False,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.canvas_states is not None
            assert uow.canvas_tabs is not None
            assert uow.logs is not None
            state = uow.canvas_states.ensure(owner_type=owner_type, owner_id=owner_id, metadata={"created_by": "m25_tab_upsert"})
            tab = uow.canvas_tabs.upsert(
                canvas_state_id=str(state["id"]),
                tab_key=tab_key,
                title=title,
                tab_kind=tab_kind,
                source_type=source_type,
                source_id=source_id,
                content_snapshot=content_snapshot,
                sort_order=sort_order,
                is_pinned=is_pinned,
                metadata=metadata,
            )
            state = uow.canvas_states.set_active_tab(str(state["id"]), active_tab_key=tab_key)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="canvas_tab.upsert",
                actor_type="user",
                target_type="canvas_tabs",
                target_id=str(tab["id"]),
                risk_level="green",
                after={"canvas_state": state, "canvas_tab": tab},
                request_id=request_id,
            )
            uow.commit()
        return {"canvas_state": state, "canvas_tab": tab}
