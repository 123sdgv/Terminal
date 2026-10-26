"""V42 Artifact, conversation archive, and non-destructive retention review API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.request_context import get_request_context
from private_ai_terminal.services.artifact_service import ArtifactService, RetentionReviewService, RetentionPurgeService
from private_ai_terminal.services.request_scope_service import RequestScopeService

router = APIRouter(tags=["artifacts"])


class ArtifactCreateRequest(BaseModel):
    conversation_id: str
    display_name: str = Field(min_length=1, max_length=255)
    artifact_type: str = "document"
    origin_type: str = "user"
    content_text: str = Field(default="", max_length=2_097_152)
    preview_text: str | None = Field(default=None, max_length=16_000)
    status: str = "complete"
    original_filename: str = Field(default="", max_length=255)
    mime_type: str = Field(default="text/plain", max_length=255)
    checksum_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    project_id: str | None = None
    created_by_model_instance_id: str | None = None
    source_type: str = "message"
    source_id: str | None = None
    source_version_id: str | None = None
    source_snapshot_hash: str = Field(default="", max_length=128)
    message_id: str | None = None
    message_version_id: str | None = None
    message_link_type: str = "generated"
    context_build_record_id: str | None = None
    context_link_type: str = "generated"
    metadata: dict[str, Any] = Field(default_factory=dict)


class ArtifactVersionCreateRequest(BaseModel):
    content_text: str = Field(default="", max_length=2_097_152)
    preview_text: str | None = Field(default=None, max_length=16_000)
    status: str = "complete"
    original_filename: str = Field(default="", max_length=255)
    mime_type: str = Field(default="text/plain", max_length=255)
    checksum_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    source_type: str = "message"
    source_id: str | None = None
    source_version_id: str | None = None
    source_snapshot_hash: str = Field(default="", max_length=128)
    message_id: str | None = None
    message_version_id: str | None = None
    message_link_type: str = "generated"
    context_build_record_id: str | None = None
    context_link_type: str = "generated"
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetentionReviewPrepareRequest(BaseModel):
    conversation_id: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ArtifactCopyRequest(BaseModel):
    target_conversation_id: str
    version_id: str | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=255)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetentionPurgePrepareRequest(BaseModel):
    expected_snapshot_hash: str = Field(min_length=64, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetentionPurgeExecuteRequest(BaseModel):
    expected_snapshot_hash: str = Field(min_length=64, max_length=64)
    confirmation_text: str = Field(min_length=1, max_length=32)


def _settings(request: Request):
    return request.app.state.settings


def _idempotency_key(value: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200)) -> str:
    return value


@router.get("/api/artifacts/overview", operation_id="get_artifact_kernel_overview")
def artifact_overview(request: Request) -> dict[str, Any]:
    return ArtifactService(_settings(request)).overview()


@router.post("/api/artifacts", operation_id="create_conversation_artifact")
def create_artifact(
    payload: ArtifactCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        payload.conversation_id,
        mutation=True,
    )
    return ArtifactService(settings).create_artifact(
        request_id=str(request.state.request_id),
        idempotency_key=idempotency_key,
        conversation_id=payload.conversation_id,
        display_name=payload.display_name,
        artifact_type=payload.artifact_type,
        origin_type=payload.origin_type,
        content_text=payload.content_text,
        preview_text=payload.preview_text,
        status=payload.status,
        original_filename=payload.original_filename,
        mime_type=payload.mime_type,
        checksum_sha256=payload.checksum_sha256,
        project_id=payload.project_id,
        created_by_model_instance_id=payload.created_by_model_instance_id,
        source_type=payload.source_type,
        source_id=payload.source_id,
        source_version_id=payload.source_version_id,
        source_snapshot_hash=payload.source_snapshot_hash,
        message_id=payload.message_id,
        message_version_id=payload.message_version_id,
        message_link_type=payload.message_link_type,
        context_build_record_id=payload.context_build_record_id,
        context_link_type=payload.context_link_type,
        metadata=payload.metadata,
    )


@router.post("/api/artifacts/{artifact_id}/versions", operation_id="create_artifact_version")
def create_artifact_version(
    artifact_id: str,
    payload: ArtifactVersionCreateRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_artifact_access(
        get_request_context(request),
        artifact_id,
        mutation=True,
    )
    return ArtifactService(settings).add_version(
        request_id=str(request.state.request_id),
        idempotency_key=idempotency_key,
        artifact_id=artifact_id,
        content_text=payload.content_text,
        preview_text=payload.preview_text,
        status=payload.status,
        original_filename=payload.original_filename,
        mime_type=payload.mime_type,
        checksum_sha256=payload.checksum_sha256,
        source_type=payload.source_type,
        source_id=payload.source_id,
        source_version_id=payload.source_version_id,
        source_snapshot_hash=payload.source_snapshot_hash,
        message_id=payload.message_id,
        message_version_id=payload.message_version_id,
        message_link_type=payload.message_link_type,
        context_build_record_id=payload.context_build_record_id,
        context_link_type=payload.context_link_type,
        metadata=payload.metadata,
    )


@router.get("/api/artifacts", operation_id="list_conversation_artifacts")
def list_artifacts(
    request: Request,
    conversation_id: str = Query(min_length=1),
    artifact_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    include_purged: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        conversation_id,
        mutation=False,
    )
    return ArtifactService(settings).list_archive(
        conversation_id=conversation_id,
        artifact_type=artifact_type,
        version_status=status,
        include_purged=include_purged,
        limit=limit,
        offset=offset,
    )


@router.get("/api/conversations/{conversation_id}/artifacts", operation_id="get_conversation_artifact_archive")
def get_conversation_archive(
    conversation_id: str,
    request: Request,
    artifact_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        conversation_id,
        mutation=False,
    )
    return ArtifactService(settings).list_archive(
        conversation_id=conversation_id,
        artifact_type=artifact_type,
        version_status=status,
    )


@router.get("/api/artifacts/{artifact_id}", operation_id="get_conversation_artifact")
def get_artifact(artifact_id: str, request: Request) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_artifact_access(get_request_context(request), artifact_id, mutation=False)
    return ArtifactService(settings).get_artifact(artifact_id)


@router.get("/api/artifacts/{artifact_id}/versions", operation_id="list_artifact_versions")
def list_artifact_versions(artifact_id: str, request: Request) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_artifact_access(get_request_context(request), artifact_id, mutation=False)
    return ArtifactService(settings).list_versions(artifact_id)


@router.get("/api/artifacts/{artifact_id}/preview", operation_id="preview_artifact_version")
def preview_artifact(
    artifact_id: str,
    request: Request,
    version_id: str | None = Query(default=None),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_artifact_access(get_request_context(request), artifact_id, mutation=False)
    return ArtifactService(settings).preview(artifact_id, version_id=version_id)


@router.post("/api/artifacts/{artifact_id}/copy-content", operation_id="copy_artifact_text_content")
def copy_artifact_content(
    artifact_id: str,
    request: Request,
    version_id: str | None = Query(default=None),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_artifact_access(get_request_context(request), artifact_id, mutation=False)
    return ArtifactService(settings).copy_content(artifact_id, version_id=version_id)


@router.get("/api/artifacts/{artifact_id}/source-message", operation_id="get_artifact_source_messages")
def get_artifact_source_messages(
    artifact_id: str,
    request: Request,
    version_id: str | None = Query(default=None),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_artifact_access(get_request_context(request), artifact_id, mutation=False)
    return ArtifactService(settings).source_messages(artifact_id, version_id=version_id)


@router.post("/api/artifacts/{artifact_id}/copy-to-conversation", operation_id="copy_artifact_to_conversation")
def copy_artifact_to_conversation(
    artifact_id: str,
    payload: ArtifactCopyRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    settings = _settings(request)
    scope = RequestScopeService(settings)
    scope.assert_artifact_access(get_request_context(request), artifact_id, mutation=False)
    scope.assert_conversation_access(
        get_request_context(request), payload.target_conversation_id, mutation=True
    )
    return ArtifactService(settings).copy_to_conversation(
        request_id=str(request.state.request_id),
        idempotency_key=idempotency_key,
        artifact_id=artifact_id,
        target_conversation_id=payload.target_conversation_id,
        version_id=payload.version_id,
        display_name=payload.display_name,
        metadata=payload.metadata,
    )


@router.post("/api/retention/review", operation_id="prepare_conversation_retention_review")
def prepare_retention_review(
    payload: RetentionReviewPrepareRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        payload.conversation_id,
        mutation=True,
    )
    return RetentionReviewService(settings).prepare(
        request_id=str(request.state.request_id),
        idempotency_key=idempotency_key,
        conversation_id=payload.conversation_id,
        metadata=payload.metadata,
    )


@router.get("/api/conversations/{conversation_id}/retention-reviews", operation_id="list_conversation_retention_reviews")
def list_retention_reviews(
    conversation_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_conversation_access(
        get_request_context(request),
        conversation_id,
        mutation=False,
    )
    return RetentionReviewService(settings).list_for_conversation(conversation_id, limit=limit)


@router.get("/api/retention/reviews/{review_id}", operation_id="get_conversation_retention_review")
def get_retention_review(review_id: str, request: Request) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_retention_review_access(
        get_request_context(request),
        review_id,
        mutation=False,
    )
    return RetentionReviewService(settings).get(review_id)


@router.post("/api/retention/reviews/{review_id}/mark-reviewed", operation_id="acknowledge_conversation_retention_review")
def mark_retention_reviewed(review_id: str, request: Request) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_retention_review_access(
        get_request_context(request),
        review_id,
        mutation=True,
    )
    return RetentionReviewService(settings).mark_reviewed(
        review_id=review_id,
        request_id=str(request.state.request_id),
    )


@router.post("/api/retention/reviews/{review_id}/prepare-purge", operation_id="prepare_artifact_purge_transaction")
def prepare_artifact_purge(
    review_id: str,
    payload: RetentionPurgePrepareRequest,
    request: Request,
    idempotency_key: str = Header(alias="X-Idempotency-Key", min_length=1, max_length=200),
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_retention_review_access(
        get_request_context(request), review_id, mutation=True
    )
    return RetentionPurgeService(settings).prepare(
        request_id=str(request.state.request_id),
        idempotency_key=idempotency_key,
        review_id=review_id,
        expected_snapshot_hash=payload.expected_snapshot_hash,
        metadata=payload.metadata,
    )


@router.get("/api/retention/purge-transactions/{transaction_id}", operation_id="get_artifact_purge_transaction")
def get_artifact_purge(transaction_id: str, request: Request) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_purge_transaction_access(
        get_request_context(request), transaction_id, mutation=False
    )
    return RetentionPurgeService(settings).get(transaction_id)


@router.post("/api/retention/purge-transactions/{transaction_id}/execute", operation_id="execute_artifact_purge_transaction")
def execute_artifact_purge(
    transaction_id: str,
    payload: RetentionPurgeExecuteRequest,
    request: Request,
) -> dict[str, Any]:
    settings = _settings(request)
    RequestScopeService(settings).assert_purge_transaction_access(
        get_request_context(request), transaction_id, mutation=True
    )
    return RetentionPurgeService(settings).execute(
        transaction_id=transaction_id,
        request_id=str(request.state.request_id),
        expected_snapshot_hash=payload.expected_snapshot_hash,
        confirmation_text=payload.confirmation_text,
    )
