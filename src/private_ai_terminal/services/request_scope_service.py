"""Resolve a user-selected Space into a server-owned permission scope."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError

_SCOPEABLE_OBJECT_TYPES = {
    "cabinet",
    "object",
    "document",
    "character",
    "world",
    "task_group",
}


class RequestScopeService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def resolve_space_scope(self, space_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            space = uow.spaces.get(space_id)
            if space is None or space["is_archived"]:
                raise AppError("PTA-AUTH-SCOPE-0404", "Requested Space is unavailable.", 404)
            if space["space_type"] == "root":
                uow.commit()
                return {
                    "scope_type": "root_chat",
                    "active_space_id": "space-root",
                    "owning_room_id": None,
                }
            if space["space_type"] == "app_room":
                uow.commit()
                return {
                    "scope_type": "room",
                    "active_space_id": str(space["id"]),
                    "owning_room_id": str(space["id"]),
                }
            owning_room = self._find_owning_room(uow, space)
            if owning_room is None:
                raise AppError(
                    "PTA-AUTH-SCOPE-0403",
                    "System and Core AI administration Spaces cannot become a Room caller scope.",
                    403,
                )
            if space["space_type"] == "html_project":
                scope_type = "project"
            elif space["space_type"] in _SCOPEABLE_OBJECT_TYPES:
                scope_type = "object"
            else:
                raise AppError("PTA-AUTH-SCOPE-0403", "Requested Space type is not a caller scope.", 403)
            uow.commit()
        return {
            "scope_type": scope_type,
            "active_space_id": str(space["id"]),
            "owning_room_id": str(owning_room["id"]),
        }

    def visible_space_ids(self, context) -> set[str] | None:
        """Return the caller-visible Space IDs, or ``None`` for Root Chat."""
        if context.is_root_scope:
            return None
        boundary_id = self._scope_boundary_id(context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            boundary = uow.spaces.get(boundary_id)
            if boundary is None or boundary["is_archived"]:
                raise AppError("PTA-AUTH-SCOPE-0404", "Active caller scope is unavailable.", 404)
            visible = {boundary_id, *uow.spaces.descendant_ids(boundary_id)}
            uow.commit()
        return visible

    def assert_space_access(self, context, space_id: str, *, mutation: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            space = uow.spaces.get(space_id)
            if space is None or space["is_archived"]:
                raise AppError("PTA-SPACE-0404", "Space not found.", 404)
            if not context.is_root_scope:
                boundary_id = self._scope_boundary_id(context)
                allowed = space_id == boundary_id or space_id in uow.spaces.descendant_ids(boundary_id)
                if not allowed:
                    if mutation:
                        raise AppError(
                            "PTA-CHAT-SCOPE-0403",
                            "The requested chat operation is outside the active caller scope.",
                            403,
                            details={"active_scope": context.scope_type},
                        )
                    raise AppError("PTA-CHAT-0404", "Conversation or message not found.", 404)
            uow.commit()
        return space

    def assert_conversation_access(self, context, conversation_id: str, *, mutation: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            conversation = uow.conversations.get_conversation(conversation_id)
            uow.commit()
        if conversation is None or conversation.get("status") == "deleted_soft":
            raise AppError("PTA-CHAT-0404", "Conversation not found.", 404)
        self.assert_space_access(context, str(conversation["space_id"]), mutation=mutation)
        return conversation

    def assert_message_access(self, context, message_id: str, *, mutation: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            message = uow.conversations.get_message(message_id)
            uow.commit()
        if message is None or message.get("status") == "deleted_soft":
            raise AppError("PTA-CHAT-0404", "Message not found.", 404)
        self.assert_conversation_access(context, str(message["conversation_id"]), mutation=mutation)
        return message

    def assert_artifact_access(self, context, artifact_id: str, *, mutation: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.artifacts is not None
            artifact = uow.artifacts.get_artifact(artifact_id)
            uow.commit()
        if artifact is None or artifact.get("lifecycle_status") == "purged":
            raise AppError("PTA-ARTIFACT-0404", "Artifact not found.", 404)
        self.assert_conversation_access(context, str(artifact["conversation_id"]), mutation=mutation)
        return artifact

    def assert_retention_review_access(self, context, review_id: str, *, mutation: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.retention_reviews is not None
            review = uow.retention_reviews.get(review_id)
            uow.commit()
        if review is None:
            raise AppError("PTA-RETENTION-0404", "Retention review not found.", 404)
        self.assert_conversation_access(context, str(review["conversation_id"]), mutation=mutation)
        return review

    def assert_purge_transaction_access(self, context, transaction_id: str, *, mutation: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.purge_transactions is not None
            transaction = uow.purge_transactions.get(transaction_id)
            uow.commit()
        if transaction is None:
            raise AppError("PTA-PURGE-0404", "Purge transaction not found.", 404)
        self.assert_conversation_access(context, str(transaction["conversation_id"]), mutation=mutation)
        return transaction

    @staticmethod
    def _scope_boundary_id(context) -> str:
        if context.scope_type == "room":
            if context.owning_room_id is None:
                raise AppError("PTA-AUTH-SCOPE-0500", "Room caller scope is invalid.", 500)
            return str(context.owning_room_id)
        if context.scope_type in {"project", "object"}:
            return str(context.active_space_id)
        return "space-root"

    @staticmethod
    def _find_owning_room(uow: SQLiteUnitOfWork, space: dict[str, Any]) -> dict[str, Any] | None:
        current = space
        visited: set[str] = set()
        while current.get("parent_id") is not None:
            current_id = str(current["id"])
            if current_id in visited:
                raise AppError("PTA-AUTH-SCOPE-0500", "Space hierarchy is invalid.", 500)
            visited.add(current_id)
            parent = uow.spaces.get(str(current["parent_id"]))
            if parent is None:
                return None
            if parent["space_type"] == "app_room":
                return parent
            current = parent
        return None
