"""M25 Project, file registry, and Canvas state routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.project_workspace_service import ProjectWorkspaceService

router = APIRouter(tags=["project-workspace"])


class ProjectCreateRequest(BaseModel):
    name: str
    description: str = ""
    default_space_id: str | None = None
    default_model_instance_id: str | None = None
    default_context_limit: int = 40
    default_memory_mode: int = 1
    tool_settings: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    default_context_limit: int | None = None
    default_memory_mode: int | None = None
    tool_settings: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


class ProjectConversationLinkRequest(BaseModel):
    conversation_id: str
    link_type: str = "project_chat"
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectFileRegisterRequest(BaseModel):
    project_id: str | None = None
    conversation_id: str | None = None
    display_name: str
    original_filename: str = ""
    file_kind: str = "document"
    mime_type: str = ""
    size_bytes: int = 0
    checksum_sha256: str = ""
    storage_ref: str = ""
    storage_status: str = "registered"
    content_summary: str = ""
    text_excerpt: str = ""
    context_enabled: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ContextEnabledRequest(BaseModel):
    context_enabled: bool


class CanvasTabUpsertRequest(BaseModel):
    owner_type: str
    owner_id: str
    tab_key: str
    title: str
    tab_kind: str = "preview"
    source_type: str = ""
    source_id: str | None = None
    content_snapshot: str = ""
    sort_order: int = 100
    is_pinned: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/project-workspace/overview")
def get_project_workspace_overview(request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).overview()


@router.get("/api/projects")
def list_projects(request: Request, include_archived: bool = Query(default=False)) -> dict[str, Any]:
    return {"projects": ProjectWorkspaceService(get_settings(request)).list_projects(include_archived=include_archived)}


@router.post("/api/projects")
def create_project(payload: ProjectCreateRequest, request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).create_project(
        name=payload.name,
        description=payload.description,
        default_space_id=payload.default_space_id,
        default_model_instance_id=payload.default_model_instance_id,
        default_context_limit=payload.default_context_limit,
        default_memory_mode=payload.default_memory_mode,
        tool_settings=payload.tool_settings,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.patch("/api/projects/{project_id}")
def update_project(project_id: str, payload: ProjectUpdateRequest, request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).update_project(
        project_id=project_id,
        name=payload.name,
        description=payload.description,
        default_context_limit=payload.default_context_limit,
        default_memory_mode=payload.default_memory_mode,
        tool_settings=payload.tool_settings,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.delete("/api/projects/{project_id}")
def delete_project(project_id: str, request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).archive_project(
        project_id=project_id,
        request_id=str(request.state.request_id),
    )


@router.get("/api/projects/{project_id}/conversation-links")
def list_project_conversation_links(project_id: str, request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).list_project_conversation_links(project_id=project_id)


@router.post("/api/projects/{project_id}/conversation-links")
def link_project_conversation(project_id: str, payload: ProjectConversationLinkRequest, request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).link_conversation(
        project_id=project_id,
        conversation_id=payload.conversation_id,
        link_type=payload.link_type,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )


@router.get("/api/project-files")
def list_project_files(
    request: Request,
    project_id: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    context_enabled: bool | None = Query(default=None),
    include_archived: bool = Query(default=False),
) -> dict[str, Any]:
    return {
        "project_files": ProjectWorkspaceService(get_settings(request)).list_files(
            project_id=project_id,
            conversation_id=conversation_id,
            context_enabled=context_enabled,
            include_archived=include_archived,
        )
    }


@router.post("/api/project-files")
def register_project_file(payload: ProjectFileRegisterRequest, request: Request) -> dict[str, Any]:
    return {
        "project_file": ProjectWorkspaceService(get_settings(request)).register_file(
            project_id=payload.project_id,
            conversation_id=payload.conversation_id,
            display_name=payload.display_name,
            original_filename=payload.original_filename,
            file_kind=payload.file_kind,
            mime_type=payload.mime_type,
            size_bytes=payload.size_bytes,
            checksum_sha256=payload.checksum_sha256,
            storage_ref=payload.storage_ref,
            storage_status=payload.storage_status,
            content_summary=payload.content_summary,
            text_excerpt=payload.text_excerpt,
            context_enabled=payload.context_enabled,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/api/project-files/{file_id}/context")
def set_project_file_context(file_id: str, payload: ContextEnabledRequest, request: Request) -> dict[str, Any]:
    return {
        "project_file": ProjectWorkspaceService(get_settings(request)).set_file_context_enabled(
            file_id=file_id,
            context_enabled=payload.context_enabled,
            request_id=str(request.state.request_id),
        )
    }


@router.get("/api/canvas")
def get_canvas(owner_type: str, owner_id: str, request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).get_canvas(owner_type=owner_type, owner_id=owner_id)


@router.post("/api/canvas/tabs")
def upsert_canvas_tab(payload: CanvasTabUpsertRequest, request: Request) -> dict[str, Any]:
    return ProjectWorkspaceService(get_settings(request)).upsert_canvas_tab(
        owner_type=payload.owner_type,
        owner_id=payload.owner_id,
        tab_key=payload.tab_key,
        title=payload.title,
        tab_kind=payload.tab_kind,
        source_type=payload.source_type,
        source_id=payload.source_id,
        content_snapshot=payload.content_snapshot,
        sort_order=payload.sort_order,
        is_pinned=payload.is_pinned,
        metadata=payload.metadata,
        request_id=str(request.state.request_id),
    )
