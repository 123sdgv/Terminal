"""V42 Artifact Kernel and per-conversation archive services.

This phase intentionally implements immutable metadata/text artifacts and a
non-destructive retention review. It does not delete files or expose host paths.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import to_json_text
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

ARTIFACT_TYPES = {
    "document",
    "image",
    "code",
    "code_package",
    "archive",
    "reference_bridge_txt",
    "sandbox_output",
    "search_report",
    "audio",
    "other",
}
VERSION_STATUSES = {"complete", "partial", "failed", "interrupted", "superseded"}
ORIGIN_TYPES = {"user", "model", "tool", "system"}
SOURCE_TYPES = {
    "user_upload",
    "model_output",
    "tool_output",
    "sandbox",
    "search",
    "reference_bridge",
    "message",
    "manual_import",
    "copied_artifact",
}
MESSAGE_LINK_TYPES = {"attached", "generated", "referenced", "copied"}
CONTEXT_LINK_TYPES = {"used", "generated", "mentioned"}
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_PREVIEW_CHARS = 16_000


class ArtifactService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        return {
            "schema": "v42_artifact_archive_v1",
            "immutable_versions": True,
            "conversation_archive": True,
            "failed_partial_interrupted_preserved": True,
            "host_storage_paths_public": False,
            "notebook_source_allowed": False,
            "retention_review": "frozen_review_then_explicit_artifact_purge",
            "purge_enabled": True,
            "purge_scope": "artifact_content_only",
            "conversation_messages_or_ctx_purged": False,
        }

    def create_artifact(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        conversation_id: str,
        display_name: str,
        artifact_type: str,
        origin_type: str,
        content_text: str = "",
        preview_text: str | None = None,
        status: str = "complete",
        original_filename: str = "",
        mime_type: str = "text/plain",
        checksum_sha256: str | None = None,
        project_id: str | None = None,
        created_by_model_instance_id: str | None = None,
        source_type: str = "message",
        source_id: str | None = None,
        source_version_id: str | None = None,
        source_snapshot_hash: str = "",
        message_id: str | None = None,
        message_version_id: str | None = None,
        message_link_type: str = "generated",
        context_build_record_id: str | None = None,
        context_link_type: str = "generated",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_common(
            idempotency_key=idempotency_key,
            display_name=display_name,
            artifact_type=artifact_type,
            origin_type=origin_type,
            status=status,
            original_filename=original_filename,
            mime_type=mime_type,
            source_type=source_type,
            message_link_type=message_link_type,
            context_link_type=context_link_type,
        )
        payload = self._content_payload(content_text, preview_text, checksum_sha256)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            assert uow.conversations is not None
            assert uow.logs is not None
            existing = uow.artifacts.get_artifact_by_idempotency_key(idempotency_key)
            if existing is not None:
                if str(existing["conversation_id"]) != conversation_id:
                    raise AppError("PTA-ARTIFACT-4091", "Idempotency key belongs to another conversation.", 409)
                result = self._artifact_detail_from_uow(uow, str(existing["id"]))
                uow.commit()
                return result

            conversation = uow.conversations.get_conversation(conversation_id)
            if conversation is None or conversation.get("status") == "deleted_soft":
                raise AppError("PTA-ARTIFACT-0404", "Conversation not found.", 404)
            self._validate_project_link(uow, conversation_id=conversation_id, project_id=project_id)
            self._validate_model_origin(
                uow,
                origin_type=origin_type,
                created_by_model_instance_id=created_by_model_instance_id,
            )
            self._validate_message_link(
                uow,
                conversation_id=conversation_id,
                message_id=message_id,
                message_version_id=message_version_id,
            )
            self._validate_context_link(
                uow,
                conversation_id=conversation_id,
                context_build_record_id=context_build_record_id,
            )

            artifact = uow.artifacts.create_artifact(
                request_id=request_id,
                idempotency_key=idempotency_key,
                conversation_id=conversation_id,
                space_id=str(conversation["space_id"]),
                project_id=project_id,
                artifact_type=artifact_type,
                display_name=display_name,
                origin_type=origin_type,
                created_by_model_instance_id=created_by_model_instance_id,
                metadata=metadata,
            )
            version = uow.artifacts.add_version(
                request_id=request_id,
                idempotency_key=f"{idempotency_key}:v1",
                artifact_id=str(artifact["id"]),
                content_text=content_text,
                preview_text=payload["preview_text"],
                status=status,
                original_filename=original_filename,
                mime_type=mime_type,
                size_bytes=payload["size_bytes"],
                checksum_sha256=payload["checksum_sha256"],
                metadata={"created_with_artifact": True},
            )
            source = uow.artifacts.add_source(
                artifact_version_id=str(version["id"]),
                source_type=source_type,
                source_id=source_id or message_id,
                source_version_id=source_version_id or message_version_id,
                source_snapshot_hash=source_snapshot_hash,
                metadata={"server_validated": True},
            )
            message_link = None
            if message_id and message_version_id:
                message_link = uow.artifacts.link_message(
                    artifact_version_id=str(version["id"]),
                    message_id=message_id,
                    message_version_id=message_version_id,
                    link_type=message_link_type,
                    metadata={"server_validated": True},
                )
            context_link = None
            if context_build_record_id:
                context_link = uow.artifacts.link_context(
                    artifact_version_id=str(version["id"]),
                    context_build_record_id=context_build_record_id,
                    link_type=context_link_type,
                    metadata={"server_validated": True},
                )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="artifact.create",
                actor_type="user",
                target_type="conversation_artifacts",
                target_id=str(artifact["id"]),
                risk_level="green",
                after={
                    "conversation_id": conversation_id,
                    "artifact_type": artifact_type,
                    "display_name": display_name,
                    "version_id": version["id"],
                    "version_number": version["version_number"],
                    "version_status": status,
                    "size_bytes": payload["size_bytes"],
                    "checksum_sha256": payload["checksum_sha256"],
                    "source_id": source["id"],
                    "message_link_id": message_link["id"] if message_link else None,
                    "context_link_id": context_link["id"] if context_link else None,
                    "content_logged": False,
                },
                request_id=request_id,
            )
            result = self._artifact_detail_from_uow(uow, str(artifact["id"]))
            uow.commit()
        return result

    def add_version(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        artifact_id: str,
        content_text: str,
        preview_text: str | None = None,
        status: str = "complete",
        original_filename: str = "",
        mime_type: str = "text/plain",
        checksum_sha256: str | None = None,
        source_type: str = "message",
        source_id: str | None = None,
        source_version_id: str | None = None,
        source_snapshot_hash: str = "",
        message_id: str | None = None,
        message_version_id: str | None = None,
        message_link_type: str = "generated",
        context_build_record_id: str | None = None,
        context_link_type: str = "generated",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._validate_common(
            idempotency_key=idempotency_key,
            display_name="existing",
            artifact_type="other",
            origin_type="system",
            status=status,
            original_filename=original_filename,
            mime_type=mime_type,
            source_type=source_type,
            message_link_type=message_link_type,
            context_link_type=context_link_type,
        )
        payload = self._content_payload(content_text, preview_text, checksum_sha256)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            assert uow.logs is not None
            existing = uow.artifacts.get_version_by_idempotency_key(idempotency_key)
            if existing is not None:
                if str(existing["artifact_id"]) != artifact_id:
                    raise AppError("PTA-ARTIFACT-4092", "Idempotency key belongs to another Artifact.", 409)
                artifact = uow.artifacts.require_artifact(artifact_id)
                result = {
                    "artifact": self._artifact_public(artifact),
                    "version": self._version_summary(existing),
                }
                uow.commit()
                return result
            artifact = uow.artifacts.get_artifact(artifact_id)
            if artifact is None or artifact.get("lifecycle_status") == "purged":
                raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
            conversation_id = str(artifact["conversation_id"])
            self._validate_message_link(
                uow,
                conversation_id=conversation_id,
                message_id=message_id,
                message_version_id=message_version_id,
            )
            self._validate_context_link(
                uow,
                conversation_id=conversation_id,
                context_build_record_id=context_build_record_id,
            )
            version = uow.artifacts.add_version(
                request_id=request_id,
                idempotency_key=idempotency_key,
                artifact_id=artifact_id,
                content_text=content_text,
                preview_text=payload["preview_text"],
                status=status,
                original_filename=original_filename,
                mime_type=mime_type,
                size_bytes=payload["size_bytes"],
                checksum_sha256=payload["checksum_sha256"],
                metadata=metadata,
            )
            uow.artifacts.add_source(
                artifact_version_id=str(version["id"]),
                source_type=source_type,
                source_id=source_id or message_id,
                source_version_id=source_version_id or message_version_id,
                source_snapshot_hash=source_snapshot_hash,
                metadata={"server_validated": True},
            )
            if message_id and message_version_id:
                uow.artifacts.link_message(
                    artifact_version_id=str(version["id"]),
                    message_id=message_id,
                    message_version_id=message_version_id,
                    link_type=message_link_type,
                    metadata={"server_validated": True},
                )
            if context_build_record_id:
                uow.artifacts.link_context(
                    artifact_version_id=str(version["id"]),
                    context_build_record_id=context_build_record_id,
                    link_type=context_link_type,
                    metadata={"server_validated": True},
                )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="artifact.version.create",
                actor_type="user",
                target_type="artifact_versions",
                target_id=str(version["id"]),
                risk_level="green",
                after={
                    "artifact_id": artifact_id,
                    "version_number": version["version_number"],
                    "status": status,
                    "size_bytes": payload["size_bytes"],
                    "checksum_sha256": payload["checksum_sha256"],
                    "content_logged": False,
                },
                request_id=request_id,
            )
            result = {
                "artifact": self._artifact_public(uow.artifacts.require_artifact(artifact_id)),
                "version": self._version_summary(version),
            }
            uow.commit()
        return result

    def list_archive(
        self,
        *,
        conversation_id: str,
        artifact_type: str | None = None,
        version_status: str | None = None,
        include_purged: bool = False,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        self._validate_filters(artifact_type, version_status)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            assert uow.conversations is not None
            conversation = uow.conversations.get_conversation(conversation_id)
            if conversation is None or conversation.get("status") == "deleted_soft":
                raise AppError("PTA-ARTIFACT-0404", "Conversation not found.", 404)
            items = uow.artifacts.list_artifacts(
                conversation_id=conversation_id,
                artifact_type=artifact_type,
                version_status=version_status,
                include_purged=include_purged,
                limit=limit,
                offset=offset,
            )
            uow.commit()
        public_items = [self._artifact_list_item(item) for item in items]
        total_size = sum(int(item.get("active_size_bytes") or 0) for item in items)
        return {
            "conversation_id": conversation_id,
            "summary": {
                "artifact_count": len(public_items),
                "total_size_bytes": total_size,
                "types": dict(Counter(item["artifact_type"] for item in public_items)),
                "statuses": dict(Counter(str(item.get("active_version_status") or "none") for item in public_items)),
                "purge_available": False,
            },
            "artifacts": public_items,
        }

    def get_artifact(self, artifact_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            artifact = uow.artifacts.get_artifact(artifact_id)
            if artifact is None or artifact.get("lifecycle_status") == "purged":
                raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
            result = self._artifact_detail_from_uow(uow, artifact_id)
            uow.commit()
        return result

    def list_versions(self, artifact_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            artifact = uow.artifacts.get_artifact(artifact_id)
            if artifact is None or artifact.get("lifecycle_status") == "purged":
                raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
            versions = uow.artifacts.list_versions(artifact_id)
            uow.commit()
        return {
            "artifact": self._artifact_public(artifact),
            "versions": [self._version_summary(version) for version in versions],
        }

    def preview(self, artifact_id: str, *, version_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            artifact = uow.artifacts.get_artifact(artifact_id)
            if artifact is None or artifact.get("lifecycle_status") == "purged":
                raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
            resolved_version_id = version_id or artifact.get("active_version_id")
            version = uow.artifacts.get_version(str(resolved_version_id)) if resolved_version_id else None
            if version is None or str(version["artifact_id"]) != artifact_id:
                raise AppError("PTA-ARTIFACT-VERSION-0404", "Artifact version not found.", 404)
            uow.commit()
        return {
            "artifact": self._artifact_public(artifact),
            "version": self._version_summary(version),
            "preview_text": str(version["preview_text"]),
            "preview_truncated": len(str(version["content_text"])) > len(str(version["preview_text"])),
            "download_available": bool(version.get("file_id")),
            "storage_ref_exposed": False,
        }

    def copy_content(self, artifact_id: str, *, version_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            artifact = uow.artifacts.get_artifact(artifact_id)
            if artifact is None or artifact.get("lifecycle_status") == "purged":
                raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
            resolved_version_id = version_id or artifact.get("active_version_id")
            version = uow.artifacts.get_version(str(resolved_version_id)) if resolved_version_id else None
            if version is None or str(version["artifact_id"]) != artifact_id:
                raise AppError("PTA-ARTIFACT-VERSION-0404", "Artifact version not found.", 404)
            uow.commit()
        return {
            "artifact_id": artifact_id,
            "version_id": version["id"],
            "content_text": version["content_text"],
            "checksum_sha256": version["checksum_sha256"],
        }

    def source_messages(self, artifact_id: str, *, version_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            artifact = uow.artifacts.get_artifact(artifact_id)
            if artifact is None or artifact.get("lifecycle_status") == "purged":
                raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
            resolved_version_id = version_id or artifact.get("active_version_id")
            version = uow.artifacts.get_version(str(resolved_version_id)) if resolved_version_id else None
            if version is None or str(version["artifact_id"]) != artifact_id:
                raise AppError("PTA-ARTIFACT-VERSION-0404", "Artifact version not found.", 404)
            links = uow.artifacts.list_message_links(str(version["id"]))
            uow.commit()
        return {
            "artifact_id": artifact_id,
            "version_id": version["id"],
            "message_links": links,
        }

    def copy_to_conversation(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        artifact_id: str,
        target_conversation_id: str,
        version_id: str | None = None,
        display_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not idempotency_key.strip() or len(idempotency_key) > 200:
            raise AppError("PTA-ARTIFACT-1000", "A valid idempotency key is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            assert uow.conversations is not None
            assert uow.logs is not None
            existing = uow.artifacts.get_artifact_by_idempotency_key(idempotency_key)
            if existing is not None:
                if str(existing["conversation_id"]) != target_conversation_id:
                    raise AppError("PTA-ARTIFACT-4091", "Idempotency key belongs to another conversation.", 409)
                result = self._artifact_detail_from_uow(uow, str(existing["id"]))
                uow.commit()
                return result

            source_artifact = uow.artifacts.get_artifact(artifact_id)
            if source_artifact is None or source_artifact.get("lifecycle_status") == "purged":
                raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
            resolved_version_id = version_id or source_artifact.get("active_version_id")
            source_version = uow.artifacts.get_version(str(resolved_version_id)) if resolved_version_id else None
            if source_version is None or str(source_version["artifact_id"]) != artifact_id:
                raise AppError("PTA-ARTIFACT-VERSION-0404", "Artifact version not found.", 404)
            target_conversation = uow.conversations.get_conversation(target_conversation_id)
            if target_conversation is None or target_conversation.get("status") == "deleted_soft":
                raise AppError("PTA-ARTIFACT-0404", "Conversation not found.", 404)

            copied = uow.artifacts.create_artifact(
                request_id=request_id,
                idempotency_key=idempotency_key,
                conversation_id=target_conversation_id,
                space_id=str(target_conversation["space_id"]),
                project_id=None,
                artifact_type=str(source_artifact["artifact_type"]),
                display_name=(display_name or str(source_artifact["display_name"]))[:255],
                origin_type="user",
                created_by_model_instance_id=None,
                metadata={
                    **(metadata or {}),
                    "independent_copy": True,
                    "copied_from_artifact_id": artifact_id,
                    "copied_from_version_id": str(source_version["id"]),
                },
            )
            copied_version = uow.artifacts.add_version(
                request_id=request_id,
                idempotency_key=f"{idempotency_key}:v1",
                artifact_id=str(copied["id"]),
                content_text=str(source_version["content_text"]),
                preview_text=str(source_version["preview_text"]),
                status=str(source_version["status"]),
                original_filename=str(source_version["original_filename"]),
                mime_type=str(source_version["mime_type"]),
                size_bytes=int(source_version["size_bytes"]),
                checksum_sha256=str(source_version["checksum_sha256"]),
                metadata={"copied_snapshot": True},
            )
            uow.artifacts.add_source(
                artifact_version_id=str(copied_version["id"]),
                source_type="copied_artifact",
                source_id=artifact_id,
                source_version_id=str(source_version["id"]),
                source_snapshot_hash=str(source_version["checksum_sha256"]),
                metadata={"independent_lifecycle": True},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="artifact.copy_to_conversation",
                actor_type="user",
                target_type="conversation_artifacts",
                target_id=str(copied["id"]),
                risk_level="green",
                after={
                    "source_artifact_id": artifact_id,
                    "source_version_id": source_version["id"],
                    "target_conversation_id": target_conversation_id,
                    "copied_artifact_id": copied["id"],
                    "checksum_sha256": source_version["checksum_sha256"],
                    "content_logged": False,
                    "independent_lifecycle": True,
                },
                request_id=request_id,
            )
            result = self._artifact_detail_from_uow(uow, str(copied["id"]))
            uow.commit()
        return result

    def _artifact_detail_from_uow(self, uow: SQLiteUnitOfWork, artifact_id: str) -> dict[str, Any]:
        assert uow.artifacts is not None
        artifact = uow.artifacts.require_artifact(artifact_id)
        versions = uow.artifacts.list_versions(artifact_id)
        active = next((item for item in versions if item["id"] == artifact.get("active_version_id")), None)
        sources = uow.artifacts.list_sources(str(active["id"])) if active else []
        message_links = uow.artifacts.list_message_links(str(active["id"])) if active else []
        context_links = uow.artifacts.list_context_links(str(active["id"])) if active else []
        retention = uow.artifacts.get_retention(artifact_id)
        return {
            "artifact": self._artifact_public(artifact),
            "active_version": self._version_summary(active) if active else None,
            "version_count": len(versions),
            "sources": sources,
            "message_links": [self._message_link_summary(link) for link in message_links],
            "context_links": context_links,
            "retention": retention,
        }

    @staticmethod
    def _artifact_public(artifact: dict[str, Any]) -> dict[str, Any]:
        return {
            key: value
            for key, value in artifact.items()
            if key not in {"request_id", "idempotency_key"}
        }

    @staticmethod
    def _artifact_list_item(item: dict[str, Any]) -> dict[str, Any]:
        return {
            key: value
            for key, value in item.items()
            if key not in {"request_id", "idempotency_key"}
        }

    @staticmethod
    def _version_summary(version: dict[str, Any] | None) -> dict[str, Any] | None:
        if version is None:
            return None
        return {
            key: value
            for key, value in version.items()
            if key not in {"content_text", "preview_text", "request_id", "idempotency_key"}
        }

    @staticmethod
    def _message_link_summary(link: dict[str, Any]) -> dict[str, Any]:
        return {
            key: value
            for key, value in link.items()
            if key != "message_content"
        }

    def _validate_common(
        self,
        *,
        idempotency_key: str,
        display_name: str,
        artifact_type: str,
        origin_type: str,
        status: str,
        original_filename: str,
        mime_type: str,
        source_type: str,
        message_link_type: str,
        context_link_type: str,
    ) -> None:
        if not idempotency_key.strip() or len(idempotency_key) > 200:
            raise AppError("PTA-ARTIFACT-1000", "A valid idempotency key is required.", 400)
        if not display_name.strip() or len(display_name) > 255:
            raise AppError("PTA-ARTIFACT-1001", "Artifact display name is invalid.", 400)
        if artifact_type not in ARTIFACT_TYPES:
            raise AppError("PTA-ARTIFACT-1002", "Artifact type is not allowed.", 400)
        if origin_type not in ORIGIN_TYPES:
            raise AppError("PTA-ARTIFACT-1003", "Artifact origin is invalid.", 400)
        if status not in VERSION_STATUSES:
            raise AppError("PTA-ARTIFACT-1004", "Artifact version status is invalid.", 400)
        if source_type not in SOURCE_TYPES:
            raise AppError("PTA-ARTIFACT-1005", "Artifact source type is not allowed.", 400)
        if message_link_type not in MESSAGE_LINK_TYPES:
            raise AppError("PTA-ARTIFACT-1006", "Artifact message link type is invalid.", 400)
        if context_link_type not in CONTEXT_LINK_TYPES:
            raise AppError("PTA-ARTIFACT-1007", "Artifact context link type is invalid.", 400)
        if len(original_filename) > 255 or len(mime_type) > 255:
            raise AppError("PTA-ARTIFACT-1008", "Artifact filename or MIME type is too long.", 400)

    @staticmethod
    def _content_payload(content_text: str, preview_text: str | None, checksum_sha256: str | None) -> dict[str, Any]:
        encoded = content_text.encode("utf-8")
        if len(encoded) > MAX_TEXT_BYTES:
            raise AppError("PTA-ARTIFACT-1009", "Artifact text content exceeds the current safe limit.", 413)
        checksum = hashlib.sha256(encoded).hexdigest()
        if checksum_sha256 and checksum_sha256.lower() != checksum:
            raise AppError("PTA-ARTIFACT-1010", "Artifact checksum does not match its content.", 409)
        resolved_preview = content_text[:MAX_PREVIEW_CHARS] if preview_text is None else preview_text[:MAX_PREVIEW_CHARS]
        return {
            "size_bytes": len(encoded),
            "checksum_sha256": checksum,
            "preview_text": resolved_preview,
        }

    @staticmethod
    def _validate_filters(artifact_type: str | None, version_status: str | None) -> None:
        if artifact_type is not None and artifact_type not in ARTIFACT_TYPES:
            raise AppError("PTA-ARTIFACT-1002", "Artifact type is not allowed.", 400)
        if version_status is not None and version_status not in VERSION_STATUSES:
            raise AppError("PTA-ARTIFACT-1004", "Artifact version status is invalid.", 400)

    @staticmethod
    def _validate_project_link(uow: SQLiteUnitOfWork, *, conversation_id: str, project_id: str | None) -> None:
        if project_id is None:
            return
        assert uow.projects is not None
        assert uow.project_conversation_links is not None
        project = uow.projects.get(project_id)
        link = uow.project_conversation_links.get_by_conversation(conversation_id)
        if project is None or project.get("status") != "active" or link is None or str(link["project_id"]) != project_id:
            raise AppError("PTA-ARTIFACT-PROJECT-0403", "Project is not linked to this conversation.", 403)

    @staticmethod
    def _validate_model_origin(
        uow: SQLiteUnitOfWork,
        *,
        origin_type: str,
        created_by_model_instance_id: str | None,
    ) -> None:
        if origin_type == "model" and created_by_model_instance_id is None:
            raise AppError("PTA-ARTIFACT-MODEL-1000", "Model artifacts require a model instance.", 400)
        if created_by_model_instance_id is not None:
            assert uow.model_instances is not None
            if uow.model_instances.get(created_by_model_instance_id) is None:
                raise AppError("PTA-ARTIFACT-MODEL-0404", "Model instance not found.", 404)

    @staticmethod
    def _validate_message_link(
        uow: SQLiteUnitOfWork,
        *,
        conversation_id: str,
        message_id: str | None,
        message_version_id: str | None,
    ) -> None:
        if (message_id is None) != (message_version_id is None):
            raise AppError("PTA-ARTIFACT-MESSAGE-1000", "Message and message version must be supplied together.", 400)
        if message_id is None:
            return
        assert uow.conversations is not None
        message = uow.conversations.get_message(message_id)
        version = uow.conversations.get_version(str(message_version_id))
        if (
            message is None
            or version is None
            or str(message["conversation_id"]) != conversation_id
            or str(version["message_id"]) != message_id
        ):
            raise AppError("PTA-ARTIFACT-MESSAGE-0403", "Message source is outside this conversation.", 403)

    @staticmethod
    def _validate_context_link(
        uow: SQLiteUnitOfWork,
        *,
        conversation_id: str,
        context_build_record_id: str | None,
    ) -> None:
        if context_build_record_id is None:
            return
        assert uow.context_builds is not None
        record = uow.context_builds.get_record(context_build_record_id)
        if record is None or str(record["conversation_id"]) != conversation_id:
            raise AppError("PTA-ARTIFACT-CTX-0403", "CTX source is outside this conversation.", 403)


class RetentionReviewService:
    """Prepare and acknowledge reviews. This service never purges data."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def prepare(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        conversation_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not idempotency_key.strip() or len(idempotency_key) > 200:
            raise AppError("PTA-RETENTION-1000", "A valid idempotency key is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.retention_reviews is not None
            assert uow.artifacts is not None
            assert uow.conversations is not None
            assert uow.logs is not None
            existing = uow.retention_reviews.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                if str(existing["conversation_id"]) != conversation_id:
                    raise AppError("PTA-RETENTION-4091", "Idempotency key belongs to another conversation.", 409)
                uow.commit()
                return {"retention_review": existing, "purge_executed": False}
            conversation = uow.conversations.get_conversation(conversation_id)
            if conversation is None or conversation.get("status") == "deleted_soft":
                raise AppError("PTA-RETENTION-0404", "Conversation not found.", 404)
            artifacts = uow.artifacts.list_artifacts(
                conversation_id=conversation_id,
                include_purged=True,
                limit=500,
            )
            snapshot = {
                "conversation_id": conversation_id,
                "conversation_title": conversation.get("title") or "",
                "artifacts": [
                    {
                        "artifact_id": item["id"],
                        "display_name": item["display_name"],
                        "artifact_type": item["artifact_type"],
                        "lifecycle_status": item["lifecycle_status"],
                        "active_version_id": item.get("active_version_id"),
                        "active_version_number": item.get("active_version_number"),
                        "active_version_status": item.get("active_version_status"),
                        "size_bytes": int(item.get("active_size_bytes") or 0),
                        "checksum_sha256": item.get("active_checksum_sha256") or "",
                    }
                    for item in artifacts
                ],
                "purge_executed": False,
                "user_confirmation_required_before_future_purge": True,
            }
            snapshot_hash = hashlib.sha256(to_json_text(snapshot).encode("utf-8")).hexdigest()
            review = uow.retention_reviews.create(
                request_id=request_id,
                idempotency_key=idempotency_key,
                conversation_id=conversation_id,
                artifact_count=len(artifacts),
                total_size_bytes=sum(int(item.get("active_size_bytes") or 0) for item in artifacts),
                review_snapshot=snapshot,
                review_snapshot_hash=snapshot_hash,
                metadata=metadata,
            )
            uow.logs.insert(
                log_type="retention_log",
                action_type="retention.review.prepare",
                actor_type="user",
                target_type="retention_review_jobs",
                target_id=str(review["id"]),
                risk_level="green",
                after={
                    "conversation_id": conversation_id,
                    "artifact_count": review["artifact_count"],
                    "total_size_bytes": review["total_size_bytes"],
                    "review_snapshot_hash": snapshot_hash,
                    "purge_executed": False,
                },
                request_id=request_id,
            )
            uow.commit()
        return {"retention_review": review, "purge_executed": False}

    def get(self, review_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.retention_reviews is not None
            review = uow.retention_reviews.get(review_id)
            if review is None:
                raise AppError("PTA-RETENTION-0404", "Retention review not found.", 404)
            uow.commit()
        return {"retention_review": review, "purge_executed": False}

    def list_for_conversation(self, conversation_id: str, *, limit: int = 50) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.retention_reviews is not None
            reviews = uow.retention_reviews.list_for_conversation(conversation_id, limit=limit)
            uow.commit()
        return {"conversation_id": conversation_id, "retention_reviews": reviews, "purge_executed": False}

    def mark_reviewed(self, *, review_id: str, request_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.retention_reviews is not None
            assert uow.logs is not None
            review = uow.retention_reviews.get(review_id)
            if review is None:
                raise AppError("PTA-RETENTION-0404", "Retention review not found.", 404)
            updated = uow.retention_reviews.mark_reviewed(review_id)
            uow.logs.insert(
                log_type="retention_log",
                action_type="retention.review.acknowledge",
                actor_type="user",
                target_type="retention_review_jobs",
                target_id=review_id,
                risk_level="green",
                after={"status": updated["status"], "purge_executed": False},
                request_id=request_id,
            )
            uow.commit()
        return {"retention_review": updated, "purge_executed": False}


class RetentionPurgeService:
    """Explicit, frozen-snapshot Artifact purge. Chat messages and CTX are not purged in this phase."""

    CONFIRMATION_TEXT = "PURGE"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @staticmethod
    def _snapshot_from_uow(uow: SQLiteUnitOfWork, conversation_id: str) -> dict[str, Any]:
        assert uow.artifacts is not None
        assert uow.conversations is not None
        conversation = uow.conversations.get_conversation(conversation_id)
        if conversation is None or conversation.get("status") == "deleted_soft":
            raise AppError("PTA-RETENTION-0404", "Conversation not found.", 404)
        artifacts = uow.artifacts.list_artifacts(
            conversation_id=conversation_id, include_purged=True, limit=500
        )
        return {
            "conversation_id": conversation_id,
            "conversation_title": conversation.get("title") or "",
            "artifacts": [
                {
                    "artifact_id": item["id"],
                    "display_name": item["display_name"],
                    "artifact_type": item["artifact_type"],
                    "lifecycle_status": item["lifecycle_status"],
                    "active_version_id": item.get("active_version_id"),
                    "active_version_number": item.get("active_version_number"),
                    "active_version_status": item.get("active_version_status"),
                    "size_bytes": int(item.get("active_size_bytes") or 0),
                    "checksum_sha256": item.get("active_checksum_sha256") or "",
                }
                for item in artifacts
            ],
            "purge_executed": False,
            "user_confirmation_required_before_future_purge": True,
        }

    @staticmethod
    def _snapshot_hash(snapshot: dict[str, Any]) -> str:
        return hashlib.sha256(to_json_text(snapshot).encode("utf-8")).hexdigest()

    def prepare(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        review_id: str,
        expected_snapshot_hash: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not idempotency_key.strip() or len(idempotency_key) > 200:
            raise AppError("PTA-PURGE-1000", "A valid idempotency key is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.retention_reviews is not None
            assert uow.purge_transactions is not None
            assert uow.logs is not None
            existing = uow.purge_transactions.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                if str(existing["retention_review_job_id"]) != review_id:
                    raise AppError("PTA-PURGE-4091", "Idempotency key belongs to another retention review.", 409)
                result = {
                    "purge_transaction": existing,
                    "items": uow.purge_transactions.list_items(str(existing["id"])),
                    "purge_executed": existing["status"] == "completed",
                }
                uow.commit()
                return result
            review = uow.retention_reviews.get(review_id)
            if review is None:
                raise AppError("PTA-RETENTION-0404", "Retention review not found.", 404)
            if review["status"] != "reviewed":
                raise AppError("PTA-PURGE-4092", "Retention review must be acknowledged before purge preparation.", 409)
            if expected_snapshot_hash != str(review["review_snapshot_hash"]):
                raise AppError("PTA-PURGE-4093", "Retention review snapshot confirmation does not match.", 409)
            current_snapshot = self._snapshot_from_uow(uow, str(review["conversation_id"]))
            current_hash = self._snapshot_hash(current_snapshot)
            if current_hash != str(review["review_snapshot_hash"]):
                raise AppError("PTA-PURGE-4094", "Retention review is stale; prepare a new review.", 409)
            candidates = [
                item for item in review["review_snapshot"].get("artifacts", [])
                if item.get("lifecycle_status") != "purged"
            ]
            transaction = uow.purge_transactions.create(
                request_id=request_id,
                idempotency_key=idempotency_key,
                retention_review_job_id=review_id,
                conversation_id=str(review["conversation_id"]),
                review_snapshot_hash=str(review["review_snapshot_hash"]),
                artifact_count=len(candidates),
                total_size_bytes=sum(int(item.get("size_bytes") or 0) for item in candidates),
                metadata={**(metadata or {}), "purge_scope": "artifact_content_only"},
            )
            items = []
            for candidate in candidates:
                before_hash = str(candidate.get("checksum_sha256") or "")
                items.append(
                    uow.purge_transactions.add_item(
                        purge_transaction_id=str(transaction["id"]),
                        item_type="artifact",
                        item_id=str(candidate["artifact_id"]),
                        action="redact_content",
                        before_hash=before_hash,
                        metadata={
                            "display_name": candidate.get("display_name") or "",
                            "artifact_type": candidate.get("artifact_type") or "other",
                            "active_version_id": candidate.get("active_version_id"),
                        },
                    )
                )
            uow.retention_reviews.mark_purge_pending(review_id)
            uow.logs.insert(
                log_type="retention_log",
                action_type="retention.purge.prepare",
                actor_type="user",
                target_type="purge_transactions",
                target_id=str(transaction["id"]),
                risk_level="yellow",
                after={
                    "review_id": review_id,
                    "conversation_id": review["conversation_id"],
                    "artifact_count": len(candidates),
                    "total_size_bytes": transaction["total_size_bytes"],
                    "review_snapshot_hash": review["review_snapshot_hash"],
                    "content_logged": False,
                    "purge_executed": False,
                },
                request_id=request_id,
            )
            result = {"purge_transaction": transaction, "items": items, "purge_executed": False}
            uow.commit()
        return result

    def get(self, transaction_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.purge_transactions is not None
            transaction = uow.purge_transactions.get(transaction_id)
            if transaction is None:
                raise AppError("PTA-PURGE-0404", "Purge transaction not found.", 404)
            items = uow.purge_transactions.list_items(transaction_id)
            uow.commit()
        return {
            "purge_transaction": transaction,
            "items": items,
            "purge_executed": transaction["status"] == "completed",
        }

    def execute(
        self,
        *,
        transaction_id: str,
        request_id: str,
        expected_snapshot_hash: str,
        confirmation_text: str,
    ) -> dict[str, Any]:
        if confirmation_text != self.CONFIRMATION_TEXT:
            raise AppError("PTA-PURGE-1001", "Explicit purge confirmation is required.", 400)
        try:
            with SQLiteUnitOfWork(self._settings.database_path) as uow:
                assert uow.purge_transactions is not None
                assert uow.retention_reviews is not None
                assert uow.artifacts is not None
                assert uow.files is not None
                assert uow.logs is not None
                transaction = uow.purge_transactions.get(transaction_id)
                if transaction is None:
                    raise AppError("PTA-PURGE-0404", "Purge transaction not found.", 404)
                if transaction["status"] == "completed":
                    result = {
                        "purge_transaction": transaction,
                        "items": uow.purge_transactions.list_items(transaction_id),
                        "purge_executed": True,
                    }
                    uow.commit()
                    return result
                if transaction["status"] != "prepared":
                    raise AppError("PTA-PURGE-4095", "Purge transaction cannot be executed in its current state.", 409)
                if expected_snapshot_hash != str(transaction["review_snapshot_hash"]):
                    raise AppError("PTA-PURGE-4093", "Retention review snapshot confirmation does not match.", 409)
                review = uow.retention_reviews.get(str(transaction["retention_review_job_id"]))
                if review is None or review["status"] != "purge_pending":
                    raise AppError("PTA-PURGE-4096", "Retention review is not awaiting purge.", 409)
                current_snapshot = self._snapshot_from_uow(uow, str(transaction["conversation_id"]))
                if self._snapshot_hash(current_snapshot) != str(transaction["review_snapshot_hash"]):
                    raise AppError("PTA-PURGE-4094", "Retention review is stale; prepare a new review.", 409)

                items = uow.purge_transactions.list_items(transaction_id)
                purged_artifacts = 0
                purged_versions = 0
                purged_files = 0
                for item in items:
                    if item["status"] == "completed":
                        continue
                    artifact = uow.artifacts.get_artifact(str(item["item_id"]))
                    if artifact is None or str(artifact["conversation_id"]) != str(transaction["conversation_id"]):
                        raise AppError("PTA-PURGE-4097", "Purge item no longer belongs to the reviewed conversation.", 409)
                    if artifact.get("lifecycle_status") == "purged":
                        uow.purge_transactions.complete_item(str(item["id"]), after_hash=hashlib.sha256(b"").hexdigest())
                        continue
                    purge_result = uow.artifacts.purge_artifact_content(str(artifact["id"]))
                    for file_id in purge_result["file_ids"]:
                        if uow.files.active_version_reference_count(file_id) == 0:
                            uow.files.mark_purged(file_id)
                            purged_files += 1
                    uow.purge_transactions.complete_item(
                        str(item["id"]), after_hash=str(purge_result["after_hash"])
                    )
                    purged_artifacts += 1
                    purged_versions += len(purge_result["version_ids"])

                summary = {
                    "conversation_id": transaction["conversation_id"],
                    "artifact_count": purged_artifacts,
                    "artifact_version_count": purged_versions,
                    "file_registry_entries_purged": purged_files,
                    "chat_messages_purged": 0,
                    "context_build_records_purged": 0,
                    "independent_copied_artifacts_preserved": True,
                    "content_logged": False,
                }
                completed = uow.purge_transactions.complete(transaction_id, purge_summary=summary)
                uow.retention_reviews.mark_completed(str(transaction["retention_review_job_id"]))
                uow.logs.insert(
                    log_type="retention_log",
                    action_type="retention.purge.complete",
                    actor_type="user",
                    target_type="purge_transactions",
                    target_id=transaction_id,
                    risk_level="yellow",
                    after={
                        **summary,
                        "review_snapshot_hash": transaction["review_snapshot_hash"],
                    },
                    request_id=request_id,
                )
                result = {
                    "purge_transaction": completed,
                    "items": uow.purge_transactions.list_items(transaction_id),
                    "purge_executed": True,
                }
                uow.commit()
            return result
        except AppError:
            raise
        except Exception as exc:
            with SQLiteUnitOfWork(self._settings.database_path) as failure_uow:
                assert failure_uow.purge_transactions is not None
                assert failure_uow.retention_reviews is not None
                assert failure_uow.logs is not None
                transaction = failure_uow.purge_transactions.get(transaction_id)
                if transaction is not None and transaction["status"] != "completed":
                    failed = failure_uow.purge_transactions.fail(transaction_id, error_summary=type(exc).__name__)
                    failure_uow.retention_reviews.mark_failed(str(transaction["retention_review_job_id"]))
                    failure_uow.logs.insert(
                        log_type="retention_log",
                        action_type="retention.purge.failed",
                        actor_type="system",
                        target_type="purge_transactions",
                        target_id=transaction_id,
                        risk_level="yellow",
                        after={
                            "status": failed["status"],
                            "error_type": type(exc).__name__,
                            "partial_commit": False,
                            "content_logged": False,
                        },
                        request_id=request_id,
                    )
                failure_uow.commit()
            raise AppError("PTA-PURGE-0500", "Artifact purge failed and no partial changes were committed.", 500) from exc
