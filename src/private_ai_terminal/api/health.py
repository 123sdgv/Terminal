"""Health API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from private_ai_terminal.api.config import Settings
from private_ai_terminal.repositories.runtime_repository import RuntimeRepository
from private_ai_terminal.services.health_service import HealthService

router = APIRouter(tags=["system"])


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    settings = get_settings(request)
    service = HealthService(
        settings=settings,
        runtime_repository=RuntimeRepository(settings.data_dir),
    )
    payload = service.get_health()
    payload["request_id"] = str(request.state.request_id)
    return payload
