"""M13 Core AI private Notebook API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.private_notebook_service import PrivateNotebookService

def require_verified_notebook_access_grant() -> None:
    """Fail closed until the verified Core-AI-consent access grant is implemented."""

    raise AppError(
        "PTA-NOTEBOOK-ACCESS-0403",
        "Private Notebook HTTP access requires a verified Core AI consent grant.",
        403,
        details={"required_flow": "core_ai_consent_and_temporary_code"},
    )


router = APIRouter(
    prefix="/api/private-notebooks",
    tags=["private-notebooks"],
    dependencies=[Depends(require_verified_notebook_access_grant)],
)


class NotebookActorPayload(BaseModel):
    actor_type: str = "user"
    actor_id: str | None = None
    model_instance_id: str | None = None


class PageCreatePayload(NotebookActorPayload):
    title: str
    summary: str = ""
    page_type: str = "note"
    parent_page_id: str | None = None
    database_id: str | None = None
    importance: str = "normal"
    icon: str = ""
    cover: str = ""


class PageContentUpdatePayload(NotebookActorPayload):
    title: str | None = None
    summary: str | None = None
    importance: str | None = None


class PageDecorationPayload(NotebookActorPayload):
    icon: str | None = None
    cover: str | None = None
    sort_order: int | None = None
    is_collapsed: bool | None = None
    layout: dict[str, Any] | None = None
    decoration: dict[str, Any] | None = None


class BlockCreatePayload(NotebookActorPayload):
    block_type: str = "paragraph"
    content: str = ""
    summary: str = ""
    importance: str = "normal"


class BlockUpdatePayload(NotebookActorPayload):
    content: str | None = None
    summary: str | None = None
    is_collapsed: bool | None = None
    sort_order: int | None = None


class DeleteProposalPayload(NotebookActorPayload):
    reason: str = ""


class PromoteProposalPayload(NotebookActorPayload):
    title: str | None = None
    summary: str | None = None
    content: str | None = None


class ContextSnippetsPayload(BaseModel):
    model_instance_id: str
    query: str = ""
    memory_mode: int = Field(default=3, ge=0, le=3)
    limit: int = Field(default=3, ge=1, le=10)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("")
def list_private_notebooks(
    request: Request,
    actor_type: str = Query(default="user"),
    model_instance_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).list_notebooks(
        actor_type=actor_type,
        model_instance_id=model_instance_id,
        request_id=str(request.state.request_id),
    )




@router.post("/context-snippets")
def notebook_context_snippets(payload: ContextSnippetsPayload, request: Request) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).context_snippets_for_model(
        model_instance_id=payload.model_instance_id,
        memory_mode=payload.memory_mode,
        query=payload.query,
        limit=payload.limit,
        request_id=str(request.state.request_id),
    )


@router.get("/{notebook_id}")
def get_private_notebook(
    notebook_id: str,
    request: Request,
    actor_type: str = Query(default="user"),
    model_instance_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).get_notebook(
        notebook_id=notebook_id,
        actor_type=actor_type,
        model_instance_id=model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.get("/{notebook_id}/pages")
def list_private_notebook_pages(
    notebook_id: str,
    request: Request,
    actor_type: str = Query(default="user"),
    model_instance_id: str | None = Query(default=None),
    include_blocks: bool = Query(default=False),
) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).list_pages(
        notebook_id=notebook_id,
        actor_type=actor_type,
        model_instance_id=model_instance_id,
        include_blocks=include_blocks,
        request_id=str(request.state.request_id),
    )


@router.post("/{notebook_id}/pages")
def create_private_notebook_page(notebook_id: str, payload: PageCreatePayload, request: Request) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).create_page(
        notebook_id=notebook_id,
        title=payload.title,
        summary=payload.summary,
        page_type=payload.page_type,
        parent_page_id=payload.parent_page_id,
        database_id=payload.database_id,
        importance=payload.importance,
        icon=payload.icon,
        cover=payload.cover,
        actor_type=payload.actor_type,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.get("/pages/{page_id}")
def get_private_notebook_page(
    page_id: str,
    request: Request,
    actor_type: str = Query(default="user"),
    model_instance_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).get_page(
        page_id=page_id,
        actor_type=actor_type,
        model_instance_id=model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.patch("/pages/{page_id}")
def update_private_notebook_page_content(
    page_id: str,
    payload: PageContentUpdatePayload,
    request: Request,
) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).update_page_content(
        page_id=page_id,
        title=payload.title,
        summary=payload.summary,
        importance=payload.importance,
        actor_type=payload.actor_type,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.patch("/pages/{page_id}/decoration")
def update_private_notebook_page_decoration(
    page_id: str,
    payload: PageDecorationPayload,
    request: Request,
) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).update_page_decoration(
        page_id=page_id,
        icon=payload.icon,
        cover=payload.cover,
        sort_order=payload.sort_order,
        is_collapsed=payload.is_collapsed,
        layout=payload.layout,
        decoration=payload.decoration,
        actor_type=payload.actor_type,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.post("/pages/{page_id}/blocks")
def create_private_notebook_block(page_id: str, payload: BlockCreatePayload, request: Request) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).create_block(
        page_id=page_id,
        block_type=payload.block_type,
        content=payload.content,
        summary=payload.summary,
        importance=payload.importance,
        actor_type=payload.actor_type,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.patch("/blocks/{block_id}")
def update_private_notebook_block(block_id: str, payload: BlockUpdatePayload, request: Request) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).update_block(
        block_id=block_id,
        content=payload.content,
        summary=payload.summary,
        is_collapsed=payload.is_collapsed,
        sort_order=payload.sort_order,
        actor_type=payload.actor_type,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.post("/pages/{page_id}/delete-proposal")
def propose_private_notebook_page_delete(page_id: str, payload: DeleteProposalPayload, request: Request) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).propose_delete_important_page(
        page_id=page_id,
        reason=payload.reason,
        actor_type=payload.actor_type,
        actor_id=payload.actor_id,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )


@router.post("/pages/{page_id}/promote-to-public-core")
def propose_private_notebook_promote(page_id: str, payload: PromoteProposalPayload, request: Request) -> dict[str, Any]:
    return PrivateNotebookService(get_settings(request)).propose_promote_to_public_core(
        page_id=page_id,
        title=payload.title,
        summary=payload.summary,
        content=payload.content,
        actor_type=payload.actor_type,
        actor_id=payload.actor_id,
        model_instance_id=payload.model_instance_id,
        request_id=str(request.state.request_id),
    )
