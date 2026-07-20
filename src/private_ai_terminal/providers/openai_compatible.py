"""OpenAI-compatible provider adapter."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from private_ai_terminal.providers.contracts import (
    ProviderChunk,
    ProviderInvalidResponseError,
    ProviderModel,
    ProviderRequest,
    ProviderResponse,
    ProviderTokenUsage,
)
from private_ai_terminal.providers.utils import get_json, join_url, post_json


class OpenAICompatibleProvider:
    provider_name = "openai_compatible"

    def list_models(self, *, base_url: str, api_key: str | None, timeout_seconds: float) -> list[ProviderModel]:
        parsed = get_json(join_url(base_url, "/models"), api_key=api_key, timeout_seconds=timeout_seconds)
        data = parsed.get("data", [])
        if not isinstance(data, list):
            raise ProviderInvalidResponseError()
        models = []
        for item in data:
            if isinstance(item, dict) and item.get("id"):
                models.append(ProviderModel(id=str(item["id"]), display_name=str(item.get("name", "")), metadata={"source": "provider"}))
        return models

    def chat(self, request: ProviderRequest) -> ProviderResponse:
        payload: dict[str, Any] = {
            "model": request.upstream_model_id,
            "messages": [{"role": msg.role, "content": msg.content} for msg in request.messages],
            "stream": False,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            payload["max_tokens"] = request.max_output_tokens
        parsed = post_json(
            join_url(request.base_url, "/chat/completions"),
            payload=payload,
            api_key=request.api_key,
            timeout_seconds=request.timeout_seconds,
        )
        try:
            choice = parsed["choices"][0]
            content = str(choice.get("message", {}).get("content", ""))
            usage = parsed.get("usage", {}) if isinstance(parsed.get("usage", {}), dict) else {}
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderInvalidResponseError() from exc
        return ProviderResponse(
            provider_name=request.provider_name,
            upstream_model_id=request.upstream_model_id,
            response_model_id=str(parsed.get("model") or request.upstream_model_id),
            content=content,
            finish_reason=str(choice.get("finish_reason") or "stop"),
            token_usage=ProviderTokenUsage(
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
                token_status="known" if usage else "unknown",
            ),
            raw_metadata={"provider_response_id": parsed.get("id")},
        )

    def stream_chat(self, request: ProviderRequest) -> Iterable[ProviderChunk]:
        # The gateway exposes the streaming interface now. Network streaming will be
        # implemented after Context Builder; until then this adapter yields one safe chunk.
        response = self.chat(request)
        yield ProviderChunk(delta=response.content, finish_reason=response.finish_reason)
