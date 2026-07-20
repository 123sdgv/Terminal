"""FastAPI application factory."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from starlette.staticfiles import StaticFiles

from private_ai_terminal import __version__
from private_ai_terminal.api.config import Settings, load_settings
from private_ai_terminal.api.errors import (
    handle_app_error,
    handle_http_exception,
    handle_unexpected_error,
    handle_validation_error,
)
from private_ai_terminal.api.api_keys import router as api_keys_router
from private_ai_terminal.api.audit_logs import router as audit_logs_router
from private_ai_terminal.api.alive_memory import router as alive_memory_router
from private_ai_terminal.api.chat_shell import router as chat_shell_router
from private_ai_terminal.api.context_builds import router as context_builds_router
from private_ai_terminal.api.compression_workers import router as compression_workers_router
from private_ai_terminal.api.backup_transfer import router as backup_transfer_router
from private_ai_terminal.api.external_api_configs import router as external_api_configs_router
from private_ai_terminal.api.conversations import router as conversations_router
from private_ai_terminal.api.core_ai import router as core_ai_router
from private_ai_terminal.api.health import router as health_router
from private_ai_terminal.api.model_instances import router as model_instances_router
from private_ai_terminal.api.model_switch_summaries import router as model_switch_summaries_router
from private_ai_terminal.api.memory import router as memory_router
from private_ai_terminal.api.public_memory import router as public_memory_router
from private_ai_terminal.api.reference_bridges import router as reference_bridges_router
from private_ai_terminal.api.private_notebooks import router as private_notebooks_router
from private_ai_terminal.api.pending_changes import router as pending_changes_router
from private_ai_terminal.api.policy import router as policy_router
from private_ai_terminal.api.provider_gateway import router as provider_gateway_router
from private_ai_terminal.api.provider_roles import router as provider_roles_router
from private_ai_terminal.api.project_workspace import router as project_workspace_router
from private_ai_terminal.api.python_sandbox import router as python_sandbox_router
from private_ai_terminal.api.search_workspace import router as search_workspace_router
from private_ai_terminal.api.media_workspace import router as media_workspace_router
from private_ai_terminal.api.mcp_workspace import router as mcp_workspace_router
from private_ai_terminal.api.prompts import router as prompts_router
from private_ai_terminal.api.settings_routes import router as settings_router
from private_ai_terminal.api.spaces import router as spaces_router
from private_ai_terminal.api.shell import router as shell_router
from private_ai_terminal.api.middleware import RequestIdMiddleware
from private_ai_terminal.domain.errors import AppError

WEB_STATIC_DIR = Path(__file__).resolve().parents[1] / "web" / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or load_settings()
    app = FastAPI(
        title=resolved_settings.app_name,
        version=__version__,
        debug=resolved_settings.debug,
        docs_url="/docs" if resolved_settings.app_env != "production" else None,
        redoc_url=None,
    )
    app.state.settings = resolved_settings

    app.add_middleware(RequestIdMiddleware)
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(Exception, handle_unexpected_error)

    app.include_router(health_router)
    app.include_router(alive_memory_router)
    app.include_router(api_keys_router)
    app.include_router(provider_gateway_router)
    app.include_router(provider_roles_router)
    app.include_router(project_workspace_router)
    app.include_router(python_sandbox_router)
    app.include_router(search_workspace_router)
    app.include_router(media_workspace_router)
    app.include_router(mcp_workspace_router)
    app.include_router(conversations_router)
    app.include_router(chat_shell_router)
    app.include_router(core_ai_router)
    app.include_router(context_builds_router)
    app.include_router(compression_workers_router)
    app.include_router(backup_transfer_router)
    app.include_router(external_api_configs_router)
    app.include_router(audit_logs_router)
    app.include_router(policy_router)
    app.include_router(pending_changes_router)
    app.include_router(model_instances_router)
    app.include_router(model_switch_summaries_router)
    app.include_router(memory_router)
    app.include_router(public_memory_router)
    app.include_router(reference_bridges_router)
    app.include_router(private_notebooks_router)
    app.include_router(spaces_router)
    app.include_router(settings_router)
    app.include_router(prompts_router)
    app.include_router(shell_router)
    app.mount("/static", StaticFiles(directory=WEB_STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index(request: Request) -> FileResponse:
        return FileResponse(WEB_STATIC_DIR / "index.html")

    return app
