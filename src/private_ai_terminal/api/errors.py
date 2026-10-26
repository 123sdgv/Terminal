"""Safe and uniform error responses for FastAPI."""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from private_ai_terminal.domain.errors import AppError

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{8,}", re.IGNORECASE),
    re.compile(r"[A-Za-z]:\\[^\s]+"),
    re.compile(r"/(?:home|mnt|Users|var|tmp)/[^\s]+"),
]


def get_request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unavailable"))


def sanitize_text(text: str) -> str:
    sanitized = text
    for pattern in _SECRET_PATTERNS:
        sanitized = pattern.sub("[redacted]", sanitized)
    return sanitized


def _sanitize_public_value(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, list):
        return [_sanitize_public_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _sanitize_public_value(item) for key, item in value.items()}
    return value


def error_payload(
    *,
    code: str,
    message: str,
    request_id: str,
    details: dict[str, Any] | None = None,
    recovery: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "error": {
            "code": code,
            "message": sanitize_text(message),
            "request_id": request_id,
        }
    }
    if details:
        payload["error"]["details"] = details
    if recovery:
        payload["error"]["recovery"] = _sanitize_public_value(recovery)
    return payload


async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(
            code=exc.code,
            message=exc.public_message,
            request_id=get_request_id(request),
            details=exc.details,
            recovery=exc.recovery,
        ),
    )


async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
    code = f"PTA-HTTP-{exc.status_code:04d}"
    message = str(exc.detail) if exc.detail else status.HTTP_STATUS_CODES.get(exc.status_code, "HTTP error")
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(code=code, message=message, request_id=get_request_id(request)),
    )


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    validation_details = {"field_errors": len(exc.errors())}
    return JSONResponse(
        status_code=422,
        content=error_payload(
            code="PTA-VALIDATION-0422",
            message="Request validation failed.",
            request_id=get_request_id(request),
            details=validation_details,
        ),
    )


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=error_payload(
            code="PTA-INTERNAL-0500",
            message="Internal server error.",
            request_id=get_request_id(request),
        ),
    )
