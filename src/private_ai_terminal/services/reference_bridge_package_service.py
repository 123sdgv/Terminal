"""V42 Reference Bridge selection, frozen TXT package, and attach services."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.artifact_service import ArtifactService

ALLOWED_SELECTION_TYPES = {"message_body", "memory_text"}
FORBIDDEN_SELECTION_TYPES = {
    "notebook",
    "private_notebook",
    "core_ai_notebook",
    "cot",
    "chain_of_thought",
    "ctx",
    "context_build",
    "tool_trace",
    "tool_result",
    "document",
    "image",
    "code_package",
    "canvas",
    "artifact",
}
ALLOWED_MESSAGE_ROLES = {"user", "assistant"}
MAX_SELECTIONS = 200
MAX_ITEM_CHARS = 200_000
MAX_PACKAGE_CHARS = 1_000_000


class ReferenceBridgePackageService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def overview(self) -> dict[str, Any]:
        return {
            "schema": "v42_reference_bridge_package_v1",
            "selection_sessions": True,
            "frozen_txt": True,
            "allowed_selection_types": sorted(ALLOWED_SELECTION_TYPES),
            "forbidden_default_types": sorted(FORBIDDEN_SELECTION_TYPES),
            "one_time_package": True,
            "long_term_access_granted": False,
            "auto_context_injection": False,
            "frontend_finalized": False,
        }

    def create_session(
        self,
        *,
        request_id: str,
        idempotency_key: str,
        target_conversation_id: str,
        source_conversation_id: str | None,
        actor_type: str,
        actor_id: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._require_idempotency(idempotency_key)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            assert uow.conversations is not None
            assert uow.logs is not None
            existing = uow.reference_bridge_packages.get_session_by_idempotency(idempotency_key)
            if existing is not None:
                if str(existing["target_conversation_id"]) != target_conversation_id:
                    raise AppError("PTA-BRIDGE_V42-4090", "Idempotency key belongs to another target conversation.", 409)
                result = self._session_result(uow, existing)
                uow.commit()
                return result
            target = uow.conversations.get_conversation(target_conversation_id)
            if target is None or target.get("status") == "deleted_soft":
                raise AppError("PTA-BRIDGE_V42-0404", "Target conversation not found.", 404)
            source = None
            if source_conversation_id:
                source = uow.conversations.get_conversation(source_conversation_id)
                if source is None or source.get("status") == "deleted_soft":
                    raise AppError("PTA-BRIDGE_V42-0404", "Source conversation not found.", 404)
            session = uow.reference_bridge_packages.create_session(
                request_id=request_id,
                idempotency_key=idempotency_key,
                source_conversation_id=source_conversation_id,
                target_conversation_id=target_conversation_id,
                source_space_id=str(source["space_id"]) if source else None,
                target_space_id=str(target["space_id"]),
                actor_type=actor_type,
                actor_id=actor_id,
                metadata={"v42_reference_bridge": True, **(metadata or {})},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="reference_bridge.session.create",
                actor_type=actor_type,
                target_type="reference_bridge_sessions",
                target_id=str(session["id"]),
                risk_level="green",
                after={
                    "target_conversation_id": target_conversation_id,
                    "source_conversation_id": source_conversation_id,
                    "status": "selecting",
                    "content_logged": False,
                },
                request_id=request_id,
            )
            result = self._session_result(uow, session)
            uow.commit()
        return result

    def get_session(self, session_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            session = uow.reference_bridge_packages.get_session(session_id)
            if session is None:
                raise AppError("PTA-BRIDGE_V42-0404", "Reference Bridge session not found.", 404)
            result = self._session_result(uow, session)
            uow.commit()
        return result

    def add_selection(
        self,
        *,
        session_id: str,
        selection_type: str,
        source_id: str,
        source_version_id: str | None,
        request_id: str,
        actor_type: str,
        actor_id: str | None,
    ) -> dict[str, Any]:
        normalized_type = selection_type.strip().lower()
        if normalized_type in FORBIDDEN_SELECTION_TYPES:
            raise AppError(
                "PTA-BRIDGE_V42-0403",
                "This content type is forbidden for Reference Bridge selection.",
                403,
                details={"selection_type": normalized_type},
            )
        if normalized_type not in ALLOWED_SELECTION_TYPES:
            raise AppError("PTA-BRIDGE_V42-1001", "Selection type is not allowed.", 400)
        if not source_id.strip():
            raise AppError("PTA-BRIDGE_V42-1002", "A source ID is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            assert uow.conversations is not None
            assert uow.memories is not None
            assert uow.logs is not None
            session = self._require_selecting_session(uow, session_id)
            selections = uow.reference_bridge_packages.list_selections(session_id)
            if len(selections) >= MAX_SELECTIONS:
                raise AppError("PTA-BRIDGE_V42-1003", "Reference Bridge selection limit reached.", 409)
            if normalized_type == "message_body":
                snapshot = self._message_snapshot(uow, session, source_id, source_version_id)
            else:
                snapshot = self._memory_snapshot(uow, session, source_id)
            if len(snapshot["snapshot_text"]) > MAX_ITEM_CHARS:
                raise AppError("PTA-BRIDGE_V42-1004", "Selected text is too large.", 413)
            selection = uow.reference_bridge_packages.add_selection(
                session_id=session_id,
                selection_type=normalized_type,
                source_id=source_id,
                source_version_id=snapshot["source_version_id"],
                source_conversation_id=snapshot.get("source_conversation_id"),
                source_space_id=snapshot.get("source_space_id"),
                source_role=snapshot.get("source_role", ""),
                snapshot_title=snapshot["snapshot_title"],
                snapshot_text=snapshot["snapshot_text"],
                snapshot_hash=self._hash(snapshot["snapshot_text"]),
                metadata={"server_resolved": True, "content_type": "plain_text"},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="reference_bridge.selection.add",
                actor_type=actor_type,
                target_type="reference_bridge_selections",
                target_id=str(selection["id"]),
                risk_level="green",
                after={
                    "session_id": session_id,
                    "selection_type": normalized_type,
                    "source_id": source_id,
                    "source_version_id": snapshot["source_version_id"],
                    "snapshot_hash": selection["snapshot_hash"],
                    "char_count": len(snapshot["snapshot_text"]),
                    "content_logged": False,
                },
                request_id=request_id,
            )
            result = {
                "session": self._session_public(session),
                "selection": self._selection_public(selection, include_text=False),
                "selection_count": len(uow.reference_bridge_packages.list_selections(session_id)),
            }
            uow.commit()
        return result

    def remove_selection(
        self,
        *,
        session_id: str,
        selection_id: str,
        request_id: str,
        actor_type: str,
        actor_id: str | None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            assert uow.logs is not None
            session = self._require_selecting_session(uow, session_id)
            selection = uow.reference_bridge_packages.get_selection(selection_id)
            if selection is None or str(selection["session_id"]) != session_id:
                raise AppError("PTA-BRIDGE_V42_SELECTION-0404", "Selection not found.", 404)
            uow.reference_bridge_packages.remove_selection(session_id=session_id, selection_id=selection_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="reference_bridge.selection.remove",
                actor_type=actor_type,
                target_type="reference_bridge_selections",
                target_id=selection_id,
                risk_level="green",
                after={"session_id": session_id, "removed": True, "content_logged": False},
                request_id=request_id,
            )
            remaining = uow.reference_bridge_packages.list_selections(session_id)
            uow.commit()
        return {"session": self._session_public(session), "removed_selection_id": selection_id, "selection_count": len(remaining)}

    def preview(self, session_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            session = uow.reference_bridge_packages.get_session(session_id)
            if session is None:
                raise AppError("PTA-BRIDGE_V42-0404", "Reference Bridge session not found.", 404)
            selections = uow.reference_bridge_packages.list_selections(session_id)
            package = uow.reference_bridge_packages.get_package_by_session(session_id)
            uow.commit()
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in selections:
            groups[item["selection_type"]].append(self._selection_public(item, include_text=True))
        return {
            "session": self._session_public(session),
            "selection_count": len(selections),
            "groups": dict(groups),
            "package": self._package_public(package) if package else None,
            "send_blocked": session["status"] == "selecting",
        }

    def confirm(
        self,
        *,
        session_id: str,
        request_id: str,
        idempotency_key: str,
        actor_type: str,
        actor_id: str | None,
    ) -> dict[str, Any]:
        self._require_idempotency(idempotency_key)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            session = uow.reference_bridge_packages.get_session(session_id)
            if session is None:
                raise AppError("PTA-BRIDGE_V42-0404", "Reference Bridge session not found.", 404)
            existing_package = uow.reference_bridge_packages.get_package_by_session(session_id)
            selections = uow.reference_bridge_packages.list_selections(session_id)
            uow.commit()
        if existing_package is not None:
            return self.get_package(str(existing_package["id"]), include_text=False)
        if session["status"] != "selecting":
            raise AppError("PTA-BRIDGE_V42-1005", "Only a selecting session can be confirmed.", 409)
        if not selections:
            raise AppError("PTA-BRIDGE_V42-1006", "At least one selection is required.", 409)
        txt_content = self._render_txt(session, selections)
        if len(txt_content) > MAX_PACKAGE_CHARS:
            raise AppError("PTA-BRIDGE_V42-1007", "Frozen TXT package is too large.", 413)
        txt_hash = self._hash(txt_content)
        artifact_result = ArtifactService(self._settings).create_artifact(
            request_id=request_id,
            idempotency_key=f"reference-bridge:{session_id}:artifact",
            conversation_id=str(session["target_conversation_id"]),
            display_name=f"reference-bridge-{session_id[:8]}.txt",
            artifact_type="reference_bridge_txt",
            origin_type="user",
            content_text=txt_content,
            preview_text=txt_content[:16_000],
            status="complete",
            original_filename=f"reference-bridge-{session_id[:8]}.txt",
            mime_type="text/plain; charset=utf-8",
            checksum_sha256=txt_hash,
            source_type="reference_bridge",
            source_id=session_id,
            source_snapshot_hash=txt_hash,
            metadata={
                "v42_reference_bridge_package": True,
                "selection_count": len(selections),
                "one_time_snapshot": True,
            },
        )
        artifact = artifact_result["artifact"]
        version = artifact_result["active_version"]
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            assert uow.logs is not None
            package = uow.reference_bridge_packages.get_package_by_session(session_id)
            if package is None:
                package = uow.reference_bridge_packages.create_package(
                    request_id=request_id,
                    idempotency_key=idempotency_key,
                    session_id=session_id,
                    target_conversation_id=str(session["target_conversation_id"]),
                    target_space_id=str(session["target_space_id"]),
                    artifact_id=str(artifact["id"]),
                    artifact_version_id=str(version["id"]),
                    txt_hash=txt_hash,
                    selections=selections,
                    metadata={"frozen": True, "long_term_access_granted": False},
                )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="reference_bridge.package.confirm",
                actor_type=actor_type,
                target_type="reference_bridge_packages",
                target_id=str(package["id"]),
                risk_level="green",
                after={
                    "session_id": session_id,
                    "artifact_id": artifact["id"],
                    "artifact_version_id": version["id"],
                    "txt_hash": txt_hash,
                    "item_count": len(selections),
                    "content_logged": False,
                    "auto_context_injection": False,
                },
                request_id=request_id,
            )
            items = uow.reference_bridge_packages.list_package_items(str(package["id"]))
            uow.commit()
        return {
            "package": self._package_public(package),
            "items": items,
            "artifact": artifact,
            "artifact_version": version,
            "frozen": True,
            "auto_context_injection": False,
        }

    def attach(
        self,
        *,
        package_id: str,
        request_id: str,
        actor_type: str,
        actor_id: str | None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            assert uow.artifacts is not None
            assert uow.logs is not None
            package = uow.reference_bridge_packages.get_package(package_id)
            if package is None:
                raise AppError("PTA-BRIDGE_V42_PACKAGE-0404", "Reference Bridge package not found.", 404)
            version = uow.artifacts.get_version(str(package["artifact_version_id"]))
            if version is None or str(version["artifact_id"]) != str(package["artifact_id"]):
                raise AppError("PTA-BRIDGE_V42_PACKAGE-0500", "Reference Bridge Artifact is unavailable.", 500)
            package = uow.reference_bridge_packages.mark_attached(package_id)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="reference_bridge.package.attach",
                actor_type=actor_type,
                target_type="reference_bridge_packages",
                target_id=package_id,
                risk_level="green",
                after={
                    "target_conversation_id": package["target_conversation_id"],
                    "artifact_id": package["artifact_id"],
                    "artifact_version_id": package["artifact_version_id"],
                    "txt_hash": package["txt_hash"],
                    "content_logged": False,
                    "model_context_granted": False,
                },
                request_id=request_id,
            )
            attachment = {
                "attachment_type": "reference_bridge_txt",
                "package_id": package_id,
                "artifact_id": package["artifact_id"],
                "artifact_version_id": package["artifact_version_id"],
                "target_conversation_id": package["target_conversation_id"],
                "display_name": f"reference-bridge-{str(package['session_id'])[:8]}.txt",
                "content_text": version["content_text"],
                "checksum_sha256": version["checksum_sha256"],
                "model_context_granted": False,
            }
            uow.commit()
        return {"package": self._package_public(package), "input_attachment": attachment}

    def cancel(
        self,
        *,
        session_id: str,
        request_id: str,
        actor_type: str,
        actor_id: str | None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            assert uow.logs is not None
            session = uow.reference_bridge_packages.get_session(session_id)
            if session is None:
                raise AppError("PTA-BRIDGE_V42-0404", "Reference Bridge session not found.", 404)
            if session["status"] == "selecting":
                session = uow.reference_bridge_packages.cancel_session(session_id)
            elif session["status"] != "cancelled":
                raise AppError("PTA-BRIDGE_V42-1008", "Confirmed or attached packages cannot be cancelled.", 409)
            uow.logs.insert(
                log_type="mutation_log",
                action_type="reference_bridge.session.cancel",
                actor_type=actor_type,
                target_type="reference_bridge_sessions",
                target_id=session_id,
                risk_level="green",
                after={"status": session["status"], "content_logged": False},
                request_id=request_id,
            )
            uow.commit()
        return {"session": self._session_public(session)}

    def get_package(self, package_id: str, *, include_text: bool) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            assert uow.artifacts is not None
            package = uow.reference_bridge_packages.get_package(package_id)
            if package is None:
                raise AppError("PTA-BRIDGE_V42_PACKAGE-0404", "Reference Bridge package not found.", 404)
            items = uow.reference_bridge_packages.list_package_items(package_id)
            version = uow.artifacts.get_version(str(package["artifact_version_id"]))
            uow.commit()
        result = {"package": self._package_public(package), "items": items}
        if include_text and version is not None:
            result["txt_content"] = version["content_text"]
        return result

    def assert_send_allowed(self, conversation_id: str) -> None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.reference_bridge_packages is not None
            selecting = uow.reference_bridge_packages.list_selecting_for_target(conversation_id)
            uow.commit()
        if selecting:
            raise AppError(
                "PTA-BRIDGE_V42_SEND-4091",
                "Messages cannot be sent while a Reference Bridge selection session is active.",
                409,
                details={"session_id": selecting[0]["id"]},
            )

    def _message_snapshot(
        self,
        uow: SQLiteUnitOfWork,
        session: dict[str, Any],
        message_id: str,
        version_id: str | None,
    ) -> dict[str, Any]:
        assert uow.conversations is not None
        message = uow.conversations.get_message(message_id)
        if message is None or message.get("status") == "deleted_soft":
            raise AppError("PTA-BRIDGE_V42_SOURCE-0404", "Message source not found.", 404)
        if message["role"] not in ALLOWED_MESSAGE_ROLES:
            raise AppError("PTA-BRIDGE_V42-0403", "Only user and final assistant message bodies may be selected.", 403)
        allowed_source = session.get("source_conversation_id")
        if allowed_source and str(message["conversation_id"]) != str(allowed_source):
            raise AppError("PTA-BRIDGE_V42-0403", "Message is outside the selected source conversation.", 403)
        resolved_version_id = version_id or message.get("active_version_id")
        version = uow.conversations.get_version(str(resolved_version_id)) if resolved_version_id else None
        if version is None or str(version["message_id"]) != message_id:
            raise AppError("PTA-BRIDGE_V42_SOURCE-0404", "Message version not found.", 404)
        return {
            "source_version_id": str(version["id"]),
            "source_conversation_id": str(message["conversation_id"]),
            "source_space_id": str(message["space_id"]),
            "source_role": str(message["role"]),
            "snapshot_title": "User message" if message["role"] == "user" else "Assistant message",
            "snapshot_text": str(version["content"]),
        }

    def _memory_snapshot(self, uow: SQLiteUnitOfWork, session: dict[str, Any], card_id: str) -> dict[str, Any]:
        assert uow.memories is not None
        card = uow.memories.get_card(card_id)
        if card is None or card.get("status") != "active":
            raise AppError("PTA-BRIDGE_V42_SOURCE-0404", "Bridgeable memory source not found.", 404)
        if card.get("owner_scope") == "public_core" or card.get("visibility") != "local":
            raise AppError("PTA-BRIDGE_V42-0403", "This memory layer cannot be selected by Reference Bridge.", 403)
        metadata = card.get("metadata") or {}
        if metadata.get("bridgeable") is not True:
            raise AppError("PTA-BRIDGE_V42-0403", "Memory text is not explicitly marked bridgeable.", 403)
        allowed_space = session.get("source_space_id")
        card_space = card.get("owner_space_id") or card.get("owner_object_id")
        if allowed_space and card_space and str(card_space) != str(allowed_space):
            raise AppError("PTA-BRIDGE_V42-0403", "Memory is outside the selected source scope.", 403)
        text = str(card.get("content") or card.get("summary") or "")
        return {
            "source_version_id": str(card.get("version") or 1),
            "source_conversation_id": card.get("source_conversation_id"),
            "source_space_id": card.get("owner_space_id") or card.get("owner_object_id"),
            "source_role": "memory",
            "snapshot_title": str(card["title"]),
            "snapshot_text": text,
        }

    @staticmethod
    def _render_txt(session: dict[str, Any], selections: list[dict[str, Any]]) -> str:
        lines = [
            "PRIVATE AI TERMINAL REFERENCE BRIDGE",
            "Format: frozen-txt-v1",
            f"Session-ID: {session['id']}",
            f"Target-Conversation-ID: {session['target_conversation_id']}",
            "Long-Term-Access: false",
            "Auto-Context-Injection: false",
            "",
        ]
        for index, selection in enumerate(selections, start=1):
            lines.extend(
                [
                    f"===== ITEM {index} =====",
                    f"Type: {selection['selection_type']}",
                    f"Source-ID: {selection['source_id']}",
                    f"Source-Version-ID: {selection['source_version_id']}",
                    f"Snapshot-SHA256: {selection['snapshot_hash']}",
                    f"Title: {selection['snapshot_title']}",
                    "",
                    selection["snapshot_text"],
                    "",
                ]
            )
        return "\n".join(lines).rstrip() + "\n"

    @staticmethod
    def _hash(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    @staticmethod
    def _require_idempotency(value: str) -> None:
        if not value.strip() or len(value) > 200:
            raise AppError("PTA-BRIDGE_V42-1000", "A valid idempotency key is required.", 400)

    @staticmethod
    def _require_selecting_session(uow: SQLiteUnitOfWork, session_id: str) -> dict[str, Any]:
        assert uow.reference_bridge_packages is not None
        session = uow.reference_bridge_packages.get_session(session_id)
        if session is None:
            raise AppError("PTA-BRIDGE_V42-0404", "Reference Bridge session not found.", 404)
        if session["status"] != "selecting":
            raise AppError("PTA-BRIDGE_V42-1005", "Reference Bridge session is no longer selecting.", 409)
        return session

    @staticmethod
    def _session_public(session: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in session.items() if key not in {"request_id", "idempotency_key"}}

    @staticmethod
    def _selection_public(selection: dict[str, Any], *, include_text: bool) -> dict[str, Any]:
        hidden = set() if include_text else {"snapshot_text"}
        return {key: value for key, value in selection.items() if key not in hidden}

    @staticmethod
    def _package_public(package: dict[str, Any] | None) -> dict[str, Any] | None:
        if package is None:
            return None
        return {key: value for key, value in package.items() if key not in {"request_id", "idempotency_key"}}

    def _session_result(self, uow: SQLiteUnitOfWork, session: dict[str, Any]) -> dict[str, Any]:
        assert uow.reference_bridge_packages is not None
        return {
            "session": self._session_public(session),
            "selection_count": len(uow.reference_bridge_packages.list_selections(str(session["id"]))),
            "send_blocked": session["status"] == "selecting",
        }
