"""M09 deterministic Context Builder service with immutable records."""

from __future__ import annotations

import hashlib
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import (
    ContextBuildRequest,
    ContextBuildResult,
    IMPLEMENTED_SOURCES,
    STANDARD_SOURCES,
    STRATEGIES,
)
from private_ai_terminal.db.common import to_json_text
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.audit_log_service import AuditLogService
from private_ai_terminal.services.external_model_scope_service import ExternalModelScopeService
from private_ai_terminal.services.memory_service import MemoryService
from private_ai_terminal.services.model_instance_service import CORE_AI_BINDINGS, ModelInstanceService
from private_ai_terminal.services.mcp_service import MCPService
from private_ai_terminal.services.policy_service import PolicyService
from private_ai_terminal.services.private_notebook_service import PrivateNotebookService
from private_ai_terminal.services.public_memory_service import PublicMemoryService
from private_ai_terminal.services.reference_bridge_service import ReferenceBridgeService

ROLE_PRIORITY = {"system": 0, "user": 10, "assistant": 20, "summary": 30, "tool": 40}


class ContextBuilderService:
    """Builds the only provider-facing context and records immutable snapshots."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def build(self, request: ContextBuildRequest) -> ContextBuildResult:
        if request.strategy not in STRATEGIES:
            raise AppError("PTA-CONTEXT-1000", "Invalid context build strategy.", 400)
        if request.max_context_messages < 0 or request.max_context_messages > 500:
            raise AppError("PTA-CONTEXT-1001", "max_context_messages must be between 0 and 500.", 400)
        if request.token_budget is not None and request.token_budget < 0:
            raise AppError("PTA-CONTEXT-1002", "token_budget must be positive when provided.", 400)
        model_instance = ModelInstanceService(self._settings).get_model_instance(request.model_instance_id)
        requested_sources = tuple(dict.fromkeys(request.requested_sources or ("system_identity", "messages")))
        required_sources = tuple(dict.fromkeys(request.required_sources or ("system_identity", "messages")))
        unknown_sources = sorted(set(requested_sources).union(required_sources) - set(STANDARD_SOURCES))
        if unknown_sources:
            raise AppError("PTA-CONTEXT-1003", "Unknown context source requested.", 400)
        if request.strategy in {"summary_truncate", "combined_truncate"} and "compression_layer" not in requested_sources:
            requested_sources = (*requested_sources, "compression_layer")
            required_sources = (*required_sources, "compression_layer")
        try:
            return self._build_checked(
                request=request,
                model_instance=model_instance,
                requested_sources=requested_sources,
                required_sources=required_sources,
            )
        except AppError:
            raise
        except Exception as exc:
            raise AppError("PTA-CONTEXT-0500", "Context build failed.", 500, details={"reason": str(exc)[:120]}) from exc

    def get_record(self, record_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.context_builds is not None
            record = uow.context_builds.get_record(record_id)
            if record is not None:
                record["items"] = uow.context_builds.list_items(record_id)
                record["source_statuses"] = uow.context_builds.list_source_statuses(record_id)
            uow.commit()
        if record is None:
            raise AppError("PTA-CONTEXT-0404", "Context build record not found.", 404)
        return record

    def _build_checked(
        self,
        *,
        request: ContextBuildRequest,
        model_instance: dict[str, Any],
        requested_sources: tuple[str, ...],
        required_sources: tuple[str, ...],
    ) -> ContextBuildResult:
        branch, conversation, path_messages = self._load_branch_path(request)
        branch_id = str(branch["id"])
        space_id = request.space_id or str(conversation["space_id"])
        resolved_object_id = request.object_id or self._resolve_object_id(space_id)
        memory_mode = self._resolve_memory_mode(request, space_id)
        source_statuses = self._resolve_source_statuses(
            model_instance=model_instance,
            requested_sources=requested_sources,
            memory_mode=memory_mode,
            space_id=space_id,
            object_id=resolved_object_id,
        )
        denied_sources = [item for item in source_statuses if item["requested"] and item["status"] == "permission_denied"]
        unavailable_required = [
            item
            for item in source_statuses
            if item["source_type"] in required_sources and item["status"] in {"not_implemented", "unavailable", "failed"}
        ]
        if denied_sources:
            return self._record_failed_and_raise(
                request=request,
                branch_id=branch_id,
                space_id=space_id,
                model_instance=model_instance,
                source_statuses=source_statuses,
                error_code="PTA-CONTEXT-0403",
                error_message="Context source is denied for this model identity.",
            )
        if unavailable_required:
            return self._record_failed_and_raise(
                request=request,
                branch_id=branch_id,
                space_id=space_id,
                model_instance=model_instance,
                source_statuses=source_statuses,
                error_code="PTA-CONTEXT-1004",
                error_message="Required context source is unavailable.",
            )
        system_item = self._system_identity_item(model_instance)
        memory_items = self._memory_items(
            space_id=space_id,
            object_id=resolved_object_id,
            memory_mode=memory_mode,
            requested_sources=requested_sources,
            full_card_ids=set(request.metadata.get("memory_full_card_ids") or []),
        )
        query = self._public_memory_query(path_messages, request)
        public_memory_items = self._public_memory_items(
            query=query,
            model_instance=model_instance,
            memory_mode=memory_mode,
            requested_sources=requested_sources,
            request_id=request.request_id,
            limit=int(request.metadata.get("public_memory_limit") or 5),
        )
        private_notebook_items = self._private_notebook_items(
            query=str(request.metadata.get("private_notebook_query") or query),
            model_instance=model_instance,
            memory_mode=memory_mode,
            requested_sources=requested_sources,
            request_id=request.request_id,
            limit=int(request.metadata.get("private_notebook_limit") or 3),
        )
        reference_bridge_items = self._reference_bridge_items(
            target_space_id=space_id,
            target_object_id=resolved_object_id,
            model_instance=model_instance,
            requested_sources=requested_sources,
            requested_bridge_ids=list(request.metadata.get("reference_bridge_ids") or []),
            request_id=request.request_id,
            limit=int(request.metadata.get("reference_bridge_limit") or 20),
        )
        compression_items = self._compression_layer_items(
            requested_sources=requested_sources,
            compression_metadata=request.metadata.get("compression_layer") or request.metadata.get("compression_badge") or {},
        )
        model_switch_summary_items = self._model_switch_summary_items(
            conversation_id=request.conversation_id,
            target_core_ai_type=str(model_instance.get("core_ai_binding") or ""),
            model_instance=model_instance,
            requested_sources=requested_sources,
            limit=int(request.metadata.get("model_switch_summary_limit") or 5),
        )
        project_file_items = self._project_file_items(
            conversation_id=request.conversation_id,
            project_id=request.metadata.get("project_id"),
            requested_sources=requested_sources,
            requested_file_ids=list(request.metadata.get("project_file_ids") or []),
            limit=int(request.metadata.get("project_file_limit") or 5),
        )
        python_sandbox_items = self._python_sandbox_items(
            conversation_id=request.conversation_id,
            project_id=request.metadata.get("project_id"),
            requested_sources=requested_sources,
            requested_job_ids=list(request.metadata.get("python_sandbox_job_ids") or []),
            limit=int(request.metadata.get("python_sandbox_limit") or 5),
        )
        web_search_items = self._web_search_items(
            conversation_id=request.conversation_id,
            project_id=request.metadata.get("project_id"),
            requested_sources=requested_sources,
            requested_run_ids=list(request.metadata.get("search_run_ids") or []),
            limit=int(request.metadata.get("search_evidence_limit") or 5),
        )
        media_asset_items = self._media_asset_items(
            conversation_id=request.conversation_id,
            project_id=request.metadata.get("project_id"),
            requested_sources=requested_sources,
            requested_asset_ids=list(request.metadata.get("media_asset_ids") or []),
            requested_task_ids=list(request.metadata.get("media_task_ids") or []),
            limit=int(request.metadata.get("media_asset_limit") or 5),
        )
        mcp_tool_result_items = self._mcp_tool_result_items(
            conversation_id=request.conversation_id,
            project_id=request.metadata.get("project_id"),
            requested_sources=requested_sources,
            requested_invocation_ids=list(request.metadata.get("mcp_tool_invocation_ids") or []),
            limit=int(request.metadata.get("mcp_tool_result_limit") or 5),
        )
        state_digest_items = self._state_digest_items(
            space_id=space_id,
            object_id=resolved_object_id,
            model_instance=model_instance,
            requested_sources=requested_sources,
            requested_digest_ids=list(request.metadata.get("state_digest_ids") or []),
            limit=int(request.metadata.get("state_digest_limit") or 5),
        )
        corridor_note_items = self._corridor_note_items(
            model_instance=model_instance,
            requested_sources=requested_sources,
            requested_note_ids=list(request.metadata.get("corridor_note_ids") or []),
            limit=int(request.metadata.get("corridor_note_limit") or 7),
        )
        message_items = self._message_items(path_messages, model_instance)
        memory_like_items = [
            *memory_items,
            *public_memory_items,
            *private_notebook_items,
            *reference_bridge_items,
            *compression_items,
            *model_switch_summary_items,
            *project_file_items,
            *python_sandbox_items,
            *web_search_items,
            *media_asset_items,
            *mcp_tool_result_items,
            *state_digest_items,
            *corridor_note_items,
        ]
        selected_items = self._select_items(
            system_item=system_item,
            memory_items=memory_like_items,
            message_items=message_items,
            max_context_messages=request.max_context_messages,
            token_budget=request.token_budget,
            strategy=request.strategy,
        )
        all_items = [system_item, *memory_like_items, *message_items]
        included_items = [item for item in all_items if item["included"]]
        excluded_items = [item for item in all_items if not item["included"]]
        messages_for_provider = [
            {"role": str(item["role"]), "content": str(item["content_snapshot"])}
            for item in sorted(included_items, key=lambda item: int(item["sort_order"]))
        ]
        snapshot = {
            "conversation_id": request.conversation_id,
            "branch_id": branch_id,
            "trigger_message_id": request.trigger_message_id,
            "model_instance": self._model_snapshot(model_instance),
            "source_statuses": source_statuses,
            "items": self._snapshot_items(all_items),
        }
        plan = {
            "strategy": request.strategy,
            "max_context_messages": request.max_context_messages,
            "token_budget": request.token_budget,
            "requested_sources": list(requested_sources),
            "required_sources": list(required_sources),
            "included_item_refs": [item["item_ref"] for item in selected_items],
            "excluded_item_refs": [item["item_ref"] for item in excluded_items],
        }
        resolved_context = {
            "messages_for_provider": messages_for_provider,
            "included_count": len(included_items),
            "excluded_count": len(excluded_items),
        }
        snapshot_hash = self._hash(snapshot)
        plan_hash = self._hash(plan)
        resolved_hash = self._hash(resolved_context)
        context_badge_summary = self._badge_summary(
            request=request,
            model_instance=model_instance,
            included_items=included_items,
            source_statuses=source_statuses,
            estimated_tokens=sum(int(item["token_estimate"]) for item in included_items),
        )
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.context_builds is not None
            record = uow.context_builds.create_record(
                request_id=request.request_id,
                conversation_id=request.conversation_id,
                branch_id=branch_id,
                trigger_message_id=request.trigger_message_id,
                model_instance_id=str(model_instance["id"]),
                upstream_model_id=str(model_instance["upstream_model_id"]),
                user_display_name=str(model_instance["user_display_name"]),
                system_identity_type=str(model_instance["system_identity_type"]),
                core_ai_binding=model_instance.get("core_ai_binding"),
                runtime_role=str(model_instance["runtime_role"]),
                space_id=space_id,
                object_id=resolved_object_id,
                strategy=request.strategy,
                max_context_messages=request.max_context_messages,
                actual_context_messages=sum(1 for item in included_items if item["item_type"] == "message"),
                input_token_budget=request.token_budget,
                estimated_input_tokens=sum(int(item["token_estimate"]) for item in included_items),
                truncation_strategy=request.strategy,
                snapshot=snapshot,
                snapshot_hash=snapshot_hash,
                plan=plan,
                plan_hash=plan_hash,
                resolved_context=resolved_context,
                resolved_context_hash=resolved_hash,
                status="completed",
                metadata={"context_badge_summary": context_badge_summary},
            )
            record_id = str(record["id"])
            for source_status in source_statuses:
                uow.context_builds.create_source_status(context_build_record_id=record_id, **source_status)
            for order, item in enumerate(all_items):
                uow.context_builds.create_item(
                    context_build_record_id=record_id,
                    sort_order=order,
                    **self._persistable_item(item),
                )
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="context_build_log",
                action_type="context.build",
                event_name="context.build.completed.v1",
                actor_type="system",
                target_type="context_build_records",
                target_id=record_id,
                scope_space_id=space_id,
                risk_level="green",
                status="success",
                request_id=request.request_id,
                output_data=context_badge_summary,
                metadata={"snapshot_hash": snapshot_hash, "plan_hash": plan_hash},
            )
            included_memory = [item for item in included_items if item["item_type"] == "memory_card"]
            if included_memory:
                uow.audit_logs.insert_event(
                    log_type="memory_access_log",
                    action_type="memory.card.context_retrieve",
                    event_name="memory.card.context.retrieved.v1",
                    actor_type="system",
                    target_type="memory_cards",
                    scope_space_id=space_id,
                    object_id=resolved_object_id,
                    risk_level="green",
                    status="success",
                    request_id=request.request_id,
                    output_data={
                        "context_build_record_id": record_id,
                        "card_ids": [item["source_id"] for item in included_memory],
                        "delivery_modes": {item["source_id"]: item.get("metadata", {}).get("delivery_mode") for item in included_memory},
                    },
                )
            uow.commit()
        return ContextBuildResult(
            record_id=record_id,
            messages_for_provider=messages_for_provider,
            items_included=included_items,
            items_excluded=excluded_items,
            source_statuses=source_statuses,
            plan_hash=plan_hash,
            snapshot_hash=snapshot_hash,
            resolved_context_hash=resolved_hash,
            context_badge_summary=context_badge_summary,
        )

    def _record_failed_and_raise(
        self,
        *,
        request: ContextBuildRequest,
        branch_id: str,
        space_id: str | None,
        model_instance: dict[str, Any],
        source_statuses: list[dict[str, Any]],
        error_code: str,
        error_message: str,
    ) -> ContextBuildResult:
        snapshot = {
            "conversation_id": request.conversation_id,
            "branch_id": branch_id,
            "model_instance": self._model_snapshot(model_instance),
            "source_statuses": source_statuses,
            "failed_before_provider_call": True,
        }
        plan = {
            "strategy": request.strategy,
            "requested_sources": list(request.requested_sources),
            "required_sources": list(request.required_sources),
            "status": "failed",
        }
        resolved_context: dict[str, Any] = {"messages_for_provider": [], "failed": True}
        snapshot_hash = self._hash(snapshot)
        plan_hash = self._hash(plan)
        resolved_hash = self._hash(resolved_context)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.context_builds is not None
            record = uow.context_builds.create_record(
                request_id=request.request_id,
                conversation_id=request.conversation_id,
                branch_id=branch_id,
                trigger_message_id=request.trigger_message_id,
                model_instance_id=str(model_instance["id"]),
                upstream_model_id=str(model_instance["upstream_model_id"]),
                user_display_name=str(model_instance["user_display_name"]),
                system_identity_type=str(model_instance["system_identity_type"]),
                core_ai_binding=model_instance.get("core_ai_binding"),
                runtime_role=str(model_instance["runtime_role"]),
                space_id=space_id,
                object_id=request.object_id,
                strategy=request.strategy,
                max_context_messages=request.max_context_messages,
                actual_context_messages=0,
                input_token_budget=request.token_budget,
                estimated_input_tokens=0,
                truncation_strategy=request.strategy,
                snapshot=snapshot,
                snapshot_hash=snapshot_hash,
                plan=plan,
                plan_hash=plan_hash,
                resolved_context=resolved_context,
                resolved_context_hash=resolved_hash,
                status="failed",
                error_code=error_code,
                error_message=error_message,
                metadata={"failed_before_provider_call": True},
            )
            record_id = str(record["id"])
            for source_status in source_statuses:
                uow.context_builds.create_source_status(context_build_record_id=record_id, **source_status)
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="context_build_log",
                action_type="context.build",
                event_name="context.build.failed.v1",
                actor_type="system",
                target_type="context_build_records",
                target_id=record_id,
                scope_space_id=space_id,
                risk_level="red" if error_code == "PTA-CONTEXT-0403" else "yellow",
                status="blocked" if error_code == "PTA-CONTEXT-0403" else "failure",
                error_code=error_code,
                error_message=error_message,
                request_id=request.request_id,
                output_data={"source_statuses": source_statuses},
                metadata={"snapshot_hash": snapshot_hash, "plan_hash": plan_hash},
            )
            uow.commit()
        raise AppError(error_code, error_message, 403 if error_code == "PTA-CONTEXT-0403" else 409, details={"context_record_id": record_id})

    def _load_branch_path(self, request: ContextBuildRequest) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            conversation = uow.conversations.get_conversation(request.conversation_id)
            if conversation is None:
                raise AppError("PTA-CHAT-0404", "Conversation not found.", 404)
            branch_id = request.branch_id or str(conversation["active_branch_id"])
            branch = uow.conversations.get_branch(branch_id)
            if branch is None or str(branch["conversation_id"]) != request.conversation_id:
                raise AppError("PTA-CHAT-1002", "Branch does not belong to the conversation.", 400)
            messages = self._collect_branch_path_messages(uow, branch)
            enriched = [{**message, "versions": uow.conversations.list_versions(str(message["id"]))} for message in messages]
            uow.commit()
        return branch, conversation, enriched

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
                    for message in parent_messages:
                        messages.append(message)
                        if message["id"] == forked_from_message_id:
                            break
                else:
                    messages.extend(parent_messages)
        current_messages = uow.conversations.list_messages_for_branch(str(branch["conversation_id"]), str(branch["id"]))
        messages.extend(current_messages)
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for message in messages:
            message_id = str(message["id"])
            if message_id not in seen:
                seen.add(message_id)
                deduped.append(message)
        return deduped

    def _resolve_source_statuses(
        self,
        *,
        model_instance: dict[str, Any],
        requested_sources: tuple[str, ...],
        memory_mode: int = 0,
        space_id: str | None = None,
        object_id: str | None = None,
    ) -> list[dict[str, Any]]:
        statuses: list[dict[str, Any]] = []
        requested = set(requested_sources)
        identity_type = str(model_instance["system_identity_type"])
        for source in STANDARD_SOURCES:
            source_requested = source in requested
            implemented = source in IMPLEMENTED_SOURCES
            allowed = True
            status = "resolved" if source_requested and implemented else "skipped"
            available = source_requested and implemented
            reason = ""
            if source_requested and identity_type in {"room_external_model", "tool_model"}:
                allowed, reason = ExternalModelScopeService().is_source_allowed(
                    model_instance=model_instance,
                    source=source,
                    space_id=space_id,
                    object_id=object_id,
                )
                if not allowed:
                    available = False
                    status = "permission_denied"
                elif not implemented:
                    available = False
                    status = "not_implemented"
                    reason = "Source provider interface exists but is not implemented in this milestone."
            elif source_requested and source == "compression_layer" and identity_type == "compression_worker":
                allowed = False
                available = False
                status = "permission_denied"
                reason = "Compression workers cannot recursively read compression_layer context."
            elif source_requested and source in {"public_core_memory", "private_notebook", "model_switch_summary", "corridor_notes"} and identity_type != "core_ai":
                allowed = False
                available = False
                status = "permission_denied"
                reason = "Non-core model identities cannot read this source."
            elif source_requested and source in {"public_core_memory", "private_notebook"} and memory_mode < 3:
                available = False
                status = "skipped"
                reason = f"{source} requires memory_mode = 3."
            elif source_requested and not implemented:
                available = False
                status = "not_implemented"
                reason = "Source provider interface exists but is not implemented in this milestone."
            elif not source_requested:
                available = False
                status = "skipped"
                reason = "Source was not requested for this build."
            statuses.append(
                {
                    "source_type": source,
                    "provider_name": f"{source}_provider",
                    "requested": source_requested,
                    "available": available,
                    "implemented": implemented,
                    "allowed": allowed,
                    "status": status,
                    "reason": reason,
                    "metadata": {"memory_mode": memory_mode} if source in {"space_memory", "object_memory", "public_core_memory", "private_notebook"} else {},
                }
            )
        return statuses

    def _system_identity_item(self, model_instance: dict[str, Any]) -> dict[str, Any]:
        content = (
            "System identity: "
            f"system_identity_type={model_instance['system_identity_type']}; "
            f"core_ai_binding={model_instance.get('core_ai_binding') or 'none'}; "
            f"runtime_role={model_instance['runtime_role']}; "
            "identity is determined only by explicit binding, never by model name."
        )
        return {
            "item_ref": "system_identity",
            "item_type": "system_identity",
            "source_type": "system_identity",
            "source_id": str(model_instance["id"]),
            "source_version_id": None,
            "role": "system",
            "author_type": "system",
            "author_model_instance_id": str(model_instance["id"]),
            "content_snapshot": content,
            "content_hash": self._hash_text(content),
            "token_estimate": self._estimate_tokens(content),
            "priority": 0,
            "included": True,
            "excluded_reason": "",
            "sort_order": 0,
            "metadata": {"source": "system_identity"},
        }

    def _memory_items(
        self,
        *,
        space_id: str | None,
        object_id: str | None,
        memory_mode: int,
        requested_sources: tuple[str, ...],
        full_card_ids: set[str],
    ) -> list[dict[str, Any]]:
        if memory_mode <= 0 or not ({"space_memory", "object_memory"} & set(requested_sources)):
            return []
        try:
            payload = MemoryService(self._settings).context_cards_for_scope(
                space_id=space_id,
                object_id=object_id,
                memory_mode=memory_mode,
            )
        except AppError:
            return []
        items: list[dict[str, Any]] = []
        for index, card in enumerate(payload["cards"], start=1):
            source_type = "object_memory" if card["owner_scope"] == "object" else "space_memory"
            if source_type not in requested_sources:
                continue
            delivery_mode = "full_content" if str(card["id"]) in full_card_ids else "summary_only"
            content = self._memory_content(card, delivery_mode=delivery_mode)
            items.append(
                {
                    "item_ref": f"memory:{card['id']}:{delivery_mode}",
                    "item_type": "memory_card",
                    "source_type": source_type,
                    "source_id": str(card["id"]),
                    "source_version_id": str(card.get("version") or 1),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": int(card.get("priority") or 10),
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 5 + index,
                    "metadata": {
                        "source": source_type,
                        "memory_card_id": card["id"],
                        "owner_scope": card["owner_scope"],
                        "owner_space_id": card.get("owner_space_id"),
                        "owner_object_id": card.get("owner_object_id"),
                        "memory_status": card["status"],
                        "delivery_mode": delivery_mode,
                        "title_sent": True,
                        "summary_sent": True,
                        "full_content_sent": delivery_mode == "full_content",
                        "candidate_excluded_by_backend": False,
                    },
                }
            )
        return items

    def _public_memory_items(
        self,
        *,
        query: str,
        model_instance: dict[str, Any],
        memory_mode: int,
        requested_sources: tuple[str, ...],
        request_id: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        if "public_core_memory" not in requested_sources or memory_mode < 3:
            return []
        if str(model_instance.get("system_identity_type")) != "core_ai":
            return []
        try:
            payload = PublicMemoryService(self._settings).retrieve_for_context(
                query=query,
                model_instance_id=str(model_instance["id"]),
                memory_mode=memory_mode,
                limit=limit,
                request_id=request_id,
            )
        except AppError:
            return []
        items: list[dict[str, Any]] = []
        embedding_model = payload.get("embedding_model") or {}
        for index, result in enumerate(payload.get("results") or [], start=1):
            content = str(result.get("content") or "")
            items.append(
                {
                    "item_ref": f"public_core_memory:{result['memory_card_id']}:{result['chunk_id']}",
                    "item_type": "memory_card",
                    "source_type": "public_core_memory",
                    "source_id": str(result["memory_card_id"]),
                    "source_version_id": str(result.get("memory_card_version") or 1),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 7 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 8 + index,
                    "metadata": {
                        "source": "public_core_memory",
                        "memory_card_id": result["memory_card_id"],
                        "chunk_id": result["chunk_id"],
                        "chunk_type": result.get("chunk_type"),
                        "owner_scope": "public_core",
                        "memory_status": result.get("memory_status"),
                        "delivery_mode": result.get("delivery_mode"),
                        "retrieval_mode": payload.get("retrieval_mode"),
                        "retrieval_score": result.get("score"),
                        "score_kind": result.get("score_kind"),
                        "embedding_model_key": embedding_model.get("model_key"),
                        "embedding_model_status": embedding_model.get("status"),
                        "degraded": payload.get("degraded"),
                        "degraded_reason": payload.get("degraded_reason"),
                        "candidate_excluded_by_backend": False,
                        "conflict_status": result.get("conflict_status"),
                    },
                }
            )
        return items

    def _private_notebook_items(
        self,
        *,
        query: str,
        model_instance: dict[str, Any],
        memory_mode: int,
        requested_sources: tuple[str, ...],
        request_id: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        if "private_notebook" not in requested_sources or memory_mode < 3:
            return []
        if str(model_instance.get("system_identity_type")) != "core_ai":
            return []
        try:
            payload = PrivateNotebookService(self._settings).context_snippets_for_model(
                model_instance_id=str(model_instance["id"]),
                memory_mode=memory_mode,
                query=query,
                limit=limit,
                request_id=request_id,
            )
        except AppError:
            return []
        items: list[dict[str, Any]] = []
        for index, result in enumerate(payload.get("results") or [], start=1):
            notebook = result["notebook"]
            page = result["page"]
            blocks = result.get("blocks") or []
            content = self._private_notebook_content(notebook=notebook, page=page, blocks=blocks)
            block_ids = [str(block["id"]) for block in blocks]
            items.append(
                {
                    "item_ref": f"private_notebook:{page['id']}:page_summary",
                    "item_type": "private_notebook_page",
                    "source_type": "private_notebook",
                    "source_id": str(page["id"]),
                    "source_version_id": str(page.get("updated_at") or page.get("created_at") or "1"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 12 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 11 + index,
                    "metadata": {
                        "source": "private_notebook",
                        "notebook_id": notebook["id"],
                        "owner_core_ai_type": notebook["core_ai_type"],
                        "page_id": page["id"],
                        "block_ids": block_ids,
                        "delivery_mode": "summary_only",
                        "send_granularity": "page_summary_with_block_references",
                        "full_page_content_sent": False,
                        "full_notebook_sent": False,
                        "retrieval_mode": payload.get("retrieval_mode"),
                    },
                }
            )
        return items

    def _reference_bridge_items(
        self,
        *,
        target_space_id: str | None,
        target_object_id: str | None,
        model_instance: dict[str, Any],
        requested_sources: tuple[str, ...],
        requested_bridge_ids: list[str],
        request_id: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        if "reference_bridge" not in requested_sources:
            return []
        targets: list[tuple[str, str | None]] = []
        if target_space_id is not None:
            targets.append(("space", target_space_id))
        if target_object_id is not None and target_object_id != target_space_id:
            targets.append(("object", target_object_id))
        items: list[dict[str, Any]] = []
        for target_type, target_id in targets:
            try:
                resolved = ReferenceBridgeService(self._settings).resolve_for_context(
                    target_type=target_type,
                    target_id=target_id,
                    model_instance=model_instance,
                    requested_bridge_ids=requested_bridge_ids or None,
                    request_id=request_id,
                    limit=limit,
                )
            except AppError:
                resolved = []
            for index, result in enumerate(resolved, start=len(items) + 1):
                bridge = result["bridge"]
                content = str(result["content"])
                items.append(
                    {
                        "item_ref": f"reference_bridge:{bridge['id']}:{bridge['snapshot_hash']}",
                        "item_type": "reference_bridge",
                        "source_type": "reference_bridge",
                        "source_id": str(bridge["id"]),
                        "source_version_id": str(bridge["snapshot_hash"]),
                        "role": "system",
                        "author_type": "system",
                        "author_model_instance_id": None,
                        "content_snapshot": content,
                        "content_hash": self._hash_text(content),
                        "token_estimate": self._estimate_tokens(content),
                        "priority": 14 + index,
                        "included": True,
                        "excluded_reason": "",
                        "sort_order": 14 + index,
                        "metadata": {
                            "source": "reference_bridge",
                            "bridge_id": bridge["id"],
                            "source_type": bridge["source_type"],
                            "source_id": bridge.get("source_id"),
                            "target_type": bridge["target_type"],
                            "target_id": bridge.get("target_id"),
                            "direction": bridge["direction"],
                            "granularity": bridge["granularity"],
                            "send_granularity": bridge["granularity"],
                            "snapshot_hash": bridge["snapshot_hash"],
                            "snapshot_created_at": bridge["snapshot_created_at"],
                            "lifecycle": bridge["lifecycle"],
                            "auto_update": bridge["auto_update"],
                            "writeback_policy": bridge["writeback_policy"],
                            "depth": result.get("depth", 1),
                        },
                    }
                )
        return items

    def _compression_layer_items(
        self,
        *,
        requested_sources: tuple[str, ...],
        compression_metadata: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if "compression_layer" not in requested_sources or not isinstance(compression_metadata, dict):
            return []
        content = str(
            compression_metadata.get("compressed_context_for_main_model")
            or compression_metadata.get("summary")
            or compression_metadata.get("content")
            or ""
        ).strip()
        if not content:
            return []
        task_id = str(compression_metadata.get("compression_task_record_id") or compression_metadata.get("task_id") or "inline")
        return [
            {
                "item_ref": f"compression_layer:{task_id}",
                "item_type": "compression_layer",
                "source_type": "compression_layer",
                "source_id": task_id,
                "source_version_id": compression_metadata.get("output_hash"),
                "role": "system",
                "author_type": "system",
                "author_model_instance_id": compression_metadata.get("compression_model_instance_id"),
                "content_snapshot": "Compressed context for main model:\n" + content,
                "content_hash": self._hash_text(content),
                "token_estimate": self._estimate_tokens(content),
                "priority": 16,
                "included": not bool(compression_metadata.get("downgraded", False)),
                "excluded_reason": "compression_downgraded" if bool(compression_metadata.get("downgraded", False)) else "",
                "sort_order": 16,
                "metadata": {
                    "source": "compression_layer",
                    "compression_task_record_id": task_id,
                    "runtime_role": compression_metadata.get("runtime_role"),
                    "input_tokens": compression_metadata.get("input_tokens") or compression_metadata.get("input_token_estimate"),
                    "output_tokens": compression_metadata.get("output_tokens") or compression_metadata.get("output_token_estimate"),
                    "saved_tokens": compression_metadata.get("saved_tokens") or compression_metadata.get("saved_token_estimate"),
                    "downgraded": bool(compression_metadata.get("downgraded", False)),
                    "downgrade_reason": compression_metadata.get("downgrade_reason", ""),
                    "json_repaired": bool(compression_metadata.get("json_repaired", False)),
                    "timeout": bool(compression_metadata.get("timeout", False)),
                },
            }
        ]



    def _state_digest_items(
        self,
        *,
        space_id: str | None,
        object_id: str | None,
        model_instance: dict[str, Any],
        requested_sources: tuple[str, ...],
        requested_digest_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "state_digest" not in requested_sources:
            return []
        core_binding = model_instance.get("core_ai_binding") if model_instance.get("system_identity_type") == "core_ai" else None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            digests: list[dict[str, Any]] = []
            if requested_digest_ids:
                for digest_id in requested_digest_ids[: max(1, min(limit, 20))]:
                    try:
                        digest = uow.alive_memory.require_state_digest(str(digest_id))
                    except KeyError:
                        continue
                    if digest.get("status") == "active":
                        digests.append(digest)
            else:
                if core_binding:
                    digests.extend(
                        uow.alive_memory.list_state_digests(
                            owner_type="core_ai",
                            owner_id=str(core_binding),
                            core_ai_binding=str(core_binding),
                            status="active",
                            limit=max(1, min(limit, 20)),
                        )
                    )
                if space_id:
                    digests.extend(
                        uow.alive_memory.list_state_digests(
                            owner_type="space",
                            owner_id=space_id,
                            status="active",
                            limit=max(1, min(limit, 20)),
                        )
                    )
                if object_id:
                    digests.extend(
                        uow.alive_memory.list_state_digests(
                            owner_type="object",
                            owner_id=object_id,
                            status="active",
                            limit=max(1, min(limit, 20)),
                        )
                    )
            uow.commit()
        deduped: list[dict[str, Any]] = []
        seen: set[str] = set()
        for digest in digests:
            digest_id = str(digest["id"])
            if digest_id in seen:
                continue
            seen.add(digest_id)
            deduped.append(digest)
        result: list[dict[str, Any]] = []
        for index, digest in enumerate(deduped[: max(1, min(limit, 20))], start=1):
            content = (
                f"State digest: {digest['title']}\n"
                f"Type: {digest['digest_type']}; owner={digest['owner_type']}:{digest['owner_id']}; status={digest['status']}.\n"
                "Boundary: M30 state_digest is derived context, not a formal fact and not a memory promotion.\n"
                f"Content: {digest['content_text']}"
            )
            result.append(
                {
                    "item_ref": f"state_digest:{digest['id']}",
                    "item_type": "state_digest",
                    "source_type": "state_digest",
                    "source_id": str(digest["id"]),
                    "source_version_id": str(digest.get("updated_at") or digest.get("created_at") or "active"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": digest.get("generated_by_model_instance_id"),
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 35 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 35 + index,
                    "metadata": {
                        "source": "state_digest",
                        "state_digest_id": str(digest["id"]),
                        "digest_type": digest.get("digest_type"),
                        "owner_type": digest.get("owner_type"),
                        "owner_id": digest.get("owner_id"),
                        "derived_not_fact": True,
                    },
                }
            )
        return result

    def _corridor_note_items(
        self,
        *,
        model_instance: dict[str, Any],
        requested_sources: tuple[str, ...],
        requested_note_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "corridor_notes" not in requested_sources:
            return []
        if model_instance.get("system_identity_type") != "core_ai" or not model_instance.get("core_ai_binding"):
            return []
        core_binding = str(model_instance["core_ai_binding"])
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.alive_memory is not None
            notes: list[dict[str, Any]] = []
            if requested_note_ids:
                for note_id in requested_note_ids[: max(1, min(limit, 20))]:
                    try:
                        note = uow.alive_memory.require_corridor_note(str(note_id))
                    except KeyError:
                        continue
                    if note.get("status") == "active" and note.get("core_ai_binding") == core_binding:
                        notes.append(note)
            else:
                notes = uow.alive_memory.list_corridor_notes(
                    core_ai_binding=core_binding,
                    status="active",
                    limit=max(1, min(limit, 20)),
                )
            uow.commit()
        result: list[dict[str, Any]] = []
        for index, note in enumerate(notes[: max(1, min(limit, 20))], start=1):
            content = (
                f"Corridor note for {core_binding}: {note['note_type']} / importance {note['importance']}\n"
                "Boundary: M30 corridor_notes are private to this core_ai_binding and are derived handoff context, not formal facts.\n"
                f"Note: {note['note_text']}"
            )
            result.append(
                {
                    "item_ref": f"corridor_note:{note['id']}",
                    "item_type": "corridor_note",
                    "source_type": "corridor_notes",
                    "source_id": str(note["id"]),
                    "source_version_id": str(note.get("created_at") or "active"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 40 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 40 + index,
                    "metadata": {
                        "source": "corridor_notes",
                        "corridor_note_id": str(note["id"]),
                        "core_ai_binding": core_binding,
                        "core_private": True,
                        "derived_not_fact": True,
                    },
                }
            )
        return result


    def _mcp_tool_result_items(
        self,
        *,
        conversation_id: str,
        project_id: str | None,
        requested_sources: tuple[str, ...],
        requested_invocation_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "mcp_tool_results" not in requested_sources:
            return []
        try:
            invocations = MCPService(self._settings).context_invocations(
                project_id=project_id,
                conversation_id=conversation_id,
                invocation_ids=requested_invocation_ids,
                limit=limit,
            )
        except AppError:
            return []
        items: list[dict[str, Any]] = []
        for index, invocation in enumerate(invocations, start=1):
            invocation_id = str(invocation["id"])
            content = (
                f"MCP tool result: {invocation['tool_name']}\n"
                f"Status: {invocation['status']}; confirmed_by_user={invocation['confirmed_by_user']}\n"
                f"Result: {invocation.get('result_text') or ''}\n"
                "Boundary: MCP tool output does not grant extra file, memory, Notebook, Project, or OS permissions. "
                "Only this confirmed result text entered context."
            )
            items.append(
                {
                    "item_ref": f"mcp_tool_results:{invocation_id}",
                    "item_type": "mcp_tool_result",
                    "source_type": "mcp_tool_results",
                    "source_id": invocation_id,
                    "source_version_id": None,
                    "role": "tool",
                    "author_type": "tool",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 31 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 31 + index,
                    "metadata": {
                        "source": "mcp_tool_results",
                        "mcp_tool_invocation_id": invocation_id,
                        "server_id": invocation.get("server_id"),
                        "tool_name": invocation.get("tool_name"),
                        "requires_user_confirmation": True,
                        "permission_grant": False,
                    },
                }
            )
        return items

    def _media_asset_items(
        self,
        *,
        conversation_id: str,
        project_id: str | None,
        requested_sources: tuple[str, ...],
        requested_asset_ids: list[str],
        requested_task_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "media_assets" not in requested_sources:
            return []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.media_assets is not None
            assert uow.media_tasks is not None
            assets: list[dict[str, Any]] = []
            task_assets: list[dict[str, Any]] = []
            if requested_asset_ids:
                for asset_id in requested_asset_ids[: max(1, min(limit, 20))]:
                    asset = uow.media_assets.get(str(asset_id))
                    if asset is not None and (asset.get("context_enabled") is True or asset_id in requested_asset_ids):
                        assets.append(asset)
            else:
                if project_id is not None:
                    assets.extend(
                        uow.media_assets.list(
                            project_id=project_id,
                            context_enabled=True,
                            limit=max(1, min(limit, 20)),
                        )
                    )
                assets.extend(
                    uow.media_assets.list(
                        conversation_id=conversation_id,
                        context_enabled=True,
                        limit=max(1, min(limit, 20)),
                    )
                )
            if requested_task_ids:
                for task_id in requested_task_ids[: max(1, min(limit, 20))]:
                    task = uow.media_tasks.get(str(task_id))
                    if task is None or task.get("status") != "succeeded" or task.get("confirmed_by_user") is not True:
                        continue
                    if task.get("output_asset_id"):
                        asset = uow.media_assets.get(str(task["output_asset_id"]))
                        if asset is not None:
                            task_assets.append(asset)
            uow.commit()
        deduped: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in [*task_assets, *assets]:
            asset_id = str(item["id"])
            if asset_id in seen:
                continue
            seen.add(asset_id)
            deduped.append(item)
        result: list[dict[str, Any]] = []
        for index, item in enumerate(deduped[: max(1, min(limit, 20))], start=1):
            content = (
                f"Media asset: {item['display_name']}\n"
                f"Kind: {item['asset_kind']}; mime={item.get('mime_type') or 'unknown'}; size={item.get('size_bytes') or 0} bytes.\n"
                "Boundary: M28 media assets enter context only through Context Builder media_assets source; raw image/audio binary was not sent.\n"
                f"Summary: {item.get('content_summary') or 'no summary'}\n"
                f"Excerpt or transcript: {item.get('text_excerpt') or 'no excerpt'}"
            )
            result.append(
                {
                    "item_ref": f"media_asset:{item['id']}",
                    "item_type": "media_asset",
                    "source_type": "media_assets",
                    "source_id": str(item["id"]),
                    "source_version_id": str(item.get("updated_at") or item.get("created_at") or "registered"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 30 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 30 + index,
                    "metadata": {
                        "source": "media_assets",
                        "media_asset_id": str(item["id"]),
                        "asset_kind": item.get("asset_kind"),
                        "project_id": item.get("project_id"),
                        "conversation_id": item.get("conversation_id"),
                        "context_enabled": bool(item.get("context_enabled")),
                        "raw_binary_sent": False,
                    },
                }
            )
        return result


    def _web_search_items(
        self,
        *,
        conversation_id: str,
        project_id: str | None,
        requested_sources: tuple[str, ...],
        requested_run_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "web_search" not in requested_sources:
            return []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.search_runs is not None
            assert uow.search_evidence_items is not None
            runs: list[dict[str, Any]] = []
            if requested_run_ids:
                for run_id in requested_run_ids[: max(1, min(limit, 20))]:
                    run = uow.search_runs.get(str(run_id))
                    if run is not None and run.get("status") == "succeeded" and run.get("confirmed_by_user") is True:
                        runs.append(run)
            else:
                if project_id is not None:
                    runs.extend(
                        uow.search_runs.list(
                            project_id=project_id,
                            status="succeeded",
                            limit=max(1, min(limit, 20)),
                        )
                    )
                runs.extend(
                    uow.search_runs.list(
                        conversation_id=conversation_id,
                        status="succeeded",
                        limit=max(1, min(limit, 20)),
                    )
                )
            items_by_run = {str(run["id"]): uow.search_evidence_items.list_by_run(str(run["id"])) for run in runs}
            uow.commit()
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, run in enumerate(runs[: max(1, min(limit, 20))], start=1):
            run_id = str(run["id"])
            if run_id in seen:
                continue
            seen.add(run_id)
            items = items_by_run.get(run_id, [])
            source_lines = []
            for item in items[:5]:
                title = str(item.get("title") or "Untitled")
                url = str(item.get("url") or "no url")
                snippet = str(item.get("snippet") or "")
                source_lines.append(f"- {title} ({url}): {snippet}")
            content = (
                f"Confirmed search evidence pack for query: {run['query_text']}\n"
                "Boundary: only user-confirmed search evidence enters context; the search layer does not produce the final answer or make permission decisions.\n"
                f"Summary:\n{run.get('summary_text') or 'no summary'}\n"
                f"Sources:\n" + ("\n".join(source_lines) if source_lines else "no sources")
            )
            result.append(
                {
                    "item_ref": f"web_search:{run_id}",
                    "item_type": "search_evidence_pack",
                    "source_type": "web_search",
                    "source_id": run_id,
                    "source_version_id": str(run.get("finished_at") or run.get("updated_at") or "confirmed"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 26 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 26 + index,
                    "metadata": {
                        "source": "web_search",
                        "search_run_id": run_id,
                        "project_id": run.get("project_id"),
                        "conversation_id": run.get("conversation_id"),
                        "query_text": run.get("query_text"),
                        "source_count": run.get("source_count"),
                        "confirmed_by_user": bool(run.get("confirmed_by_user")),
                        "final_answer_generated_by_search_layer": False,
                    },
                }
            )
        return result


    def _python_sandbox_items(
        self,
        *,
        conversation_id: str,
        project_id: str | None,
        requested_sources: tuple[str, ...],
        requested_job_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "python_sandbox" not in requested_sources:
            return []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.python_sandbox_jobs is not None
            assert uow.python_sandbox_files is not None
            jobs: list[dict[str, Any]] = []
            if requested_job_ids:
                for job_id in requested_job_ids[: max(1, min(limit, 20))]:
                    job = uow.python_sandbox_jobs.get(str(job_id))
                    if job is not None and job.get("status") in {"succeeded", "failed", "timeout"}:
                        jobs.append(job)
            else:
                jobs.extend(
                    uow.python_sandbox_jobs.list(
                        project_id=project_id,
                        conversation_id=conversation_id,
                        status="succeeded",
                        limit=max(1, min(limit, 20)),
                    )
                )
            files_by_job = {str(job["id"]): uow.python_sandbox_files.list_by_job(str(job["id"])) for job in jobs}
            uow.commit()
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, job in enumerate(jobs[: max(1, min(limit, 20))], start=1):
            job_id = str(job["id"])
            if job_id in seen:
                continue
            seen.add(job_id)
            files = files_by_job.get(job_id, [])
            output_names = ", ".join(str(item.get("display_name")) for item in files[:5]) or "none"
            content = (
                f"Python sandbox result: {job['title']}\n"
                f"Status: {job['status']}; exit_code={job.get('exit_code')}.\n"
                "Boundary: only user-confirmed sandbox results enter context; raw host filesystem and environment were not sent.\n"
                f"Stdout: {job.get('stdout_text') or 'empty'}\n"
                f"Stderr: {job.get('stderr_text') or 'empty'}\n"
                f"Generated files: {output_names}"
            )
            result.append(
                {
                    "item_ref": f"python_sandbox:{job_id}",
                    "item_type": "python_sandbox_result",
                    "source_type": "python_sandbox",
                    "source_id": job_id,
                    "source_version_id": str(job.get("finished_at") or job.get("updated_at") or "executed"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 22 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 22 + index,
                    "metadata": {
                        "source": "python_sandbox",
                        "python_sandbox_job_id": job_id,
                        "project_id": job.get("project_id"),
                        "conversation_id": job.get("conversation_id"),
                        "status": job.get("status"),
                        "exit_code": job.get("exit_code"),
                        "output_file_count": len(files),
                        "requires_user_confirmation": True,
                    },
                }
            )
        return result

    def _project_file_items(
        self,
        *,
        conversation_id: str,
        project_id: str | None,
        requested_sources: tuple[str, ...],
        requested_file_ids: list[str],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "project_files" not in requested_sources:
            return []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.project_files is not None
            assert uow.project_conversation_links is not None
            resolved_project_id = project_id
            if resolved_project_id is None:
                link = uow.project_conversation_links.get_by_conversation(conversation_id)
                resolved_project_id = str(link["project_id"]) if link else None
            files: list[dict[str, Any]] = []
            if requested_file_ids:
                for file_id in requested_file_ids[: max(1, min(limit, 20))]:
                    file_item = uow.project_files.get(str(file_id))
                    if file_item is not None:
                        files.append(file_item)
            else:
                if resolved_project_id is not None:
                    files.extend(
                        uow.project_files.list(
                            project_id=resolved_project_id,
                            context_enabled=True,
                            limit=max(1, min(limit, 20)),
                        )
                    )
                files.extend(
                    uow.project_files.list(
                        conversation_id=conversation_id,
                        context_enabled=True,
                        limit=max(1, min(limit, 20)),
                    )
                )
            uow.commit()
        deduped: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in files:
            file_id = str(item["id"])
            if file_id in seen:
                continue
            seen.add(file_id)
            deduped.append(item)
        result: list[dict[str, Any]] = []
        for index, item in enumerate(deduped[: max(1, min(limit, 20))], start=1):
            content = (
                f"Project file: {item['display_name']}\n"
                f"Kind: {item['file_kind']}; mime={item['mime_type'] or 'unknown'}; size={item['size_bytes']} bytes.\n"
                "Boundary: file entered context through Context Builder project_files source; raw binary was not sent.\n"
                f"Summary: {item.get('content_summary') or 'no summary'}\n"
                f"Excerpt: {item.get('text_excerpt') or 'no text excerpt'}"
            )
            result.append(
                {
                    "item_ref": f"project_file:{item['id']}",
                    "item_type": "project_file",
                    "source_type": "project_files",
                    "source_id": str(item["id"]),
                    "source_version_id": str(item.get("updated_at") or item.get("created_at") or "registered"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 17 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 17 + index,
                    "metadata": {
                        "source": "project_files",
                        "project_file_id": item["id"],
                        "project_id": item.get("project_id"),
                        "conversation_id": item.get("conversation_id"),
                        "file_kind": item.get("file_kind"),
                        "storage_status": item.get("storage_status"),
                        "context_enabled": item.get("context_enabled"),
                        "raw_binary_sent": False,
                    },
                }
            )
        return result

    def _model_switch_summary_items(
        self,
        *,
        conversation_id: str,
        target_core_ai_type: str,
        model_instance: dict[str, Any],
        requested_sources: tuple[str, ...],
        limit: int,
    ) -> list[dict[str, Any]]:
        if "model_switch_summary" not in requested_sources:
            return []
        if str(model_instance.get("system_identity_type")) != "core_ai" or target_core_ai_type not in {"gemini", "gpt", "claude", "grok"}:
            return []
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.third_person_summary_slots is not None
            slots = uow.third_person_summary_slots.list_confirmed_model_switch_for_target(
                conversation_id=conversation_id,
                target_core_ai_type=target_core_ai_type,
                limit=max(1, min(limit, 20)),
            )
            uow.commit()
        items: list[dict[str, Any]] = []
        for index, slot in enumerate(reversed(slots), start=1):
            content = (
                f"Confirmed third-person model switch summary for {target_core_ai_type}.\n"
                f"Source core AI: {slot.get('source_core_ai_type')}.\n"
                "Boundary: raw source-model messages were not sent; only this user-confirmed summary is allowed.\n"
                f"Summary:\n{slot.get('summary_text') or ''}"
            )
            items.append(
                {
                    "item_ref": f"model_switch_summary:{slot['id']}",
                    "item_type": "model_switch_summary",
                    "source_type": "model_switch_summary",
                    "source_id": str(slot["id"]),
                    "source_version_id": str(slot.get("confirmed_at") or slot.get("created_at") or "confirmed"),
                    "role": "system",
                    "author_type": "system",
                    "author_model_instance_id": None,
                    "content_snapshot": content,
                    "content_hash": self._hash_text(content),
                    "token_estimate": self._estimate_tokens(content),
                    "priority": 15 + index,
                    "included": True,
                    "excluded_reason": "",
                    "sort_order": 15 + index,
                    "metadata": {
                        "source": "model_switch_summary",
                        "summary_slot_id": slot["id"],
                        "source_core_ai_type": slot.get("source_core_ai_type"),
                        "target_core_ai_type": slot.get("target_core_ai_type"),
                        "confirmed_by_user": slot.get("confirmed_by_user"),
                        "confirmed_at": slot.get("confirmed_at"),
                        "raw_cross_core_messages_sent": False,
                    },
                }
            )
        return items

    def _private_notebook_content(
        self,
        *,
        notebook: dict[str, Any],
        page: dict[str, Any],
        blocks: list[dict[str, Any]],
    ) -> str:
        lines = [
            f"Private Notebook ({notebook['core_ai_type']}): {page['title']}",
            f"Page summary: {page['summary'] or 'no summary'}",
            "Full page content: not sent; summary/block-reference mode.",
        ]
        for block in blocks:
            block_summary = str(block.get("summary") or "").strip()
            if not block_summary:
                block_summary = str(block.get("content") or "")[:160]
            lines.append(f"Block reference {block['id']}: {block_summary}")
        return "\n".join(lines)

    def _public_memory_query(self, path_messages: list[dict[str, Any]], request: ContextBuildRequest) -> str:
        explicit = request.metadata.get("public_memory_query")
        if explicit:
            return str(explicit)
        for message in reversed(path_messages):
            if str(message.get("role")) != "user":
                continue
            versions = message.get("versions") or []
            active_version_id = str(message.get("active_version_id") or "")
            active = next((version for version in versions if str(version.get("id")) == active_version_id), None)
            if active is not None:
                return str(active.get("content") or "")
        return ""

    def _memory_content(self, card: dict[str, Any], *, delivery_mode: str) -> str:
        lines = [
            f"Local memory ({card['owner_scope']}): {card['title']}",
            f"Summary: {card['summary']}",
        ]
        tags = card.get("tags") or []
        if tags:
            lines.append("Tags: " + ", ".join(str(tag) for tag in tags))
        if delivery_mode == "full_content" and card.get("content"):
            lines.append("Full content: " + str(card["content"]))
        else:
            lines.append("Full content: not sent; summary_only mode.")
        return "\n".join(lines)

    def _resolve_memory_mode(self, request: ContextBuildRequest, space_id: str | None) -> int:
        raw = request.metadata.get("memory_mode")
        if raw is not None:
            try:
                return max(0, min(int(raw), 3))
            except (TypeError, ValueError):
                return 0
        if not space_id:
            return 0
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.spaces is not None
            space = uow.spaces.get(space_id)
            uow.commit()
        if not space:
            return 0
        return int(space.get("default_memory_mode") or 0)

    def _resolve_object_id(self, space_id: str | None) -> str | None:
        if not space_id:
            return None
        try:
            scope = MemoryService(self._settings).resolve_scope(space_id=space_id)
        except AppError:
            return None
        obj = scope.get("current_object")
        return str(obj["id"]) if obj else None

    def _message_items(self, path_messages: list[dict[str, Any]], model_instance: dict[str, Any]) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        target_binding = model_instance.get("core_ai_binding")
        for index, message in enumerate(path_messages, start=1):
            active_version_id = str(message["active_version_id"])
            versions = sorted(message.get("versions", []), key=lambda item: int(item["version_number"]))
            active_version = next((version for version in versions if str(version["id"]) == active_version_id), None)
            if active_version is None:
                continue
            message_reason = self._message_excluded_reason(message, target_binding)
            included = message_reason == ""
            items.append(self._message_item(message, active_version, index, included=included, excluded_reason=message_reason))
            for version in versions:
                if str(version["id"]) == active_version_id:
                    continue
                items.append(
                    self._message_item(
                        message,
                        version,
                        index,
                        included=False,
                        excluded_reason="old_message_version_not_selected",
                    )
                )
        return items

    def _message_item(
        self,
        message: dict[str, Any],
        version: dict[str, Any],
        index: int,
        *,
        included: bool,
        excluded_reason: str,
    ) -> dict[str, Any]:
        content = str(version["content"])
        role = str(message["role"])
        return {
            "item_ref": f"message:{message['id']}:{version['id']}",
            "item_type": "message",
            "source_type": "messages",
            "source_id": str(message["id"]),
            "source_version_id": str(version["id"]),
            "role": role,
            "author_type": str(message["author_type"]),
            "author_model_instance_id": message.get("author_model_instance_id"),
            "content_snapshot": content,
            "content_hash": self._hash_text(content),
            "token_estimate": self._estimate_tokens(content),
            "priority": ROLE_PRIORITY.get(role, 100),
            "included": included,
            "excluded_reason": excluded_reason,
            "sort_order": index * 10,
            "metadata": {
                "message_created_at": message["created_at"],
                "version_number": version["version_number"],
                "is_active_version": str(version["id"]) == str(message["active_version_id"]),
            },
        }

    def _message_excluded_reason(self, message: dict[str, Any], target_binding: str | None) -> str:
        if str(message["role"]) != "assistant":
            return ""
        author_model_instance_id = message.get("author_model_instance_id")
        if not author_model_instance_id:
            return ""
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            author_model = uow.model_instances.get(str(author_model_instance_id))
            uow.commit()
        if author_model is None:
            return "author_model_instance_missing"
        author_identity = str(author_model["system_identity_type"])
        if author_identity != "core_ai":
            return f"{author_identity}_raw_message_not_allowed"
        if author_model.get("core_ai_binding") != target_binding:
            return "other_core_ai_raw_message"
        return ""

    def _select_items(
        self,
        *,
        system_item: dict[str, Any],
        memory_items: list[dict[str, Any]],
        message_items: list[dict[str, Any]],
        max_context_messages: int,
        token_budget: int | None,
        strategy: str,
    ) -> list[dict[str, Any]]:
        active_messages = [item for item in message_items if item["included"]]
        selected_message_refs = {item["item_ref"] for item in active_messages[-max_context_messages:]} if max_context_messages else set()
        selected_memory_refs = {item["item_ref"] for item in memory_items if item["included"]}
        selected_refs = {system_item["item_ref"], *selected_memory_refs, *selected_message_refs}
        running_tokens = 0
        for item in [system_item, *memory_items, *message_items]:
            if item["item_ref"] not in selected_refs:
                if item["included"]:
                    item["included"] = False
                    item["excluded_reason"] = "direct_context_window_truncated" if strategy == "direct_truncate" else "recent_n_window_truncated"
                continue
            running_tokens += int(item["token_estimate"])
            if token_budget is not None and running_tokens > token_budget and item["item_type"] != "system_identity":
                item["included"] = False
                item["excluded_reason"] = "over_token_budget"
        return [item for item in [system_item, *memory_items, *message_items] if item["included"]]

    def _badge_summary(
        self,
        *,
        request: ContextBuildRequest,
        model_instance: dict[str, Any],
        included_items: list[dict[str, Any]],
        source_statuses: list[dict[str, Any]],
        estimated_tokens: int,
    ) -> dict[str, Any]:
        actual_messages = sum(1 for item in included_items if item["item_type"] == "message")
        count_by_source = {source: 0 for source in STANDARD_SOURCES}
        for item in included_items:
            count_by_source[str(item["source_type"])] = count_by_source.get(str(item["source_type"]), 0) + 1
        identity_type = str(model_instance.get("system_identity_type") or "")
        compression_items = [item for item in included_items if item["source_type"] == "compression_layer"]
        compression_meta = compression_items[0].get("metadata", {}) if compression_items else (request.metadata.get("compression_badge") or request.metadata.get("compression_layer") or {})
        return {
            "model_instance_id": model_instance.get("id"),
            "upstream_model_id": model_instance.get("upstream_model_id"),
            "user_display_name": model_instance.get("user_display_name"),
            "system_identity_type": identity_type,
            "core_ai_binding": model_instance.get("core_ai_binding"),
            "runtime_role": model_instance.get("runtime_role"),
            "owner_scope_type": model_instance.get("owner_scope_type"),
            "messages": f"{actual_messages}/{request.max_context_messages}",
            "space_memory_count": count_by_source.get("space_memory", 0),
            "object_memory_count": count_by_source.get("object_memory", 0),
            "public_memory_count": count_by_source.get("public_core_memory", 0),
            "private_notebook_count": count_by_source.get("private_notebook", 0),
            "reference_bridge_count": count_by_source.get("reference_bridge", 0),
            "tool_result_count": count_by_source.get("tool_results", 0),
            "compression_used": any(item["source_type"] == "compression_layer" and item["status"] == "resolved" for item in source_statuses),
            "compression_input_tokens": compression_meta.get("input_tokens") or compression_meta.get("input_token_estimate") or 0,
            "compression_output_tokens": compression_meta.get("output_tokens") or compression_meta.get("output_token_estimate") or 0,
            "compression_saved_tokens": compression_meta.get("saved_tokens") or compression_meta.get("saved_token_estimate") or 0,
            "model_switch_summary_count": count_by_source.get("model_switch_summary", 0),
            "model_switch_summary_used": count_by_source.get("model_switch_summary", 0) > 0,
            "project_file_count": count_by_source.get("project_files", 0),
            "project_files_used": count_by_source.get("project_files", 0) > 0,
            "python_sandbox_count": count_by_source.get("python_sandbox", 0),
            "python_sandbox_used": count_by_source.get("python_sandbox", 0) > 0,
            "web_search_count": count_by_source.get("web_search", 0),
            "web_search_used": count_by_source.get("web_search", 0) > 0,
            "media_asset_count": count_by_source.get("media_assets", 0),
            "media_assets_used": count_by_source.get("media_assets", 0) > 0,
            "media_count": count_by_source.get("media_assets", 0),
            "media_used": count_by_source.get("media_assets", 0) > 0,
            "mcp_tool_result_count": count_by_source.get("mcp_tool_results", 0),
            "mcp_tool_results_used": count_by_source.get("mcp_tool_results", 0) > 0,
            "mcp_count": count_by_source.get("mcp_tool_results", 0),
            "mcp_used": count_by_source.get("mcp_tool_results", 0) > 0,
            "state_digest_count": count_by_source.get("state_digest", 0),
            "state_digest_used": count_by_source.get("state_digest", 0) > 0,
            "corridor_note_count": count_by_source.get("corridor_notes", 0),
            "corridor_notes_used": count_by_source.get("corridor_notes", 0) > 0,
            "alive_memory_used": count_by_source.get("state_digest", 0) > 0 or count_by_source.get("corridor_notes", 0) > 0,
            "compression_downgraded": bool(compression_meta.get("downgraded", False)),
            "compression_downgrade_reason": compression_meta.get("downgrade_reason", ""),
            "public_core_memory_available": identity_type == "core_ai",
            "private_notebook_available": identity_type == "core_ai",
            "external_scope_enforced": identity_type in {"room_external_model", "tool_model"},
            "denied_source_count": sum(1 for item in source_statuses if item.get("status") == "permission_denied"),
            "estimated_input_tokens": estimated_tokens,
            "truncation_strategy": request.strategy,
        }

    def _model_snapshot(self, model_instance: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": model_instance["id"],
            "upstream_model_id": model_instance["upstream_model_id"],
            "user_display_name": model_instance["user_display_name"],
            "system_identity_type": model_instance["system_identity_type"],
            "core_ai_binding": model_instance.get("core_ai_binding"),
            "runtime_role": model_instance["runtime_role"],
        }

    def _snapshot_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [self._persistable_item(item) for item in items]

    def _persistable_item(self, item: dict[str, Any]) -> dict[str, Any]:
        return {
            "item_type": item["item_type"],
            "source_type": item["source_type"],
            "source_id": item.get("source_id"),
            "source_version_id": item.get("source_version_id"),
            "role": item.get("role"),
            "author_type": item.get("author_type"),
            "author_model_instance_id": item.get("author_model_instance_id"),
            "content_snapshot": item["content_snapshot"],
            "content_hash": item["content_hash"],
            "token_estimate": int(item["token_estimate"]),
            "priority": int(item["priority"]),
            "included": bool(item["included"]),
            "excluded_reason": str(item["excluded_reason"]),
            "metadata": item.get("metadata", {}),
        }

    def _estimate_tokens(self, content: str) -> int:
        if not content:
            return 0
        return max(1, (len(content) + 3) // 4)

    def _hash(self, value: dict[str, Any]) -> str:
        return hashlib.sha256(to_json_text(value).encode("utf-8")).hexdigest()

    def _hash_text(self, value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
