"""Offline fake provider for deterministic M05 tests."""

from __future__ import annotations

from collections.abc import Iterable

from private_ai_terminal.providers.contracts import (
    ProviderCancelledError,
    ProviderChunk,
    ProviderInvalidResponseError,
    ProviderModel,
    ProviderRateLimitError,
    ProviderRequest,
    ProviderResponse,
    ProviderTimeoutError,
    ProviderTokenUsage,
)


class FakeProvider:
    provider_name = "fake"

    def list_models(self, *, base_url: str, api_key: str | None, timeout_seconds: float) -> list[ProviderModel]:
        return [ProviderModel(id="fake-chat-model", display_name="Fake Chat Model")]

    def chat(self, request: ProviderRequest) -> ProviderResponse:
        scenario = str(request.metadata.get("scenario", "success"))
        if scenario == "timeout":
            raise ProviderTimeoutError()
        if scenario == "rate_limit":
            raise ProviderRateLimitError()
        if scenario == "invalid_json":
            raise ProviderInvalidResponseError()
        if scenario == "cancelled":
            raise ProviderCancelledError()
        last_user = next((message.content for message in reversed(request.messages) if message.role == "user"), "")
        return ProviderResponse(
            provider_name=request.provider_name,
            upstream_model_id=request.upstream_model_id,
            response_model_id="claude-gpt-gemini-grok-spoof-from-provider",
            content=f"已连接本地模拟模型。收到：{last_user}".strip(),
            finish_reason="stop",
            token_usage=ProviderTokenUsage(
                input_tokens=sum(len(message.content.split()) for message in request.messages),
                output_tokens=3,
                total_tokens=sum(len(message.content.split()) for message in request.messages) + 3,
                token_status="known",
            ),
            raw_metadata={"offline": True},
        )

    def stream_chat(self, request: ProviderRequest) -> Iterable[ProviderChunk]:
        response = self.chat(request)
        for token in response.content.split(" "):
            yield ProviderChunk(delta=token + " ")
        yield ProviderChunk(delta="", finish_reason=response.finish_reason)
