"""M08 Core AI invocation service integrated with M09 Context Builder."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.core_ai.resolver import CoreAIResolver
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.policy_service import PolicyService
from private_ai_terminal.services.provider_gateway_service import ProviderGatewayService


class CoreAIInvocationService:
    """Runs a Core AI chat turn without bypassing identity, policy, context, or logs."""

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
        resolved = CoreAIResolver(self._settings).resolve(core_ai_type)
        model_instance = resolved["model_instance"]
        policy = PolicyService(self._settings).decide(
            resource_type="core_ai_invocation",
            operation="core_ai.chat.invoke",
            model_instance_id=str(model_instance["id"]),
            system_identity_type=str(model_instance["system_identity_type"]),
            core_ai_binding=str(model_instance["core_ai_binding"]),
            runtime_role=str(model_instance["runtime_role"]),
            resource_id=conversation_id,
            request_id=request_id,
        )
        if policy["decision"] == "deny":
            raise AppError("PTA-COREAI-0403", "Core AI invocation was denied by policy.", 403)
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
        resolved_branch_id = str(user_message["branch_id"])
        invocation = self._create_invocation(
            request_id=request_id,
            conversation_id=conversation_id,
            branch_id=resolved_branch_id,
            user_message_id=str(user_message["id"]),
            core_ai_type=core_ai_type,
            model_instance=model_instance,
        )
        context_result = self._build_context(
            conversation_id=conversation_id,
            branch_id=resolved_branch_id,
            user_message=user_message,
            model_instance=model_instance,
            request_id=request_id,
            max_context_messages=max_context_messages,
            strategy=strategy,
            token_budget=token_budget,
            requested_sources=requested_sources,
            required_sources=required_sources,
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
            provider_invocation_record_id = None
            if exc.details:
                provider_invocation_record_id = exc.details.get("provider_invocation_record_id")
            failed = self._update_invocation(
                str(invocation["id"]),
                status=status,
                provider_invocation_record_id=provider_invocation_record_id,
                error_code=exc.code,
                error_message=exc.public_message,
            )
            self._record_audit(
                request_id=request_id,
                status="failure",
                risk_level="yellow",
                target_id=str(failed["id"]),
                output_data={"error_code": exc.code, "assistant_message_id": None},
            )
            raise
        response = provider_result["provider_response"]
        token_usage = response.get("token_usage", {})
        assistant = conversation_service.add_message(
            conversation_id=conversation_id,
            branch_id=resolved_branch_id,
            parent_message_id=str(user_message["id"]),
            role="assistant",
            content=str(response["content"]),
            author_type="core_ai",
            author_model_instance_id=str(model_instance["id"]),
            token_count=token_usage.get("output_tokens"),
            token_status=str(token_usage.get("token_status") or "unknown"),
            request_id=request_id,
            metadata={
                "created_by_operation": "core_ai.chat",
                "core_ai_type": core_ai_type,
                "context_record_id": context_result.record_id,
                "provider_invocation_record_id": provider_result.get("provider_invocation_record_id"),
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
            },
        )
        return {
            "request_id": request_id,
            "core_ai_type": core_ai_type,
            "model_instance_id": model_instance["id"],
            "upstream_model_id": model_instance["upstream_model_id"],
            "user_message_id": user_message["id"],
            "assistant_message_id": assistant["message"]["id"],
            "core_ai_invocation_record_id": completed["id"],
            "context_build_record_id": context_result.record_id,
            "provider_invocation_record_id": provider_result.get("provider_invocation_record_id"),
            "token_usage": token_usage,
            "context_badge_summary": context_result.context_badge_summary,
            "assistant_message": assistant["message"],
        }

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
    ):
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

    def _create_invocation(
        self,
        *,
        request_id: str,
        conversation_id: str,
        branch_id: str,
        user_message_id: str,
        core_ai_type: str,
        model_instance: dict[str, Any],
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
                metadata={"created_at": utc_now()},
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
