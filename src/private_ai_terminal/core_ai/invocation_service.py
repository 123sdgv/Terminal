"""Core AI invocation service integrated with immutable Context Builder records."""

from __future__ import annotations

import copy
import hashlib
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest, ContextBuildResult
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.core_ai.resolver import CoreAIResolver
from private_ai_terminal.db.common import to_json_text, utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.policy_service import PolicyService
from private_ai_terminal.services.provider_gateway_service import ProviderGatewayService
from private_ai_terminal.services.reference_bridge_package_service import ReferenceBridgePackageService


class CoreAIInvocationService:
    """Run Core AI turns without bypassing identity, policy, context, or logs."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def chat(
        self,
        *,
        core_ai_type: str,
        conversation_id: str,
        content: str,
        branch_id: str | None = None,
        parent_message_id: str | None = None,
        request_id: str,
        max_context_messages: int | None = None,
        strategy: str = "recent_n",
        token_budget: int | None = None,
        requested_sources: list[str] | None = None,
        required_sources: list[str] | None = None,
        scenario: str | None = None,
        timeout_seconds: float = 30.0,
        retry_count: int = 0,
    ) -> dict[str, Any]:
        ReferenceBridgePackageService(self._settings).assert_send_allowed(conversation_id)
        resolved = CoreAIResolver(self._settings).resolve(core_ai_type)
        model_instance = resolved["model_instance"]
        self._authorize_invocation(
            conversation_id=conversation_id,
            model_instance=model_instance,
            request_id=request_id,
            operation="core_ai.chat.invoke",
        )
        conversation_service = ConversationService(self._settings)
        user_created = conversation_service.add_message(
            conversation_id=conversation_id,
            branch_id=branch_id,
            parent_message_id=parent_message_id,
            role="user",
            content=content,
            author_type="user",
            request_id=request_id,
            metadata={"created_by_operation": "core_ai.chat"},
        )
        user_message = user_created["message"]
        context_result = self._build_context(
            conversation_id=conversation_id,
            branch_id=str(user_message["branch_id"]),
            user_message=user_message,
            model_instance=model_instance,
            request_id=request_id,
            max_context_messages=max_context_messages,
            strategy=strategy,
            token_budget=token_budget,
            requested_sources=requested_sources,
            required_sources=required_sources,
        )
        result = self._invoke_existing_user_message(
            core_ai_type=core_ai_type,
            model_instance=model_instance,
            conversation_id=conversation_id,
            branch_id=str(user_message["branch_id"]),
            user_message=user_message,
            context_result=context_result,
            request_id=request_id,
            scenario=scenario,
            timeout_seconds=timeout_seconds,
            retry_count=retry_count,
            operation="core_ai.chat",
        )
        result["user_message_id"] = user_message["id"]
        return result

    def retry(
        self,
        *,
        conversation_id: str,
        source_message_id: str,
        request_id: str,
        core_ai_type: str | None = None,
        scenario: str | None = None,
        timeout_seconds: float = 30.0,
        retry_count: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Generate a true sibling reply from the same frozen parent context."""
        ReferenceBridgePackageService(self._settings).assert_send_allowed(conversation_id)
        source_message = self._load_message(source_message_id)
        if str(source_message["conversation_id"]) != conversation_id:
            raise AppError("PTA-CHAT-1003", "Message belongs to a different conversation.", 400)
        source_invocation = self._latest_completed_invocation_for_assistant(source_message_id)
        frozen_trigger_version_id: str | None = None
        if source_invocation is not None:
            context_record_id = source_invocation.get("context_record_id")
            if not context_record_id:
                raise AppError("PTA-CHAT-1017", "Original reply has no frozen context record.", 409)
            frozen_trigger_version_id = self._trigger_version_from_context(
                source_message_id=source_message_id,
                context_record_id=str(context_record_id),
            )

        conversation_service = ConversationService(self._settings)
        branch_result = conversation_service.create_regeneration_branch(
            source_message_id=source_message_id,
            branch_title="regenerated",
            request_id=request_id,
            metadata=metadata,
            frozen_trigger_version_id=frozen_trigger_version_id,
        )
        branch = branch_result["branch"]
        user_message = branch_result["trigger_message"]
        if str(user_message["conversation_id"]) != conversation_id:
            raise AppError("PTA-CHAT-1003", "Message belongs to a different conversation.", 400)

        if source_invocation is not None:
            resolved_core = str(source_invocation["core_ai_type"])
            if core_ai_type is not None and core_ai_type != resolved_core:
                raise AppError(
                    "PTA-CHAT-1016",
                    "Retry cannot silently switch Core AI identity. Use the model-switch workflow instead.",
                    409,
                )
            model_instance = self._load_model_instance(str(source_invocation["model_instance_id"]))
            context_result = self._clone_context_record(
                source_record_id=str(source_invocation["context_record_id"]),
                request_id=request_id,
                branch_id=str(branch["id"]),
                trigger_message_id=str(user_message["id"]),
                retry_source_message_id=source_message_id,
            )
            core_ai_type = resolved_core
        else:
            if core_ai_type is None:
                raise AppError("PTA-CHAT-1018", "core_ai_type is required when retrying from a user message.", 400)
            resolved = CoreAIResolver(self._settings).resolve(core_ai_type)
            model_instance = resolved["model_instance"]
            context_result = self._build_context(
                conversation_id=conversation_id,
                branch_id=str(branch["id"]),
                user_message=user_message,
                model_instance=model_instance,
                request_id=request_id,
                max_context_messages=None,
                strategy="recent_n",
                token_budget=None,
                requested_sources=None,
                required_sources=None,
            )

        assert core_ai_type is not None
        self._authorize_invocation(
            conversation_id=conversation_id,
            model_instance=model_instance,
            request_id=request_id,
            operation="core_ai.chat.retry",
        )
        result = self._invoke_existing_user_message(
            core_ai_type=core_ai_type,
            model_instance=model_instance,
            conversation_id=conversation_id,
            branch_id=str(branch["id"]),
            user_message=user_message,
            context_result=context_result,
            request_id=request_id,
            scenario=scenario,
            timeout_seconds=timeout_seconds,
            retry_count=retry_count,
            operation="core_ai.retry",
            invocation_metadata={
                "retry_source_message_id": source_message_id,
                "source_context_record_id": source_invocation.get("context_record_id") if source_invocation else None,
            },
        )
        result.update(
            {
                "branch": branch,
                "retry_source_message_id": source_message_id,
                "frozen_parent_version_id": branch_result["trigger_version"]["id"],
            }
        )
        return result

    def save_and_send(
        self,
        *,
        conversation_id: str,
        message_id: str,
        content: str,
        core_ai_type: str,
        request_id: str,
        expected_active_version_id: str | None = None,
        scenario: str | None = None,
        timeout_seconds: float = 30.0,
        retry_count: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append a user version, fork at that exact version, and invoke the AI."""
        ReferenceBridgePackageService(self._settings).assert_send_allowed(conversation_id)
        existing = self._load_message(message_id)
        if str(existing["conversation_id"]) != conversation_id or str(existing["role"]) != "user":
            raise AppError("PTA-CHAT-1014", "Save-and-send requires a user message in this conversation.", 400)
        service = ConversationService(self._settings)
        edited = service.edit_message(
            message_id=message_id,
            content=content,
            edit_reason="save_and_send",
            expected_active_version_id=expected_active_version_id,
            request_id=request_id,
            metadata={"created_by_operation": "core_ai.save_and_send", **(metadata or {})},
        )
        message = edited["message"]
        if str(message["conversation_id"]) != conversation_id or str(message["role"]) != "user":
            raise AppError("PTA-CHAT-1014", "Save-and-send requires a user message in this conversation.", 400)
        branch_result = service.create_branch_from_user_message(
            message_id=message_id,
            branch_title="save-and-send",
            operation="save_and_send",
            request_id=request_id,
            metadata=metadata,
        )
        branch = branch_result["branch"]
        resolved = CoreAIResolver(self._settings).resolve(core_ai_type)
        model_instance = resolved["model_instance"]
        self._authorize_invocation(
            conversation_id=conversation_id,
            model_instance=model_instance,
            request_id=request_id,
            operation="core_ai.chat.save_and_send",
        )
        context_result = self._build_context(
            conversation_id=conversation_id,
            branch_id=str(branch["id"]),
            user_message=message,
            model_instance=model_instance,
            request_id=request_id,
            max_context_messages=None,
            strategy="recent_n",
            token_budget=None,
            requested_sources=None,
            required_sources=None,
        )
        result = self._invoke_existing_user_message(
            core_ai_type=core_ai_type,
            model_instance=model_instance,
            conversation_id=conversation_id,
            branch_id=str(branch["id"]),
            user_message=message,
            context_result=context_result,
            request_id=request_id,
            scenario=scenario,
            timeout_seconds=timeout_seconds,
            retry_count=retry_count,
            operation="core_ai.save_and_send",
            invocation_metadata={"edited_message_version_id": edited["new_version"]["id"]},
        )
        result.update(
            {
                "branch": branch,
                "edited_message": edited["message"],
                "edited_message_version": edited["new_version"],
                "frozen_parent_version_id": branch_result["trigger_version"]["id"],
            }
        )
        return result

    def _invoke_existing_user_message(
        self,
        *,
        core_ai_type: str,
        model_instance: dict[str, Any],
        conversation_id: str,
        branch_id: str,
        user_message: dict[str, Any],
        context_result: ContextBuildResult,
        request_id: str,
        scenario: str | None,
        timeout_seconds: float,
        retry_count: int,
        operation: str,
        invocation_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        invocation = self._create_invocation(
            request_id=request_id,
            conversation_id=conversation_id,
            branch_id=branch_id,
            user_message_id=str(user_message["id"]),
            core_ai_type=core_ai_type,
            model_instance=model_instance,
            metadata={"operation": operation, **(invocation_metadata or {})},
        )
        self._update_invocation(
            str(invocation["id"]),
            status="context_prepared",
            context_record_id=context_result.record_id,
            input_token_count=context_result.context_badge_summary["estimated_input_tokens"],
        )
        self._update_invocation(str(invocation["id"]), status="provider_calling")
        try:
            provider_result = ProviderGatewayService(self._settings).chat(
                model_instance_id=str(model_instance["id"]),
                messages=context_result.messages_for_provider,
                timeout_seconds=timeout_seconds,
                retry_count=retry_count,
                request_id=request_id,
                scenario=scenario,
            )
        except AppError as exc:
            status = "cancelled" if exc.code == "PTA-PROVIDER-CANCELLED" else "failed"
            provider_invocation_record_id = exc.details.get("provider_invocation_record_id") if exc.details else None
            failed = self._update_invocation(
                str(invocation["id"]),
                status=status,
                provider_invocation_record_id=provider_invocation_record_id,
                error_code=exc.code,
                error_message=exc.public_message,
                metadata={"operation": operation, "generation_status": status, **(invocation_metadata or {})},
            )
            self._record_audit(
                request_id=request_id,
                status="failure",
                risk_level="yellow",
                target_id=str(failed["id"]),
                output_data={"error_code": exc.code, "assistant_message_id": None, "context_record_id": context_result.record_id},
            )
            raise

        response = provider_result["provider_response"]
        token_usage = response.get("token_usage", {})
        assistant = ConversationService(self._settings).add_message(
            conversation_id=conversation_id,
            branch_id=branch_id,
            parent_message_id=str(user_message["id"]),
            role="assistant",
            content=str(response["content"]),
            author_type="core_ai",
            author_model_instance_id=str(model_instance["id"]),
            token_count=token_usage.get("output_tokens"),
            token_status=str(token_usage.get("token_status") or "unknown"),
            request_id=request_id,
            metadata={
                "created_by_operation": operation,
                "core_ai_type": core_ai_type,
                "context_record_id": context_result.record_id,
                "provider_invocation_record_id": provider_result.get("provider_invocation_record_id"),
                "generation_status": "complete",
                **(invocation_metadata or {}),
            },
        )
        completed = self._update_invocation(
            str(invocation["id"]),
            status="completed",
            assistant_message_id=str(assistant["message"]["id"]),
            context_record_id=context_result.record_id,
            provider_invocation_record_id=provider_result.get("provider_invocation_record_id"),
            input_token_count=token_usage.get("input_tokens"),
            output_token_count=token_usage.get("output_tokens"),
            total_token_count=token_usage.get("total_tokens"),
            metadata={"operation": operation, "generation_status": "complete", **(invocation_metadata or {})},
        )
        self._record_audit(
            request_id=request_id,
            status="success",
            risk_level="green",
            target_id=str(completed["id"]),
            output_data={
                "assistant_message_id": assistant["message"]["id"],
                "context_record_id": context_result.record_id,
                "provider_invocation_record_id": provider_result.get("provider_invocation_record_id"),
                "operation": operation,
            },
        )
        return {
            "request_id": request_id,
            "core_ai_type": core_ai_type,
            "model_instance_id": model_instance["id"],
            "upstream_model_id": model_instance["upstream_model_id"],
            "user_message_id": user_message["id"],
            "assistant_message_id": assistant["message"]["id"],
            "assistant_message_version_id": assistant["message"]["active_version_id"],
            "core_ai_invocation_record_id": completed["id"],
            "context_build_record_id": context_result.record_id,
            "provider_invocation_record_id": provider_result.get("provider_invocation_record_id"),
            "token_usage": token_usage,
            "context_badge_summary": context_result.context_badge_summary,
            "assistant_message": assistant["message"],
        }

    def _authorize_invocation(
        self,
        *,
        conversation_id: str,
        model_instance: dict[str, Any],
        request_id: str,
        operation: str,
    ) -> None:
        policy = PolicyService(self._settings).decide(
            resource_type="core_ai_invocation",
            operation=operation,
            model_instance_id=str(model_instance["id"]),
            system_identity_type=str(model_instance["system_identity_type"]),
            core_ai_binding=str(model_instance["core_ai_binding"]),
            runtime_role=str(model_instance["runtime_role"]),
            resource_id=conversation_id,
            request_id=request_id,
        )
        if policy["decision"] == "deny":
            raise AppError("PTA-COREAI-0403", "Core AI invocation was denied by policy.", 403)

    def _build_context(
        self,
        *,
        conversation_id: str,
        branch_id: str,
        user_message: dict[str, Any],
        model_instance: dict[str, Any],
        request_id: str,
        max_context_messages: int | None,
        strategy: str,
        token_budget: int | None,
        requested_sources: list[str] | None,
        required_sources: list[str] | None,
    ) -> ContextBuildResult:
        default_limit = int(model_instance.get("max_context_messages") or 40)
        return ContextBuilderService(self._settings).build(
            ContextBuildRequest(
                request_id=request_id,
                conversation_id=conversation_id,
                branch_id=branch_id,
                trigger_message_id=str(user_message["id"]),
                model_instance_id=str(model_instance["id"]),
                space_id=str(user_message["space_id"]),
                strategy=strategy,
                max_context_messages=max_context_messages or default_limit,
                token_budget=token_budget,
                requested_sources=tuple(requested_sources or ["system_identity", "messages", "space_memory", "object_memory", "model_switch_summary"]),
                required_sources=tuple(required_sources or ["system_identity", "messages"]),
            )
        )

    def _clone_context_record(
        self,
        *,
        source_record_id: str,
        request_id: str,
        branch_id: str,
        trigger_message_id: str,
        retry_source_message_id: str,
    ) -> ContextBuildResult:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.context_builds is not None
            source = uow.context_builds.get_record(source_record_id)
            if source is None or source["status"] != "completed":
                raise AppError("PTA-CHAT-1017", "Original reply has no completed frozen context record.", 409)
            items = uow.context_builds.list_items(source_record_id)
            statuses = uow.context_builds.list_source_statuses(source_record_id)
            snapshot = copy.deepcopy(source["snapshot"])
            snapshot["branch_id"] = branch_id
            snapshot["trigger_message_id"] = trigger_message_id
            snapshot["retry"] = {
                "cloned_from_context_record_id": source_record_id,
                "retry_source_message_id": retry_source_message_id,
                "content_sources_frozen": True,
            }
            plan = copy.deepcopy(source["plan"])
            plan["retry"] = snapshot["retry"]
            resolved_context = copy.deepcopy(source["resolved_context"])
            snapshot_hash = self._hash(snapshot)
            plan_hash = self._hash(plan)
            resolved_hash = self._hash(resolved_context)
            metadata = dict(source.get("metadata") or {})
            metadata.update(snapshot["retry"])
            record = uow.context_builds.create_record(
                request_id=request_id,
                conversation_id=str(source["conversation_id"]),
                branch_id=branch_id,
                trigger_message_id=trigger_message_id,
                model_instance_id=str(source["model_instance_id"]),
                upstream_model_id=str(source["upstream_model_id"]),
                user_display_name=str(source["user_display_name"]),
                system_identity_type=str(source["system_identity_type"]),
                core_ai_binding=source.get("core_ai_binding"),
                runtime_role=str(source["runtime_role"]),
                space_id=source.get("space_id"),
                object_id=source.get("object_id"),
                strategy=str(source["strategy"]),
                max_context_messages=int(source["max_context_messages"]),
                actual_context_messages=int(source["actual_context_messages"]),
                input_token_budget=source.get("input_token_budget"),
                estimated_input_tokens=int(source["estimated_input_tokens"]),
                truncation_strategy=str(source["truncation_strategy"]),
                snapshot=snapshot,
                snapshot_hash=snapshot_hash,
                plan=plan,
                plan_hash=plan_hash,
                resolved_context=resolved_context,
                resolved_context_hash=resolved_hash,
                status="completed",
                metadata=metadata,
            )
            record_id = str(record["id"])
            for status in statuses:
                uow.context_builds.create_source_status(
                    context_build_record_id=record_id,
                    source_type=str(status["source_type"]),
                    provider_name=str(status["provider_name"]),
                    requested=bool(status["requested"]),
                    available=bool(status["available"]),
                    implemented=bool(status["implemented"]),
                    allowed=bool(status["allowed"]),
                    status=str(status["status"]),
                    reason=str(status.get("reason") or ""),
                    metadata={**(status.get("metadata") or {}), "cloned_from_source_status_id": status["id"]},
                )
            cloned_items: list[dict[str, Any]] = []
            for item in items:
                cloned = uow.context_builds.create_item(
                    context_build_record_id=record_id,
                    item_type=str(item["item_type"]),
                    source_type=str(item["source_type"]),
                    source_id=item.get("source_id"),
                    source_version_id=item.get("source_version_id"),
                    role=item.get("role"),
                    author_type=item.get("author_type"),
                    author_model_instance_id=item.get("author_model_instance_id"),
                    content_snapshot=str(item.get("content_snapshot") or ""),
                    content_hash=str(item["content_hash"]),
                    token_estimate=int(item["token_estimate"]),
                    priority=int(item["priority"]),
                    included=bool(item["included"]),
                    excluded_reason=str(item.get("excluded_reason") or ""),
                    sort_order=int(item["sort_order"]),
                    metadata={**(item.get("metadata") or {}), "cloned_from_context_item_id": item["id"]},
                )
                cloned_items.append(cloned)
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="context_build_log",
                action_type="context.clone_for_retry",
                event_name="context.retry.cloned.v1",
                actor_type="system",
                target_type="context_build_records",
                target_id=record_id,
                scope_space_id=source.get("space_id"),
                risk_level="green",
                status="success",
                request_id=request_id,
                output_data={"source_context_record_id": source_record_id, "retry_source_message_id": retry_source_message_id},
                metadata={"resolved_context_hash_unchanged": resolved_hash == source["resolved_context_hash"]},
            )
            uow.commit()
        included = [item for item in cloned_items if item["included"]]
        excluded = [item for item in cloned_items if not item["included"]]
        messages = list(resolved_context.get("messages_for_provider") or [])
        badge = dict(metadata.get("context_badge_summary") or {})
        badge["retry_context_cloned"] = True
        badge["source_context_record_id"] = source_record_id
        return ContextBuildResult(
            record_id=record_id,
            messages_for_provider=[{"role": str(item["role"]), "content": str(item["content"])} for item in messages],
            items_included=included,
            items_excluded=excluded,
            source_statuses=statuses,
            plan_hash=plan_hash,
            snapshot_hash=snapshot_hash,
            resolved_context_hash=resolved_hash,
            context_badge_summary=badge,
        )

    def _trigger_version_from_context(self, *, source_message_id: str, context_record_id: str) -> str:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            assert uow.context_builds is not None
            source = uow.conversations.get_message(source_message_id)
            if source is None or str(source["role"]) != "assistant" or not source.get("parent_message_id"):
                raise AppError("PTA-CHAT-1011", "Assistant retry source is invalid.", 409)
            parent_message_id = str(source["parent_message_id"])
            items = uow.context_builds.list_items(context_record_id)
            match = next(
                (
                    item
                    for item in items
                    if item["included"]
                    and str(item.get("source_type")) == "messages"
                    and str(item.get("source_id")) == parent_message_id
                ),
                None,
            )
            uow.commit()
        if match is None or not match.get("source_version_id"):
            raise AppError("PTA-CHAT-1017", "Original reply did not freeze its trigger message version.", 409)
        return str(match["source_version_id"])

    def _latest_completed_invocation_for_assistant(self, assistant_message_id: str) -> dict[str, Any] | None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.connection is not None
            row = uow.connection.execute(
                """
                SELECT * FROM core_ai_invocation_records
                WHERE assistant_message_id = ? AND status = 'completed'
                ORDER BY finished_at DESC, started_at DESC, id DESC
                LIMIT 1
                """,
                (assistant_message_id,),
            ).fetchone()
            result = dict(row) if row else None
            uow.commit()
        return result

    def _load_message(self, message_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.conversations is not None
            message = uow.conversations.get_message(message_id)
            uow.commit()
        if message is None:
            raise AppError("PTA-CHAT-0404", "Message not found.", 404)
        return message

    def _load_model_instance(self, model_instance_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            model = uow.model_instances.get(model_instance_id)
            uow.commit()
        if model is None:
            raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
        if str(model.get("system_identity_type")) != "core_ai":
            raise AppError("PTA-COREAI-1003", "Retry model is not a Core AI model.", 409)
        return model

    def _create_invocation(
        self,
        *,
        request_id: str,
        conversation_id: str,
        branch_id: str,
        user_message_id: str,
        core_ai_type: str,
        model_instance: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.core_ai_invocations is not None
            invocation = uow.core_ai_invocations.create(
                request_id=request_id,
                conversation_id=conversation_id,
                branch_id=branch_id,
                user_message_id=user_message_id,
                core_ai_type=core_ai_type,
                model_instance_id=str(model_instance["id"]),
                upstream_model_id=str(model_instance["upstream_model_id"]),
                user_display_name=str(model_instance["user_display_name"]),
                system_identity_type=str(model_instance["system_identity_type"]),
                core_ai_binding=str(model_instance["core_ai_binding"]),
                runtime_role=str(model_instance["runtime_role"]),
                metadata={"created_at": utc_now(), **(metadata or {})},
            )
            uow.commit()
        return invocation

    def _update_invocation(self, invocation_id: str, *, status: str, **kwargs: Any) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.core_ai_invocations is not None
            invocation = uow.core_ai_invocations.update_status(invocation_id, status=status, **kwargs)
            uow.commit()
        return invocation

    def _record_audit(
        self,
        *,
        request_id: str,
        status: str,
        risk_level: str,
        target_id: str,
        output_data: dict[str, Any],
    ) -> None:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.audit_logs is not None
            uow.audit_logs.insert_event(
                log_type="model_invocation_log",
                action_type="core_ai.invoke",
                event_name="core_ai.invocation.completed.v1" if status == "success" else "core_ai.invocation.failed.v1",
                actor_type="system",
                target_type="core_ai_invocation_records",
                target_id=target_id,
                risk_level=risk_level,
                status=status,
                request_id=request_id,
                output_data=output_data,
                metadata={"assistant_message_written": bool(output_data.get("assistant_message_id"))},
            )
            uow.commit()

    @staticmethod
    def _hash(value: dict[str, Any]) -> str:
        return hashlib.sha256(to_json_text(value).encode("utf-8")).hexdigest()
