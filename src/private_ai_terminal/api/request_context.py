"""Signed local-session middleware and RequestContext dependencies."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import asdict
from typing import Any

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from private_ai_terminal.api.config import Settings
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext

_ROOT_SPACE_ID = "space-root"
_PUBLIC_EXACT_PATHS = {
    "/",
    "/health",
    "/openapi.json",
    "/docs",
    "/docs/oauth2-redirect",
    "/favicon.ico",
}
_PUBLIC_PREFIXES = ("/static/",)
# Pages that start a local session when opened in the browser.
_SESSION_PAGES = {"/", "/lite"}


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


class LocalSessionCodec:
    """Issues and verifies short-lived HMAC-signed local session cookies."""

    def __init__(self, *, secret: str | None, ttl_seconds: int) -> None:
        resolved = secret.encode("utf-8") if secret else secrets.token_bytes(32)
        if len(resolved) < 32:
            resolved = hashlib.sha256(resolved).digest()
        self._secret = resolved
        self._ttl_seconds = ttl_seconds

    @property
    def ttl_seconds(self) -> int:
        return self._ttl_seconds

    def new_root_context(self, *, auth_source: str = "local_session") -> RequestContext:
        now = int(time.time())
        return RequestContext(
            actor_type="user",
            actor_id="local-user",
            session_id=secrets.token_urlsafe(18),
            scope_type="root_chat",
            active_space_id=_ROOT_SPACE_ID,
            owning_room_id=None,
            can_manage_root=True,
            auth_source=auth_source,
            issued_at=now,
            expires_at=now + self._ttl_seconds,
        )

    def renew(
        self,
        context: RequestContext,
        *,
        scope_type: str,
        active_space_id: str,
        owning_room_id: str | None,
    ) -> RequestContext:
        now = int(time.time())
        return context.with_scope(
            scope_type=scope_type,  # type: ignore[arg-type]
            active_space_id=active_space_id,
            owning_room_id=owning_room_id,
            issued_at=now,
            expires_at=now + self._ttl_seconds,
        )

    def encode(self, context: RequestContext) -> str:
        payload = {"v": 1, **asdict(context)}
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        body = _b64encode(raw)
        signature = _b64encode(hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest())
        return f"{body}.{signature}"

    def decode(self, token: str) -> RequestContext:
        try:
            body, signature = token.split(".", 1)
            expected = _b64encode(hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest())
            if not hmac.compare_digest(signature, expected):
                raise ValueError("signature")
            data = json.loads(_b64decode(body).decode("utf-8"))
            if data.get("v") != 1:
                raise ValueError("version")
            now = int(time.time())
            if int(data["expires_at"]) <= now:
                raise ValueError("expired")
            if data.get("actor_type") != "user" or data.get("actor_id") != "local-user":
                raise ValueError("actor")
            if data.get("scope_type") not in {"root_chat", "room", "project", "object"}:
                raise ValueError("scope")
            return RequestContext(
                actor_type=str(data["actor_type"]),
                actor_id=str(data["actor_id"]),
                session_id=str(data["session_id"]),
                scope_type=str(data["scope_type"]),  # type: ignore[arg-type]
                active_space_id=str(data["active_space_id"]),
                owning_room_id=str(data["owning_room_id"]) if data.get("owning_room_id") else None,
                can_manage_root=bool(data["can_manage_root"]),
                auth_source=str(data["auth_source"]),
                issued_at=int(data["issued_at"]),
                expires_at=int(data["expires_at"]),
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise AppError("PTA-AUTH-0401", "Local session is missing, invalid, or expired.", 401) from exc


def get_request_context(request: Request) -> RequestContext:
    context = getattr(request.state, "request_context", None)
    if not isinstance(context, RequestContext):
        raise AppError("PTA-AUTH-0401", "A trusted local session is required.", 401)
    return context


def require_root_scope(request: Request) -> RequestContext:
    context = get_request_context(request)
    if not context.is_root_scope:
        raise AppError(
            "PTA-AUTH-SCOPE-0403",
            "This operation requires the Root Chat control scope.",
            403,
            details={"required_scope": "root_chat", "active_scope": context.scope_type},
        )
    return context


def set_session_cookie(response: Response, request: Request, context: RequestContext) -> None:
    settings: Settings = request.app.state.settings
    codec: LocalSessionCodec = request.app.state.local_session_codec
    response.set_cookie(
        key=settings.local_session_cookie_name,
        value=codec.encode(context),
        max_age=codec.ttl_seconds,
        httponly=True,
        secure=False,
        samesite="strict",
        path="/",
    )


def _auth_error(request: StarletteRequest, *, clear_cookie: bool = False) -> JSONResponse:
    request_id = str(getattr(request.state, "request_id", "unavailable"))
    response = JSONResponse(
        status_code=401,
        content={
            "error": {
                "code": "PTA-AUTH-0401",
                "message": "A trusted local session is required. Open the application root page first.",
                "request_id": request_id,
            }
        },
    )
    if clear_cookie:
        settings: Settings = request.app.state.settings
        response.delete_cookie(settings.local_session_cookie_name, path="/")
    return response


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Resolve a server-owned caller identity before API routing.

    Test applications receive a deterministic root context so the existing
    service/API regression suite stays isolated from browser cookie mechanics.
    Development and production APIs require the signed HttpOnly cookie issued
    when the user opens ``/``.
    """

    def __init__(self, app: ASGIApp, settings: Settings, codec: LocalSessionCodec) -> None:
        super().__init__(app)
        self._settings = settings
        self._codec = codec

    async def dispatch(self, request: StarletteRequest, call_next) -> Response:
        request.state.request_context = None
        path = request.url.path

        if self._settings.app_env == "test":
            request.state.request_context = RequestContext(
                actor_type="user",
                actor_id="test-local-user",
                session_id="test-session",
                scope_type="root_chat",
                active_space_id=_ROOT_SPACE_ID,
                owning_room_id=None,
                can_manage_root=True,
                auth_source="test_fixture",
                issued_at=0,
                expires_at=2_147_483_647,
            )
            response = await call_next(request)
            self._add_scope_headers(response, request.state.request_context)
            return response

        token = request.cookies.get(self._settings.local_session_cookie_name)
        context: RequestContext | None = None
        invalid_cookie = False
        if token:
            try:
                context = self._codec.decode(token)
            except AppError:
                invalid_cookie = True

        if path in _SESSION_PAGES:
            new_cookie = context is None
            if context is None:
                context = self._codec.new_root_context()
            request.state.request_context = context
            response = await call_next(request)
            if new_cookie:
                set_session_cookie(response, request, context)
            self._add_scope_headers(response, context)
            return response

        if path in _PUBLIC_EXACT_PATHS or path.startswith(_PUBLIC_PREFIXES):
            request.state.request_context = context
            response = await call_next(request)
            if context is not None:
                self._add_scope_headers(response, context)
            return response

        if context is None:
            return _auth_error(request, clear_cookie=invalid_cookie)

        request.state.request_context = context
        response = await call_next(request)
        final_context = getattr(request.state, "request_context", context)
        if isinstance(final_context, RequestContext):
            self._add_scope_headers(response, final_context)
        return response

    @staticmethod
    def _add_scope_headers(response: Response, context: RequestContext) -> None:
        response.headers["X-PTA-Caller-Scope"] = context.scope_type
        response.headers["X-PTA-Active-Space"] = context.active_space_id
