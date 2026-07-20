"""Optional Ollama adapter interface."""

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


class OllamaProvider:
    provider_name = "ollama"

    def list_models(self, *, base_url: str, api_key: str | None, timeout_seconds: float) -> list[ProviderModel]:
        parsed = get_json(join_url(base_url, "/api/tags"), api_key=None, timeout_seconds=timeout_seconds)
        data = parsed.get("models", [])
        if not isinstance(data, list):
            raise ProviderInvalidResponseError()
        return [ProviderModel(id=str(item["name"]), display_name=str(item.get("name", ""))) for item in data if isinstance(item, dict) and item.get("name")]

    def chat(self, request: ProviderRequest) -> ProviderResponse:
        payload: dict[str, Any] = {
            "model": request.upstream_model_id,
            "messages": [{"role": msg.role, "content": msg.content} for msg in request.messages],
            "stream": False,
        }
        parsed = post_json(join_url(request.base_url, "/api/chat"), payload=payload, api_key=None, timeout_seconds=request.timeout_seconds)
        message = parsed.get("message")
        if not isinstance(message, dict):
            raise ProviderInvalidResponseError()
        usage = ProviderTokenUsage(
            input_tokens=parsed.get("prompt_eval_count"),
            output_tokens=parsed.get("eval_count"),
            total_tokens=(parsed.get("prompt_eval_count") or 0) + (parsed.get("eval_count") or 0)
            if parsed.get("prompt_eval_count") is not None or parsed.get("eval_count") is not None
            else None,
            token_status="known" if parsed.get("prompt_eval_count") is not None or parsed.get("eval_count") is not None else "unknown",
        )
        return ProviderResponse(
            provider_name=request.provider_name,
            upstream_model_id=request.upstream_model_id,
            response_model_id=request.upstream_model_id,
            content=str(message.get("content", "")),
            finish_reason="stop" if parsed.get("done", True) else "length",
            token_usage=usage,
            raw_metadata={"done_reason": parsed.get("done_reason")},
        )

    def stream_chat(self, request: ProviderRequest) -> Iterable[ProviderChunk]:
        response = self.chat(request)
        yield ProviderChunk(delta=response.content, finish_reason=response.finish_reason)
