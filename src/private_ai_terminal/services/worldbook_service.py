"""WORLD-01 versioned worldbook contracts and deterministic trigger resolution."""

from __future__ import annotations

import hashlib
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.request_scope_service import RequestScopeService

OWNER_TYPES = {"room", "project", "object"}
OBJECT_SPACE_TYPES = {"cabinet", "object", "document", "character", "world", "task_group"}
MAX_KEYWORDS = 50
MAX_KEYWORD_LENGTH = 100


class WorldbookService:
    """Manages immutable entry versions and resolves active context rules."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._scope = RequestScopeService(settings)

    def list_entries(
        self,
        *,
        owner_type: str,
        owner_id: str,
        request_context: RequestContext,
        enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        self._assert_owner_access(owner_type, owner_id, request_context, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.worldbooks is not None
            rows = uow.worldbooks.list_entries(owner_type=owner_type, owner_id=owner_id, enabled=enabled)
            uow.commit()
        return rows

    def get_entry(self, entry_id: str, *, request_context: RequestContext) -> dict[str, Any]:
        entry = self._require_entry(entry_id)
        self._assert_owner_access(
            str(entry["owner_type"]), str(entry["owner_id"]), request_context, mutation=False
        )
        return entry

    def list_versions(self, entry_id: str, *, request_context: RequestContext) -> list[dict[str, Any]]:
        entry = self.get_entry(entry_id, request_context=request_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.worldbooks is not None
            versions = uow.worldbooks.list_versions(str(entry["id"]))
            uow.commit()
        return versions

    def preflight_create(
        self,
        payload: dict[str, Any],
        *,
        request_context: RequestContext,
    ) -> dict[str, Any]:
        owner_type = self._normalize_owner_type(payload.get("owner_type"))
        owner_id = self._required_text(payload.get("owner_id"), "owner_id", max_length=200)
        scope_space_id = self._assert_owner_access(owner_type, owner_id, request_context, mutation=True)
        normalized = self._normalize_version_payload(payload)
        return {
            "owner_type": owner_type,
            "owner_id": owner_id,
            "title": normalized["title"],
            "trigger_keywords": normalized["trigger_keywords"],
            "content_text": normalized["content_text"],
            "content_hash": normalized["content_hash"],
            "priority": normalized["priority"],
            "token_budget": normalized["token_budget"],
            "metadata": normalized["metadata"],
            "scope_space_id": scope_space_id,
            "version_number": 1,
            "enabled": True,
        }

    def preflight_add_version(
        self,
        entry_id: str,
        payload: dict[str, Any],
        *,
        request_context: RequestContext,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        before = self._require_entry(entry_id)
        scope_space_id = self._assert_owner_access(
            str(before["owner_type"]), str(before["owner_id"]), request_context, mutation=True
        )
        merged = {
            "title": payload.get("title", before["title"]),
            "trigger_keywords": payload.get(
                "trigger_keywords", before["active_version"]["trigger_keywords"]
            ),
            "content_text": payload.get("content_text"),
            "priority": payload.get("priority", before["priority"]),
            "token_budget": payload.get("token_budget", before["token_budget"]),
            "metadata": payload.get("metadata", before.get("metadata") or {}),
        }
        normalized = self._normalize_version_payload(merged)
        proposed = {
            **before,
            "title": normalized["title"],
            "priority": normalized["priority"],
            "token_budget": normalized["token_budget"],
            "metadata": normalized["metadata"],
            "active_version": {
                "version_number": int(before["active_version"]["version_number"]) + 1,
                "trigger_keywords": normalized["trigger_keywords"],
                "content_text": normalized["content_text"],
                "content_hash": normalized["content_hash"],
            },
            "scope_space_id": scope_space_id,
        }
        return before, proposed

    def preflight_set_enabled(
        self,
        entry_id: str,
        enabled: bool,
        *,
        request_context: RequestContext,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        before = self._require_entry(entry_id)
        scope_space_id = self._assert_owner_access(
            str(before["owner_type"]), str(before["owner_id"]), request_context, mutation=True
        )
        proposed = {**before, "enabled": bool(enabled), "scope_space_id": scope_space_id}
        return before, proposed

    def preview(
        self,
        *,
        owner_type: str,
        owner_id: str,
        query: str,
        request_context: RequestContext,
    ) -> dict[str, Any]:
        normalized_owner = self._normalize_owner_type(owner_type)
        normalized_query = str(query or "")
        self._assert_owner_access(normalized_owner, owner_id, request_context, mutation=False)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.worldbooks is not None
            entries = uow.worldbooks.list_entries(
                owner_type=normalized_owner, owner_id=owner_id, enabled=True
            )
            uow.commit()
        matches = self._match_entries(entries, normalized_query)
        return {
            "owner_type": normalized_owner,
            "owner_id": owner_id,
            "query_hash": self._hash_text(normalized_query),
            "matched_entries": [self._preview_row(row) for row in matches],
            "matched_count": len(matches),
            "deterministic": True,
            "matching_rule": "unicode_casefold_substring",
        }

    def resolve_context_entries(
        self,
        *,
        conversation_id: str,
        space_id: str | None,
        object_id: str | None,
        requested_project_id: str | None,
        query: str,
    ) -> list[dict[str, Any]]:
        """Resolve only owners proven by the persisted conversation and Space hierarchy."""

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.worldbooks is not None
            assert uow.spaces is not None
            assert uow.conversations is not None
            assert uow.project_conversation_links is not None
            conversation = uow.conversations.get_conversation(conversation_id)
            if conversation is None or conversation.get("status") == "deleted_soft":
                uow.commit()
                return []
            actual_space_id = str(conversation["space_id"])
            actual_space = uow.spaces.get(actual_space_id)
            owners: list[tuple[str, str]] = []
            actual_room_id: str | None = None
            if actual_space is not None and not actual_space["is_archived"]:
                if actual_space["space_type"] == "app_room":
                    actual_room_id = str(actual_space["id"])
                else:
                    actual_room_id = self._owning_room_id(uow, actual_space)
                if actual_room_id is not None:
                    owners.append(("room", actual_room_id))
            if object_id and actual_room_id is not None:
                obj = uow.spaces.get(object_id)
                if (
                    obj is not None
                    and not obj["is_archived"]
                    and obj["space_type"] in OBJECT_SPACE_TYPES
                    and self._owning_room_id(uow, obj) == actual_room_id
                ):
                    owners.append(("object", str(obj["id"])))
            elif (
                actual_space is not None
                and actual_space["space_type"] in OBJECT_SPACE_TYPES
                and actual_room_id is not None
            ):
                owners.append(("object", str(actual_space["id"])))
            link = uow.project_conversation_links.get_by_conversation(conversation_id)
            if link is not None:
                linked_project_id = str(link["project_id"])
                if not requested_project_id or requested_project_id == linked_project_id:
                    owners.append(("project", linked_project_id))
            owners = list(dict.fromkeys(owners))
            entries = uow.worldbooks.list_entries_for_owners(owners=owners, enabled=True)
            uow.commit()
        return self._match_entries(entries, query)

    def apply_pending_item(
        self,
        uow: SQLiteUnitOfWork,
        pending: dict[str, Any],
        item: dict[str, Any],
    ) -> dict[str, Any]:
        assert uow.worldbooks is not None
        assert uow.audit_logs is not None
        action_type = str(item["action_type"])
        payload = dict(item.get("apply_payload") or {})
        actor_type = str(pending.get("proposed_by_actor_type") or "system")
        actor_id = pending.get("proposed_by_actor_id")
        pending_id = str(pending["id"])
        if action_type == "worldbook_entry.create":
            entry = uow.worldbooks.create_entry(
                owner_type=str(payload["owner_type"]),
                owner_id=str(payload["owner_id"]),
                title=str(payload["title"]),
                trigger_keywords=list(payload["trigger_keywords"]),
                content_text=str(payload["content_text"]),
                content_hash=str(payload["content_hash"]),
                priority=int(payload["priority"]),
                token_budget=int(payload["token_budget"]),
                actor_type=actor_type,
                actor_id=actor_id,
                pending_change_id=pending_id,
                metadata=dict(payload.get("metadata") or {}),
            )
        elif action_type == "worldbook_entry.add_version":
            entry = uow.worldbooks.add_version(
                entry_id=str(payload["entry_id"]),
                title=str(payload["title"]),
                trigger_keywords=list(payload["trigger_keywords"]),
                content_text=str(payload["content_text"]),
                content_hash=str(payload["content_hash"]),
                priority=int(payload["priority"]),
                token_budget=int(payload["token_budget"]),
                actor_type=actor_type,
                actor_id=actor_id,
                pending_change_id=pending_id,
                metadata=dict(payload.get("metadata") or {}),
            )
        elif action_type == "worldbook_entry.set_enabled":
            entry = uow.worldbooks.set_enabled(
                entry_id=str(payload["entry_id"]),
                enabled=bool(payload["enabled"]),
                pending_change_id=pending_id,
            )
        else:
            raise AppError("PTA-WORLDBOOK-APPLY-0501", "Unsupported worldbook pending action.", 501)
        uow.audit_logs.insert_event(
            log_type="mutation_log",
            action_type=action_type,
            event_name=f"{action_type}.applied.v1",
            actor_type=actor_type,
            actor_id=actor_id,
            target_type="worldbook_entries",
            target_id=str(entry["id"]),
            scope_space_id=str(pending.get("scope_space_id") or "space-root"),
            risk_level=str(pending.get("risk_level") or "yellow"),
            status="success",
            user_confirmed=True,
            output_data={
                "owner_type": entry["owner_type"],
                "owner_id": entry["owner_id"],
                "version_number": entry["active_version"]["version_number"],
                "enabled": entry["enabled"],
                "content_hash": entry["active_version"]["content_hash"],
            },
            metadata={"worldbook01": True},
        )
        return {"worldbook_entry": entry}

    def _assert_owner_access(
        self,
        owner_type: str,
        owner_id: str,
        request_context: RequestContext,
        *,
        mutation: bool,
    ) -> str:
        owner_type = self._normalize_owner_type(owner_type)
        if owner_type == "room":
            space = self._scope.assert_space_access(request_context, owner_id, mutation=mutation)
            if space["space_type"] != "app_room":
                raise AppError("PTA-WORLDBOOK-OWNER-1001", "Room owner must be an app_room Space.", 400)
            return owner_id
        if owner_type == "object":
            space = self._scope.assert_space_access(request_context, owner_id, mutation=mutation)
            if space["space_type"] not in OBJECT_SPACE_TYPES:
                raise AppError("PTA-WORLDBOOK-OWNER-1002", "Object owner has an unsupported Space type.", 400)
            return owner_id
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.projects is not None
            project = uow.projects.get(owner_id)
            uow.commit()
        if project is None or project.get("status") != "active":
            raise AppError("PTA-WORLDBOOK-0404", "Worldbook owner not found.", 404)
        default_space_id = project.get("default_space_id")
        if request_context.is_root_scope:
            return str(default_space_id or "space-root")
        if not default_space_id:
            if mutation:
                raise AppError(
                    "PTA-WORLDBOOK-SCOPE-0403",
                    "A non-root caller cannot manage a Project without a scoped default Space.",
                    403,
                )
            raise AppError("PTA-WORLDBOOK-0404", "Worldbook entry not found.", 404)
        self._scope.assert_space_access(request_context, str(default_space_id), mutation=mutation)
        return str(default_space_id)

    def _require_entry(self, entry_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.worldbooks is not None
            entry = uow.worldbooks.get_entry(entry_id)
            uow.commit()
        if entry is None:
            raise AppError("PTA-WORLDBOOK-0404", "Worldbook entry not found.", 404)
        return entry

    def _normalize_version_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        title = self._required_text(payload.get("title"), "title", max_length=200)
        content = self._required_text(payload.get("content_text"), "content_text", max_length=200_000)
        raw_keywords = payload.get("trigger_keywords") or []
        if not isinstance(raw_keywords, list):
            raise AppError("PTA-WORLDBOOK-KEYWORD-1000", "trigger_keywords must be a list.", 400)
        keywords: list[str] = []
        seen: set[str] = set()
        for raw in raw_keywords:
            keyword = str(raw).strip()
            if not keyword or len(keyword) > MAX_KEYWORD_LENGTH:
                raise AppError(
                    "PTA-WORLDBOOK-KEYWORD-1001",
                    "Worldbook trigger keywords must be non-empty and at most 100 characters.",
                    400,
                )
            folded = keyword.casefold()
            if folded not in seen:
                seen.add(folded)
                keywords.append(keyword)
        if not keywords or len(keywords) > MAX_KEYWORDS:
            raise AppError(
                "PTA-WORLDBOOK-KEYWORD-1002",
                "Worldbook entries require between 1 and 50 unique trigger keywords.",
                400,
            )
        priority = int(payload.get("priority", 100))
        token_budget = int(payload.get("token_budget", 512))
        if priority < 0 or priority > 1000:
            raise AppError("PTA-WORLDBOOK-1003", "priority must be between 0 and 1000.", 400)
        if token_budget < 1 or token_budget > 8192:
            raise AppError("PTA-WORLDBOOK-1004", "token_budget must be between 1 and 8192.", 400)
        metadata = dict(payload.get("metadata") or {})
        return {
            "title": title,
            "trigger_keywords": keywords,
            "content_text": content,
            "content_hash": self._hash_text(content),
            "priority": priority,
            "token_budget": token_budget,
            "metadata": metadata,
        }

    @staticmethod
    def _normalize_owner_type(value: Any) -> str:
        owner_type = str(value or "").strip().lower()
        if owner_type not in OWNER_TYPES:
            raise AppError("PTA-WORLDBOOK-OWNER-1000", "owner_type must be room, project, or object.", 400)
        return owner_type

    @staticmethod
    def _required_text(value: Any, field: str, *, max_length: int) -> str:
        text = str(value or "").strip()
        if not text or len(text) > max_length:
            raise AppError(
                "PTA-WORLDBOOK-1000",
                f"{field} must be non-empty and at most {max_length} characters.",
                400,
            )
        return text

    @classmethod
    def _match_entries(cls, entries: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
        folded_query = str(query or "").casefold()
        matches: list[dict[str, Any]] = []
        for entry in entries:
            version = dict(entry.get("active_version") or {})
            triggered = [
                keyword
                for keyword in version.get("trigger_keywords") or []
                if str(keyword).casefold() in folded_query
            ]
            if not triggered:
                continue
            row = dict(entry)
            row["triggered_keywords"] = triggered
            matches.append(row)
        return sorted(
            matches,
            key=lambda row: (-int(row["priority"]), str(row["title"]).casefold(), str(row["id"])),
        )

    @staticmethod
    def _preview_row(entry: dict[str, Any]) -> dict[str, Any]:
        version = entry["active_version"]
        token_estimate = max(1, (len(str(version["content_text"])) + 3) // 4)
        return {
            "entry_id": entry["id"],
            "owner_type": entry["owner_type"],
            "owner_id": entry["owner_id"],
            "title": entry["title"],
            "version_id": version["id"],
            "version_number": version["version_number"],
            "triggered_keywords": list(entry.get("triggered_keywords") or []),
            "priority": entry["priority"],
            "token_budget": entry["token_budget"],
            "content_token_estimate": token_estimate,
            "content_hash": version["content_hash"],
            "content_text": version["content_text"],
        }

    @staticmethod
    def _owning_room_id(uow: SQLiteUnitOfWork, space: dict[str, Any]) -> str | None:
        current = space
        visited: set[str] = set()
        while current.get("parent_id") is not None:
            current_id = str(current["id"])
            if current_id in visited:
                return None
            visited.add(current_id)
            parent = uow.spaces.get(str(current["parent_id"]))
            if parent is None:
                return None
            if parent["space_type"] == "app_room":
                return str(parent["id"])
            current = parent
        return None

    @staticmethod
    def _hash_text(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
