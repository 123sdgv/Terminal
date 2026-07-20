"""M03 Space tree API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.space_service import SpaceService

router = APIRouter(prefix="/api/spaces", tags=["spaces"])


class SpaceCreateRequest(BaseModel):
    parent_id: str | None = None
    space_type: str
    name: str
    app_type: str | None = None
    icon: str = ""
    description: str = ""
    default_memory_mode: int = Field(default=0, ge=0, le=3)
    default_context_limit: int = Field(default=40, ge=1, le=500)
    default_core_ai_policy: dict[str, Any] = Field(default_factory=dict)
    default_external_api_policy: dict[str, Any] = Field(default_factory=dict)
    default_local_compression_policy: dict[str, Any] = Field(default_factory=dict)
    sort_order: int | None = Field(default=None, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SpaceMoveRequest(BaseModel):
    new_parent_id: str
    sort_order: int | None = Field(default=None, ge=0)


class SpaceSortRequest(BaseModel):
    sort_order: int = Field(ge=0)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/tree")
def get_tree(request: Request, include_archived: bool = Query(default=False)) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {"spaces": service.tree(include_archived=include_archived)}


@router.get("/{space_id}")
def get_space(space_id: str, request: Request) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {"space": service.get_space(space_id)}


@router.post("")
def create_space(payload: SpaceCreateRequest, request: Request) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {
        "space": service.create_space(
            parent_id=payload.parent_id,
            space_type=payload.space_type,
            name=payload.name,
            app_type=payload.app_type,
            icon=payload.icon,
            description=payload.description,
            default_memory_mode=payload.default_memory_mode,
            default_context_limit=payload.default_context_limit,
            default_core_ai_policy=payload.default_core_ai_policy,
            default_external_api_policy=payload.default_external_api_policy,
            default_local_compression_policy=payload.default_local_compression_policy,
            sort_order=payload.sort_order,
            metadata=payload.metadata,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/{space_id}/move")
def move_space(space_id: str, payload: SpaceMoveRequest, request: Request) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {
        "space": service.move_space(
            space_id=space_id,
            new_parent_id=payload.new_parent_id,
            sort_order=payload.sort_order,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/{space_id}/sort")
def sort_space(space_id: str, payload: SpaceSortRequest, request: Request) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {
        "space": service.reorder_space(
            space_id=space_id,
            sort_order=payload.sort_order,
            request_id=str(request.state.request_id),
        )
    }


@router.patch("/{space_id}/archive")
def archive_space(space_id: str, request: Request) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {"space": service.archive_space(space_id=space_id, request_id=str(request.state.request_id))}


@router.patch("/{space_id}/restore")
def restore_space(space_id: str, request: Request) -> dict[str, Any]:
    service = SpaceService(get_settings(request))
    return {"space": service.restore_space(space_id=space_id, request_id=str(request.state.request_id))}
