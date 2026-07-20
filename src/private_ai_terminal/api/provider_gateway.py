"""M05 provider gateway API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.provider_gateway_service import ProviderGatewayService

router = APIRouter(tags=["providers"])


class ProviderMessagePayload(BaseModel):
    role: str
    content: str


class ProviderChatRequest(BaseModel):
    messages: list[ProviderMessagePayload]
    stream: bool = False
    timeout_seconds: float = 30.0
    retry_count: int = 0
    scenario: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/providers/{provider_name}/models")
def list_provider_models(
    provider_name: str,
    request: Request,
    api_key_ref_id: str | None = Query(default=None),
    base_url: str | None = Query(default=None),
    timeout_seconds: float = Query(default=30.0),
) -> dict[str, Any]:
    service = ProviderGatewayService(get_settings(request))
    return service.list_models(
        provider_name=provider_name,
        api_key_ref_id=api_key_ref_id,
        base_url=base_url,
        timeout_seconds=timeout_seconds,
    )


@router.post("/api/model-instances/{model_instance_id}/provider-chat")
def chat_with_provider(model_instance_id: str, payload: ProviderChatRequest, request: Request) -> dict[str, Any]:
    service = ProviderGatewayService(get_settings(request))
    return service.chat(
        model_instance_id=model_instance_id,
        messages=[message.model_dump() for message in payload.messages],
        stream=payload.stream,
        timeout_seconds=payload.timeout_seconds,
        retry_count=payload.retry_count,
        scenario=payload.scenario,
        temperature=payload.temperature,
        max_output_tokens=payload.max_output_tokens,
        request_id=str(request.state.request_id),
    )
