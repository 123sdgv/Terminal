"""M05 provider invocation gateway service."""

from __future__ import annotations

from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.common import utc_now
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.providers.contracts import (
    ChatProvider,
    ProviderError,
    ProviderRequest,
    coerce_messages,
)
from private_ai_terminal.providers.fake import FakeProvider
from private_ai_terminal.providers.ollama import OllamaProvider
from private_ai_terminal.providers.openai_compatible import OpenAICompatibleProvider
from private_ai_terminal.providers.openrouter import OpenRouterProvider
from private_ai_terminal.services.api_key_service import ApiKeyService

SAFE_RETRY_CODES = {"PTA-PROVIDER-TIMEOUT", "PTA-PROVIDER-RATE-LIMIT", "PTA-PROVIDER-NETWORK"}


class ProviderGatewayService:
    """Invokes providers through model_instances without changing identity bindings."""

    def __init__(self, settings: Settings, providers: dict[str, ChatProvider] | None = None) -> None:
        self._settings = settings
        self._providers: dict[str, ChatProvider] = providers or {
            "fake": FakeProvider(),
            "openai_compatible": OpenAICompatibleProvider(),
            "openai-compatible": OpenAICompatibleProvider(),
            "openrouter": OpenRouterProvider(),
            "ollama": OllamaProvider(),
        }

    def list_models(
        self,
        *,
        provider_name: str,
        api_key_ref_id: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        provider = self._provider_for(provider_name)
        api_key = None
        if api_key_ref_id:
            _, api_key = ApiKeyService(self._settings).resolve_secret(api_key_ref_id)
        models = provider.list_models(
            base_url=base_url or self._default_base_url(provider_name),
            api_key=api_key,
            timeout_seconds=timeout_seconds,
        )
        return {"provider_name": provider_name, "models": [{"id": model.id, "display_name": model.display_name, "metadata": model.metadata} for model in models]}

    def chat(
        self,
        *,
        model_instance_id: str,
        messages: list[dict[str, str]],
        stream: bool = False,
        timeout_seconds: float = 30.0,
        retry_count: int = 0,
        request_id: str | None = None,
        scenario: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> dict[str, Any]:
        if timeout_seconds <= 0:
            raise AppError("PTA-PROVIDER-1001", "timeout_seconds must be positive.", 400)
        if retry_count < 0 or retry_count > 2:
            raise AppError("PTA-PROVIDER-1002", "retry_count must be between 0 and 2.", 400)
        model_instance = self._load_model_instance(model_instance_id)
        if not bool(model_instance["enabled"]):
            raise AppError("PTA-PROVIDER-1003", "Model instance is disabled.", 400)
        provider_name = str(model_instance["provider_name"])
        provider = self._provider_for(provider_name)
        api_key = None
        api_key_ref_id = str(model_instance.get("api_key_ref") or "") or None
        if provider_name not in {"fake", "ollama"} and not api_key_ref_id:
            raise AppError("PTA-PROVIDER-1004", "API key reference is required for this provider.", 400)
        if api_key_ref_id:
            _, api_key = ApiKeyService(self._settings).resolve_secret(api_key_ref_id)
        request = ProviderRequest(
            provider_name=provider_name,
            base_url=str(model_instance.get("api_base_url") or self._default_base_url(provider_name)),
            api_key=api_key,
            upstream_model_id=str(model_instance["upstream_model_id"]),
            messages=coerce_messages(messages),
            stream=stream,
            timeout_seconds=timeout_seconds,
            request_id=request_id,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            metadata={"scenario": scenario} if scenario else {},
        )
        started_at = utc_now()
        attempts = 0
        last_error: ProviderError | None = None
        while attempts <= retry_count:
            try:
                attempts += 1
                if stream:
                    chunks = list(provider.stream_chat(request))
                    content = "".join(chunk.delta for chunk in chunks)
                    response_payload = {
                        "provider_name": provider_name,
                        "upstream_model_id": request.upstream_model_id,
                        "response_model_id": request.upstream_model_id,
                        "content": content,
                        "finish_reason": next((chunk.finish_reason for chunk in reversed(chunks) if chunk.finish_reason), "stop"),
                        "token_usage": {"input_tokens": None, "output_tokens": None, "total_tokens": None, "token_status": "unknown"},
                        "metadata": {"stream_chunks": len(chunks)},
                    }
                else:
                    response_payload = provider.chat(request).as_public_dict()
                completed_at = utc_now()
                provider_invocation_record_id = self._record_invocation(
                    model_instance=model_instance,
                    api_key_ref_id=api_key_ref_id,
                    request_kind="chat",
                    stream=stream,
                    timeout_seconds=timeout_seconds,
                    retry_count=attempts - 1,
                    status="success",
                    error_code=None,
                    request_metadata={"message_count": len(messages), "content_bytes_logged": 0},
                    response_metadata={
                        "response_model_id": response_payload["response_model_id"],
                        "identity_mutated_from_provider_name": False,
                    },
                    token_usage=response_payload["token_usage"],
                    started_at=started_at,
                    completed_at=completed_at,
                    request_id=request_id,
                )
                return {
                    "provider_response": response_payload,
                    "identity_update_performed": False,
                    "provider_invocation_record_id": provider_invocation_record_id,
                }
            except ProviderError as exc:
                last_error = exc
                if attempts > retry_count or not exc.retryable or exc.code not in SAFE_RETRY_CODES:
                    break
        assert last_error is not None
        completed_at = utc_now()
        status = "timeout" if last_error.code == "PTA-PROVIDER-TIMEOUT" else "cancelled" if last_error.code == "PTA-PROVIDER-CANCELLED" else "failure"
        provider_invocation_record_id = self._record_invocation(
            model_instance=model_instance,
            api_key_ref_id=api_key_ref_id,
            request_kind="chat",
            stream=stream,
            timeout_seconds=timeout_seconds,
            retry_count=max(0, attempts - 1),
            status=status,
            error_code=last_error.code,
            request_metadata={"message_count": len(messages), "content_bytes_logged": 0},
            response_metadata={},
            token_usage={},
            started_at=started_at,
            completed_at=completed_at,
            request_id=request_id,
        )
        raise AppError(
            last_error.code,
            last_error.public_message,
            last_error.status_code,
            details={"provider_invocation_record_id": provider_invocation_record_id},
        )

    def _provider_for(self, provider_name: str) -> ChatProvider:
        normalized = provider_name.strip().lower()
        provider = self._providers.get(normalized)
        if provider is None:
            raise AppError("PTA-PROVIDER-0404", "Provider adapter not registered.", 404)
        return provider

    def _default_base_url(self, provider_name: str) -> str:
        normalized = provider_name.strip().lower()
        if normalized == "openrouter":
            return "https://openrouter.ai/api/v1"
        if normalized in {"openai_compatible", "openai-compatible"}:
            return "https://api.openai.com/v1"
        if normalized == "ollama":
            return self._settings.local_ollama_base_url
        return "http://fake-provider.local"

    def _load_model_instance(self, model_instance_id: str) -> dict[str, Any]:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.model_instances is not None
            row = uow.model_instances.get(model_instance_id)
            uow.commit()
        if row is None:
            raise AppError("PTA-MODEL-0404", "Model instance not found.", 404)
        return row

    def _record_invocation(
        self,
        *,
        model_instance: dict[str, Any],
        api_key_ref_id: str | None,
        request_kind: str,
        stream: bool,
        timeout_seconds: float,
        retry_count: int,
        status: str,
        error_code: str | None,
        request_metadata: dict[str, Any],
        response_metadata: dict[str, Any],
        token_usage: dict[str, Any],
        started_at: str,
        completed_at: str,
        request_id: str | None,
    ) -> str:
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.provider_invocation_records is not None
            assert uow.logs is not None
            record_id = uow.provider_invocation_records.insert(
                model_instance_id=str(model_instance["id"]),
                provider_name=str(model_instance["provider_name"]),
                api_key_ref_id=api_key_ref_id,
                upstream_model_id=str(model_instance["upstream_model_id"]),
                request_kind=request_kind,
                stream=stream,
                timeout_seconds=timeout_seconds,
                retry_count=retry_count,
                status=status,
                error_code=error_code,
                request_metadata=request_metadata,
                response_metadata=response_metadata,
                token_usage=token_usage,
                started_at=started_at,
                completed_at=completed_at,
                metadata={"no_secret_material": True},
            )
            uow.logs.insert(
                log_type="provider_invocation_log",
                action_type="provider.chat" if request_kind == "chat" else "provider.list_models",
                actor_type="system",
                target_type="provider_invocation_records",
                target_id=record_id,
                risk_level="yellow",
                status="success" if status == "success" else "failure",
                request_id=request_id,
                input_data=request_metadata,
                output_data={"status": status, "error_code": error_code, **response_metadata},
                metadata={"secret_present_in_log": False, "prompt_content_logged": False},
            )
            uow.commit()
        return record_id
