"""M10 Terminal Shell routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from private_ai_terminal.api.config import Settings
from private_ai_terminal.services.shell_service import ShellService

router = APIRouter(tags=["terminal-shell"])


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/api/shell/bootstrap")
def get_shell_bootstrap(request: Request) -> dict[str, Any]:
    return ShellService(get_settings(request)).bootstrap()
