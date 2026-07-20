"""M24 confirmed third-person model-switch summary workflow."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.model_instance_service import CORE_AI_BINDINGS

DEFAULT_SUMMARY_LIMIT = 20


class ModelSwitchSummaryService:
    """Creates, confirms, and exposes cross-core model switch summaries.

    A model-switch summary is the only allowed bridge from one Core AI's raw
    conversation segment to another Core AI in the same chat. Candidate text is
    deterministic in M24; provider-powered summarization can replace the draft
    later without changing the permission boundary.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def prepare_candidate(
        self,
        *,
        conversation_id: str,
        source_core_ai_type: str,
        target_core_ai_type: str,
        branch_id: str | None = None,
        limit: int = DEFAULT_SUMMARY_LIMIT,
        mode: str = "since_last_switch",
        requested_message_ids: list[str] | None = None,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._validate_core_pair(source_core_ai_type, target_core_ai_type)
        if limit <= 0 or limit > 200:
            raise AppError("PTA-M24-SWITCH-1000", "limit must be between 1 and 200.", 400)
        if mode not in {"since_last_switch", "recent_n", "explicit_ids"}:
            raise AppError("PTA-M24-SWITCH-1001", "Invalid model switch summary mode.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.third_person_summary_slots is not None
            assert uow.logs is not None
            conversation = uow.conversations.get_conversation(conversation_id)
            if conversation is None:
                raise AppError("PTA-M24-SWITCH-0404", "Conversation not found.", 404)
            resolved_branch_id = branch_id or str(conversation["active_branch_id"])
            branch = uow.conversations.get_branch(resolved_branch_id)
            if branch is None or str(branch["conversation_id"]) != conversation_id:
                raise AppError("PTA-M24-SWITCH-1002", "Branch does not belong to the conversation.", 400)
            messages = self._collect_branch_path_messages(uow, branch)
            authored_core_by_message = self._core_binding_by_message_id(uow, conversation_id=conversation_id)
            selected = self._select_source_segment(
                uow=uow,
                messages=messages,
                source_core_ai_type=source_core_ai_type,
                target_core_ai_type=target_core_ai_type,
                conversation_id=conversation_id,
                mode=mode,
                limit=limit,
                requested_message_ids=requested_message_ids or [],
                authored_core_by_message=authored_core_by_message,
            )
            selected_ids = [str(message["id"]) for message in selected]
            summary_text = self._render_candidate_summary(
                source_core_ai_type=source_core_ai_type,
                target_core_ai_type=target_core_ai_type,
                messages=selected,
                authored_core_by_message=authored_core_by_message,
            )
            slot = uow.third_person_summary_slots.create(
                source_core_ai_type=source_core_ai_type,
                target_core_ai_type=target_core_ai_type,
                source_conversation_id=conversation_id,
                source_message_range={
                    "branch_id": resolved_branch_id,
                    "mode": mode,
                    "limit": limit,
                    "message_ids": selected_ids,
                    "message_count": len(selected_ids),
                    "default_range": mode == "since_last_switch",
                },
                summary_text=summary_text,
                status="candidate",
                confirmed_by_user=False,
                metadata={
                    "m24_model_switch_summary": True,
                    "target_conversation_id": conversation_id,
                    "requires_user_confirmation": True,
                    "raw_cross_core_messages_sent": False,
                    "created_by": "deterministic_summary_v1",
                },
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_switch_summary.candidate.create",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="third_person_summary_slots",
                target_id=str(slot["id"]),
                risk_level="yellow",
                after={"slot": slot, "message_ids": selected_ids},
                request_id=request_id,
                metadata={"raw_cross_core_messages_sent": False, "requires_confirmation": True},
            )
            uow.commit()
        return {"summary_slot": slot, "selected_message_count": len(selected_ids), "selected_message_ids": selected_ids}

    def get_candidate(self, slot_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.third_person_summary_slots is not None
            slot = uow.third_person_summary_slots.get(slot_id)
            uow.commit()
        if slot is None:
            raise AppError("PTA-M24-SWITCH-0404", "Model switch summary slot not found.", 404)
        return slot

    def list_slots(
        self,
        *,
        conversation_id: str | None = None,
        target_core_ai_type: str | None = None,
        status: str | None = None,
        include_expired: bool = False,
    ) -> list[dict[str, Any]]:
        if target_core_ai_type is not None and target_core_ai_type not in CORE_AI_BINDINGS:
            raise AppError("PTA-M24-SWITCH-1003", "Invalid target core AI type.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.third_person_summary_slots is not None
            slots = uow.third_person_summary_slots.list_model_switch_slots(
                conversation_id=conversation_id,
                target_core_ai_type=target_core_ai_type,
                status=status,
                include_expired=include_expired,
            )
            uow.commit()
        return slots

    def replace_candidate_text(
        self,
        *,
        slot_id: str,
        summary_text: str,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not summary_text.strip():
            raise AppError("PTA-M24-SWITCH-1004", "Summary text is required.", 400)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.third_person_summary_slots is not None
            assert uow.logs is not None
            before = uow.third_person_summary_slots.get(slot_id)
            if before is None:
                raise AppError("PTA-M24-SWITCH-0404", "Model switch summary slot not found.", 404)
            if before["status"] != "candidate":
                raise AppError("PTA-M24-SWITCH-4090", "Only candidate summaries can be edited.", 409)
            after = uow.third_person_summary_slots.update_summary_text(
                slot_id,
                summary_text=summary_text.strip(),
                metadata_patch={"edited_by_user_before_confirm": bool(actor_id), "updated_at": utc_now()},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_switch_summary.candidate.edit",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="third_person_summary_slots",
                target_id=slot_id,
                risk_level="yellow",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def confirm(
        self,
        *,
        slot_id: str,
        create_system_card: bool = True,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.third_person_summary_slots is not None
            assert uow.logs is not None
            before = uow.third_person_summary_slots.get(slot_id)
            if before is None:
                raise AppError("PTA-M24-SWITCH-0404", "Model switch summary slot not found.", 404)
            if before["status"] != "candidate":
                raise AppError("PTA-M24-SWITCH-4091", "Only candidate summaries can be confirmed.", 409)
            if not str(before.get("summary_text") or "").strip():
                raise AppError("PTA-M24-SWITCH-1005", "Cannot confirm an empty summary.", 400)
            after = uow.third_person_summary_slots.update_status(
                slot_id,
                status="confirmed",
                confirmed_by_user=True,
                confirmed_at=utc_now(),
                metadata_patch={
                    "confirmed_for_context_builder": True,
                    "raw_cross_core_messages_sent": False,
                    "confirmed_at": utc_now(),
                },
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_switch_summary.confirm",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="third_person_summary_slots",
                target_id=slot_id,
                risk_level="yellow",
                before=before,
                after=after,
                request_id=request_id,
                metadata={"confirmed_by_user": True, "raw_cross_core_messages_sent": False},
            )
            uow.commit()
        system_card = None
        if create_system_card:
            system_card = self._create_system_card(after, actor_id=actor_id, request_id=request_id)
        return {"summary_slot": after, "system_card": system_card}

    def reject(
        self,
        *,
        slot_id: str,
        actor_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.third_person_summary_slots is not None
            assert uow.logs is not None
            before = uow.third_person_summary_slots.get(slot_id)
            if before is None:
                raise AppError("PTA-M24-SWITCH-0404", "Model switch summary slot not found.", 404)
            after = uow.third_person_summary_slots.update_status(
                slot_id,
                status="rejected",
                confirmed_by_user=False,
                confirmed_at=None,
                metadata_patch={"rejected_at": utc_now()},
            )
            uow.logs.insert(
                log_type="mutation_log",
                action_type="model_switch_summary.reject",
                actor_type="user" if actor_id else "system",
                actor_id=actor_id,
                target_type="third_person_summary_slots",
                target_id=slot_id,
                risk_level="green",
                before=before,
                after=after,
                request_id=request_id,
            )
            uow.commit()
        return after

    def _validate_core_pair(self, source_core_ai_type: str, target_core_ai_type: str) -> None:
        if source_core_ai_type not in CORE_AI_BINDINGS or target_core_ai_type not in CORE_AI_BINDINGS:
            raise AppError("PTA-M24-SWITCH-1003", "Invalid source or target core AI type.", 400)
        if source_core_ai_type == target_core_ai_type:
            raise AppError("PTA-M24-SWITCH-1006", "Source and target core AI must be different.", 400)

    def _collect_branch_path_messages(self, uow: SQLiteUnitOfWork, branch: dict[str, Any]) -> list[dict[str, Any]]:
        assert uow.conversations is not None
        messages: list[dict[str, Any]] = []
        parent_branch_id = branch.get("parent_branch_id")
        if parent_branch_id:
            parent = uow.conversations.get_branch(str(parent_branch_id))
            if parent is not None:
                parent_messages = self._collect_branch_path_messages(uow, parent)
                forked_from = branch.get("forked_from_message_id")
                if forked_from:
                    for message in parent_messages:
                        messages.append(message)
                        if str(message["id"]) == str(forked_from):
                            break
                else:
                    messages.extend(parent_messages)
        messages.extend(uow.conversations.list_messages_for_branch(str(branch["conversation_id"]), str(branch["id"])))
        seen: set[str] = set()
        enriched: list[dict[str, Any]] = []
        for message in messages:
            message_id = str(message["id"])
            if message_id in seen:
                continue
            seen.add(message_id)
            versions = uow.conversations.list_versions(message_id)
            enriched.append({**message, "versions": versions})
        return enriched

    def _core_binding_by_message_id(self, uow: SQLiteUnitOfWork, *, conversation_id: str) -> dict[str, str]:
        assert uow.connection is not None
        result: dict[str, str] = {}
        rows = uow.connection.execute(
            """
            SELECT assistant_message_id, core_ai_type
            FROM core_ai_invocation_records
            WHERE conversation_id = ? AND assistant_message_id IS NOT NULL AND status = 'completed'
            """,
            (conversation_id,),
        ).fetchall()
        for row in rows:
            result[str(row["assistant_message_id"])] = str(row["core_ai_type"])
        model_rows = uow.connection.execute(
            """
            SELECT m.id AS message_id, mi.core_ai_binding AS core_ai_binding
            FROM messages m
            JOIN model_instances mi ON mi.id = m.author_model_instance_id
            WHERE m.conversation_id = ? AND m.author_type = 'core_ai' AND mi.system_identity_type = 'core_ai'
            """,
            (conversation_id,),
        ).fetchall()
        for row in model_rows:
            if row["core_ai_binding"]:
                result.setdefault(str(row["message_id"]), str(row["core_ai_binding"]))
        return result

    def _select_source_segment(
        self,
        *,
        uow: SQLiteUnitOfWork,
        messages: list[dict[str, Any]],
        source_core_ai_type: str,
        target_core_ai_type: str,
        conversation_id: str,
        mode: str,
        limit: int,
        requested_message_ids: list[str],
        authored_core_by_message: dict[str, str],
    ) -> list[dict[str, Any]]:
        if mode == "explicit_ids":
            requested = set(requested_message_ids)
            selected = [message for message in messages if str(message["id"]) in requested]
            if len(selected) != len(requested):
                raise AppError("PTA-M24-SWITCH-1007", "Some requested messages are not in this branch path.", 400)
            return selected[-limit:]
        start_index = 0
        if mode == "since_last_switch":
            assert uow.third_person_summary_slots is not None
            latest = uow.third_person_summary_slots.latest_confirmed_model_switch(
                conversation_id=conversation_id,
                source_core_ai_type=source_core_ai_type,
                target_core_ai_type=target_core_ai_type,
            )
            if latest is not None:
                latest_ids = set((latest.get("source_message_range") or {}).get("message_ids") or [])
                for index, message in enumerate(messages):
                    if str(message["id"]) in latest_ids:
                        start_index = index + 1
        window = messages[start_index:]
        source_indices = [index for index, message in enumerate(window) if authored_core_by_message.get(str(message["id"])) == source_core_ai_type]
        if source_indices:
            first = max(0, min(source_indices))
            window = window[first:]
        selected: list[dict[str, Any]] = []
        for message in window:
            role = str(message.get("role") or "")
            message_id = str(message["id"])
            core = authored_core_by_message.get(message_id)
            if role == "user" or core == source_core_ai_type:
                selected.append(message)
        return selected[-limit:]

    def _render_candidate_summary(
        self,
        *,
        source_core_ai_type: str,
        target_core_ai_type: str,
        messages: list[dict[str, Any]],
        authored_core_by_message: dict[str, str],
    ) -> str:
        lines = [
            f"Model switch summary from {source_core_ai_type} to {target_core_ai_type}.",
            "This is a third-person summary confirmed by the user before the target core AI may read it.",
            "Raw source-model messages are not sent across the core-AI boundary.",
        ]
        if not messages:
            lines.append("No source messages were selected for this switch summary.")
            return "\n".join(lines)
        lines.append("Selected conversation segment:")
        for message in messages:
            label = self._speaker_label(message, authored_core_by_message)
            content = self._active_content(message).replace("\n", " ").strip()
            if len(content) > 260:
                content = content[:257].rstrip() + "..."
            lines.append(f"- {label}: {content}")
        return "\n".join(lines)

    def _speaker_label(self, message: dict[str, Any], authored_core_by_message: dict[str, str]) -> str:
        message_id = str(message["id"])
        if str(message.get("role")) == "user":
            return "User"
        core = authored_core_by_message.get(message_id)
        if core:
            return f"{core} core AI"
        return str(message.get("role") or "message")

    def _active_content(self, message: dict[str, Any]) -> str:
        versions = message.get("versions") or []
        active_version_id = str(message.get("active_version_id") or "")
        for version in versions:
            if str(version.get("id")) == active_version_id:
                return str(version.get("content") or "")
        if versions:
            return str(versions[-1].get("content") or "")
        return ""

    def _create_system_card(
        self,
        slot: dict[str, Any],
        *,
        actor_id: str | None,
        request_id: str | None,
    ) -> dict[str, Any] | None:
        conversation_id = slot.get("source_conversation_id")
        source_range = slot.get("source_message_range") or {}
        branch_id = source_range.get("branch_id")
        if not conversation_id:
            return None
        source = slot.get("source_core_ai_type") or "source"
        target = slot.get("target_core_ai_type") or "target"
        count = int(source_range.get("message_count") or len(source_range.get("message_ids") or []))
        card_content = f"已将 {source} 最近 {count} 条相关消息总结给 {target}。\n\n{slot['summary_text']}"
        return ConversationService(self._settings).add_message(
            conversation_id=str(conversation_id),
            branch_id=str(branch_id) if branch_id else None,
            role="summary",
            content=card_content,
            author_type="system",
            actor_id=actor_id,
            request_id=request_id,
            metadata={
                "created_by_operation": "model_switch_summary.confirm",
                "summary_slot_id": slot["id"],
                "source_core_ai_type": source,
                "target_core_ai_type": target,
                "model_switch_summary": True,
            },
        )
