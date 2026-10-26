"""M06 conversation, message version, and branch service."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.request_scope_service import RequestScopeService

ROLE_CREATED_BY = {
    "user": "user",
    "assistant": "assistant",
    "system": "system",
    "tool": "tool",
    "summary": "system",
    "status": "system",
}


class ConversationService:
    """Enforces no-overwrite editing and branch preservation semantics."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings


    def list_conversations(
        self,
        *,
        limit: int = 30,
        status: str = "active",
        request_context: RequestContext | None = None,
    ) -> list[dict[str, Any]]:
        space_ids = None
        if request_context is not None:
            space_ids = RequestScopeService(self._settings).visible_space_ids(request_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            conversations = uow.conversations.list_conversations(limit=limit, status=status, space_ids=space_ids)
            uow.commit()
        return conversations

    def soft_delete_conversation(self, conversation_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            before = self._require_conversation(uow, conversation_id)
            after = uow.conversations.set_conversation_status(conversation_id, status="deleted_soft")
            uow.logs.insert(
                log_type="mutation_log",
                action_type="conversation.delete_soft",
                actor_type="user",
                target_type="conversations",
                target_id=conversation_id,
                risk_level="yellow",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def update_conversation(self, conversation_id: str, *, title: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        if title is not None and not title.strip():
            raise AppError("PTA-CHAT-1004", "Conversation title is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            before = self._require_conversation(uow, conversation_id)
            after = before
            if title is not None:
                after = uow.conversations.update_conversation_title(conversation_id, title=title)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="conversation.update",
                actor_type="user",
                target_type="conversations",
                target_id=conversation_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def get_conversation_view(self, conversation_id: str, branch_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            conversation = self._require_conversation(uow, conversation_id)
            resolved_branch_id = branch_id or str(conversation["active_branch_id"])
            branch = uow.conversations.get_branch(resolved_branch_id)
            if branch is None or branch["conversation_id"] != conversation_id:
                raise AppError("PTA-CHAT-1002", "Branch does not belong to the conversation.", 400)
            messages = self._collect_branch_path_messages(uow, branch)
            messages_on_active_path = []
            for message in messages:
                versions = uow.conversations.list_versions(str(message["id"]))
                active_version = None
                active_version_id = message.get("active_version_id")
                if active_version_id is not None:
                    active_version = uow.conversations.get_version(str(active_version_id))
                if active_version is None and versions:
                    active_version = versions[-1]
                messages_on_active_path.append(
                    {
                        "message": message,
                        "active_version": active_version,
                        "versions": versions,
                        "versions_summary": self._versions_summary(message, versions),
                    }
                )
            branch_tree = self._build_branch_tree(uow.conversations.list_branches(conversation_id))
            uow.commit()
        return {
            "conversation": conversation,
            "active_branch": branch,
            "branch_tree": branch_tree,
            "messages_on_active_path": messages_on_active_path,
            "operation_capabilities": {
                "edit_user_message": True,
                "edit_assistant_message": True,
                "versions": True,
                "regenerate": True,
                "truncate": True,
                "new_from_message": True,
                "ui_direct_database_access": False,
            },
        }

    def create_conversation(
        self,
        *,
        space_id: str,
        title: str = "",
        actor_id: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            conversation = uow.conversations.create_conversation(space_id=space_id, title=title, metadata=metadata)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="conversation.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="conversations",
                target_id=str(conversation["id"]),
                risk_level="green",
                after=conversation,
                request_id=request_id,
            )
            uow.commit()
        return conversation

    def add_message(
        self,
        *,
        conversation_id: str,
        role: str,
        content: str,
        branch_id: str | None = None,
        parent_message_id: str | None = None,
        author_type: str | None = None,
        author_model_instance_id: str | None = None,
        token_count: int | None = None,
        token_status: str = "unknown",
        actor_id: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if role not in ROLE_CREATED_BY:
            raise AppError("PTA-CHAT-1000", "Invalid message role.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            conversation = self._require_conversation(uow, conversation_id)
            resolved_branch_id = branch_id or str(conversation["active_branch_id"])
            if resolved_branch_id is None:
                raise AppError("PTA-CHAT-1001", "Conversation has no active branch.", 400)
            branch = uow.conversations.get_branch(str(resolved_branch_id))
            if branch is None or branch["conversation_id"] != conversation_id:
                raise AppError("PTA-CHAT-1002", "Branch does not belong to the conversation.", 400)
            if parent_message_id is not None:
                parent = self._require_message(uow, parent_message_id)
                if parent["conversation_id"] != conversation_id:
                    raise AppError("PTA-CHAT-1003", "Parent message belongs to a different conversation.", 400)
            message = uow.conversations.create_message_with_version(
                conversation_id=conversation_id,
                branch_id=str(resolved_branch_id),
                parent_message_id=parent_message_id,
                role=role,
                author_type=author_type or self._default_author_type(role),
                author_model_instance_id=author_model_instance_id,
                space_id=str(conversation["space_id"]),
                content=content,
                created_by=ROLE_CREATED_BY[role],
                token_count=token_count,
                token_status=token_status,
                metadata=metadata,
            )
            versions = uow.conversations.list_versions(str(message["id"]))
            uow.logs.insert(
                log_type="mutation_log",
                action_type="message.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="messages",
                target_id=str(message["id"]),
                risk_level="green",
                after={"message": message, "version": versions[0]},
                request_id=request_id,
            )
            uow.commit()
        return {"message": message, "versions": versions}

    def edit_message(
        self,
        *,
        message_id: str,
        content: str,
        edit_reason: str = "",
        expected_active_version_id: str | None = None,
        token_count: int | None = None,
        token_status: str = "unknown",
        actor_id: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            before = self._require_message(uow, message_id)
            if expected_active_version_id is not None and before["active_version_id"] != expected_active_version_id:
                raise AppError("PTA-CHAT-4090", "Message was edited by another operation.", 409)
            is_user_edited_assistant = before["role"] == "assistant"
            version = uow.conversations.create_new_version(
                message_id=message_id,
                content=content,
                created_by="user" if actor_id or is_user_edited_assistant else ROLE_CREATED_BY.get(str(before["role"]), "system"),
                edit_reason=edit_reason,
                token_count=token_count,
                token_status=token_status,
                is_user_edited_assistant_message=is_user_edited_assistant,
                metadata=metadata,
            )
            after = self._require_message(uow, message_id)
            versions = uow.conversations.list_versions(message_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="message.edit",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="messages",
                target_id=message_id,
                risk_level="yellow",
                before=before,
                after={"message": after, "new_version": version},
                request_id=request_id,
            )
            uow.commit()
        return {"message": after, "versions": versions, "new_version": version}

    def regenerate_from_message(
        self,
        *,
        source_message_id: str,
        assistant_content: str,
        branch_title: str = "regenerated",
        actor_id: str | None = None,
        request_id: str | None = None,
        token_count: int | None = None,
        token_status: str = "unknown",
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            source = self._require_message(uow, source_message_id)
            source_active_version = uow.conversations.get_version(str(source["active_version_id"]))
            if source_active_version is None:
                raise AppError("PTA-CHAT-1004", "Source message has no active version.", 400)
            branch = uow.conversations.create_branch(
                conversation_id=str(source["conversation_id"]),
                parent_branch_id=str(source["branch_id"]),
                forked_from_message_id=source_message_id,
                forked_from_version_id=str(source_active_version["id"]),
                branch_title=branch_title,
                metadata={"operation": "regenerate_from_message"},
            )
            assistant_message = uow.conversations.create_message_with_version(
                conversation_id=str(source["conversation_id"]),
                branch_id=str(branch["id"]),
                parent_message_id=source_message_id,
                role="assistant",
                author_type="system",
                author_model_instance_id=None,
                space_id=str(source["space_id"]),
                content=assistant_content,
                created_by="assistant",
                token_count=token_count,
                token_status=token_status,
                metadata={"created_by_operation": "regenerate_from_message"},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="conversation_branch.regenerate",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="conversation_branches",
                target_id=str(branch["id"]),
                risk_level="yellow",
                after={"branch": branch, "assistant_message": assistant_message},
                request_id=request_id,
            )
            uow.commit()
        return {"branch": branch, "assistant_message": assistant_message}

    def create_regeneration_branch(
        self,
        *,
        source_message_id: str,
        branch_title: str = "regenerated",
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        frozen_trigger_version_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a sibling-reply branch without writing caller supplied AI text."""
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            source = self._require_message(uow, source_message_id)
            if str(source["role"]) == "assistant":
                parent_id = source.get("parent_message_id")
                if not parent_id:
                    raise AppError("PTA-CHAT-1011", "Assistant reply has no parent user message.", 409)
                trigger = self._require_message(uow, str(parent_id))
            elif str(source["role"]) == "user":
                trigger = source
            else:
                raise AppError("PTA-CHAT-1012", "Only a user message or assistant reply can be retried.", 400)
            if str(trigger["role"]) != "user":
                raise AppError("PTA-CHAT-1013", "Retry source must resolve to a user message.", 409)
            resolved_version_id = frozen_trigger_version_id or str(trigger["active_version_id"])
            trigger_version = uow.conversations.get_version(str(resolved_version_id))
            if trigger_version is None or str(trigger_version["message_id"]) != str(trigger["id"]):
                raise AppError("PTA-CHAT-1004", "Retry source has no valid frozen version.", 409)
            branch = uow.conversations.create_branch(
                conversation_id=str(trigger["conversation_id"]),
                parent_branch_id=str(source["branch_id"]),
                forked_from_message_id=str(trigger["id"]),
                forked_from_version_id=str(trigger_version["id"]),
                branch_title=branch_title,
                metadata={
                    "operation": "core_ai.retry",
                    "retry_source_message_id": source_message_id,
                    **(metadata or {}),
                },
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="conversation_branch.retry.prepare",
                actor_type="system",
                target_type="conversation_branches",
                target_id=str(branch["id"]),
                risk_level="green",
                after={
                    "branch": branch,
                    "trigger_message_id": trigger["id"],
                    "trigger_version_id": trigger_version["id"],
                    "retry_source_message_id": source_message_id,
                },
                request_id=request_id,
            )
            uow.commit()
        return {
            "branch": branch,
            "trigger_message": trigger,
            "trigger_version": trigger_version,
            "source_message": source,
        }

    def create_branch_from_user_message(
        self,
        *,
        message_id: str,
        branch_title: str,
        operation: str,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            message = self._require_message(uow, message_id)
            if str(message["role"]) != "user":
                raise AppError("PTA-CHAT-1014", "This operation requires a user message.", 400)
            active_version = uow.conversations.get_version(str(message["active_version_id"]))
            if active_version is None:
                raise AppError("PTA-CHAT-1004", "Message has no active version.", 409)
            branch = uow.conversations.create_branch(
                conversation_id=str(message["conversation_id"]),
                parent_branch_id=str(message["branch_id"]),
                forked_from_message_id=str(message["id"]),
                forked_from_version_id=str(active_version["id"]),
                branch_title=branch_title,
                metadata={"operation": operation, **(metadata or {})},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type=f"conversation_branch.{operation}",
                actor_type="system",
                target_type="conversation_branches",
                target_id=str(branch["id"]),
                risk_level="green",
                after={"branch": branch, "message_id": message_id, "version_id": active_version["id"]},
                request_id=request_id,
            )
            uow.commit()
        return {"branch": branch, "trigger_message": message, "trigger_version": active_version}

    def new_conversation_from_message(
        self,
        *,
        conversation_id: str,
        message_id: str,
        title: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Copy the selected active path into a new conversation without model execution."""
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            source_conversation = self._require_conversation(uow, conversation_id)
            source_message = self._require_message(uow, message_id)
            if str(source_message["conversation_id"]) != conversation_id:
                raise AppError("PTA-CHAT-1003", "Message belongs to a different conversation.", 400)
            source_branch = uow.conversations.get_branch(str(source_message["branch_id"]))
            if source_branch is None:
                raise AppError("PTA-CHAT-1002", "Source branch is unavailable.", 404)
            path = self._collect_branch_path_messages(uow, source_branch)
            selected: list[dict[str, Any]] = []
            for item in path:
                selected.append(item)
                if str(item["id"]) == message_id:
                    break
            if not selected or str(selected[-1]["id"]) != message_id:
                raise AppError("PTA-CHAT-1015", "Message is not on the selected branch path.", 409)
            created = uow.conversations.create_conversation(
                space_id=str(source_conversation["space_id"]),
                title=(title if title is not None else f"{source_conversation['title']} copy").strip(),
                metadata={
                    "created_by_operation": "new_conversation_from_message",
                    "source_conversation_id": conversation_id,
                    "source_message_id": message_id,
                    **(metadata or {}),
                },
            )
            parent_id: str | None = None
            copied: list[dict[str, Any]] = []
            for item in selected:
                version = uow.conversations.get_version(str(item["active_version_id"]))
                if version is None:
                    continue
                copied_message = uow.conversations.create_message_with_version(
                    conversation_id=str(created["id"]),
                    branch_id=str(created["active_branch_id"]),
                    parent_message_id=parent_id,
                    role=str(item["role"]),
                    author_type=str(item["author_type"]),
                    author_model_instance_id=item.get("author_model_instance_id"),
                    space_id=str(created["space_id"]),
                    content=str(version["content"]),
                    created_by="user" if str(item["role"]) == "user" else "assistant" if str(item["role"]) == "assistant" else "system",
                    token_count=version.get("token_count"),
                    token_status=str(version.get("token_status") or "unknown"),
                    metadata={
                        "created_by_operation": "new_conversation_from_message",
                        "source_message_id": item["id"],
                        "source_message_version_id": version["id"],
                    },
                )
                parent_id = str(copied_message["id"])
                copied.append(copied_message)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="conversation.copy_from_message",
                actor_type="system",
                target_type="conversations",
                target_id=str(created["id"]),
                risk_level="green",
                after={"source_conversation_id": conversation_id, "source_message_id": message_id, "copied_count": len(copied)},
                request_id=request_id,
            )
            uow.commit()
        return {"conversation": created, "copied_messages": copied}

    def truncate_from_message(
        self,
        *,
        message_id: str,
        actor_id: str | None = None,
        request_id: str | None = None,
        expected_conversation_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.logs is not None
            message = self._require_message(uow, message_id)
            if expected_conversation_id is not None and str(message["conversation_id"]) != expected_conversation_id:
                raise AppError("PTA-CHAT-1003", "Message belongs to a different conversation.", 400)
            conversation = uow.conversations.set_conversation_context_start(str(message["conversation_id"]), message_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="conversation.truncate_from_message",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="conversations",
                target_id=str(conversation["id"]),
                risk_level="yellow",
                after={"conversation": conversation, "context_start_message_id": message_id},
                request_id=request_id,
            )
            uow.commit()
        return conversation

    def get_current_branch_path(self, conversation_id: str, branch_id: str | None = None) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            conversation = self._require_conversation(uow, conversation_id)
            resolved_branch_id = branch_id or str(conversation["active_branch_id"])
            branch = uow.conversations.get_branch(resolved_branch_id)
            if branch is None:
                raise AppError("PTA-CHAT-1002", "Branch does not belong to the conversation.", 400)
            messages = self._collect_branch_path_messages(uow, branch)
            enriched = [{**message, "versions": uow.conversations.list_versions(str(message["id"]))} for message in messages]
            uow.commit()
        return {"conversation": conversation, "branch": branch, "messages": enriched}

    def get_history_tree(self, conversation_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            conversation = self._require_conversation(uow, conversation_id)
            branches = uow.conversations.list_branches(conversation_id)
            messages = uow.conversations.list_all_messages(conversation_id)
            enriched = [{**message, "versions": uow.conversations.list_versions(str(message["id"]))} for message in messages]
            uow.commit()
        return {"conversation": conversation, "branches": branches, "messages": enriched}

    def _collect_branch_path_messages(self, uow: SQLiteUnitOfWork, branch: dict[str, Any]) -> list[dict[str, Any]]:
        assert uow.conversations is not None
        parent_branch_id = branch.get("parent_branch_id")
        messages: list[dict[str, Any]] = []
        if parent_branch_id:
            parent_branch = uow.conversations.get_branch(str(parent_branch_id))
            if parent_branch is not None:
                parent_messages = self._collect_branch_path_messages(uow, parent_branch)
                forked_from_message_id = branch.get("forked_from_message_id")
                if forked_from_message_id:
                    forked_from_message_id = str(forked_from_message_id)
                    forked_from_version_id = branch.get("forked_from_version_id")
                    for message in parent_messages:
                        selected_message = dict(message)
                        if str(message["id"]) == forked_from_message_id and forked_from_version_id:
                            selected_message["active_version_id"] = str(forked_from_version_id)
                            selected_message["branch_frozen_version_id"] = str(forked_from_version_id)
                        messages.append(selected_message)
                        if str(message["id"]) == forked_from_message_id:
                            break
                else:
                    messages.extend(parent_messages)

        current_messages = uow.conversations.list_messages_for_branch(str(branch["conversation_id"]), str(branch["id"]))
        messages.extend(self._order_branch_messages(current_messages))

        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for message in messages:
            message_id = str(message["id"])
            if message_id not in seen:
                seen.add(message_id)
                deduped.append(message)
        return deduped

    def _order_branch_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return messages in parent-before-child order for a single branch.

        SQLite rows created within the same second can be returned in an order that
        is stable for the database but wrong for a conversation path. The branch
        path must follow parent_message_id links so regeneration paths never keep
        an old sibling assistant reply ahead of the edited user message.
        """
        if len(messages) <= 1:
            return messages

        by_id = {str(message["id"]): message for message in messages}
        children_by_parent: dict[str | None, list[dict[str, Any]]] = {}
        for message in messages:
            parent_id = message.get("parent_message_id")
            parent_key = str(parent_id) if parent_id is not None and str(parent_id) in by_id else None
            children_by_parent.setdefault(parent_key, []).append(message)

        for siblings in children_by_parent.values():
            siblings.sort(key=lambda item: (str(item.get("created_at") or ""), str(item.get("id") or "")))

        ordered: list[dict[str, Any]] = []
        seen: set[str] = set()

        def visit(message: dict[str, Any]) -> None:
            message_id = str(message["id"])
            if message_id in seen:
                return
            seen.add(message_id)
            ordered.append(message)
            for child in children_by_parent.get(message_id, []):
                visit(child)

        for root in children_by_parent.get(None, []):
            visit(root)

        for message in messages:
            visit(message)

        return ordered

    def _versions_summary(self, message: dict[str, Any], versions: list[dict[str, Any]]) -> dict[str, Any]:
        active_version_id = message.get("active_version_id")
        active_version = None
        if active_version_id is not None:
            for version in versions:
                if str(version.get("id")) == str(active_version_id):
                    active_version = version
                    break
        if active_version is None and versions:
            active_version = versions[-1]
        return {
            "count": len(versions),
            "active_version_id": active_version.get("id") if active_version else None,
            "active_version_number": active_version.get("version_number") if active_version else None,
            "has_history": len(versions) > 1,
        }

    def _build_branch_tree(self, branches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_parent: dict[str | None, list[dict[str, Any]]] = {}
        for branch in branches:
            parent_id = branch.get("parent_branch_id")
            parent_key = str(parent_id) if parent_id is not None else None
            by_parent.setdefault(parent_key, []).append(branch)
        for siblings in by_parent.values():
            siblings.sort(key=lambda item: (str(item.get("created_at") or ""), str(item.get("id") or "")))

        def build(parent_id: str | None) -> list[dict[str, Any]]:
            tree = []
            for branch in by_parent.get(parent_id, []):
                branch_id = str(branch["id"])
                tree.append({**branch, "children": build(branch_id)})
            return tree

        return build(None)

    def _require_conversation(self, uow: SQLiteUnitOfWork, conversation_id: str) -> dict[str, Any]:
        assert uow.conversations is not None
        conversation = uow.conversations.get_conversation(conversation_id)
        if conversation is None:
            raise AppError("PTA-CHAT-0404", "Conversation not found.", 404)
        return conversation

    def _require_message(self, uow: SQLiteUnitOfWork, message_id: str) -> dict[str, Any]:
        assert uow.conversations is not None
        message = uow.conversations.get_message(message_id)
        if message is None:
            raise AppError("PTA-CHAT-0405", "Message not found.", 404)
        return message

    def _default_author_type(self, role: str) -> str:
        if role == "user":
            return "user"
        if role == "assistant":
            return "system"
        if role == "tool":
            return "tool_model"
        return "system"
