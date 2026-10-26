"""M05 provider gateway API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from private_ai_terminal.api.config import Settings
from private_ai_terminal.domain.errors import AppError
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
    # V42-BE-SEC-01: fail closed. A caller-supplied ``messages`` array would bypass
    # Context Builder, CTX freezing, source permission checks, and tool-result gates.
    # ProviderGatewayService remains available to trusted backend orchestrators only.
    del model_instance_id, payload, request
    raise AppError(
        "PTA-PROVIDER-0403",
        "Direct provider chat is disabled. Use a Context Builder controlled chat flow.",
        403,
        details={"required_flow": "context_builder"},
    )
