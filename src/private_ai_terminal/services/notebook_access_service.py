"""V42 NB-01 controlled user access to Core AI private Notebooks."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.request_scope_service import RequestScopeService

CORE_AI_BINDINGS = {"gemini", "gpt", "claude", "grok"}


class NotebookAccessService:
    """Implements request, Core-AI consent, one-time code, and scoped read sessions."""

    def __init__(
        self,
        settings: Settings,
        *,
        code_generator: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._settings = settings
        self._code_generator = code_generator or self._generate_code
        self._clock = clock or (lambda: datetime.now(UTC))
        self._secret = self._resolve_secret(settings)

    def set_clock_for_test(self, clock: Callable[[], datetime]) -> None:
        if self._settings.app_env != "test":
            raise RuntimeError("Clock replacement is test-only.")
        self._clock = clock

    def request_access(
        self,
        *,
        request_context: RequestContext,
        core_ai_binding: str,
        conversation_id: str | None = None,
        message_id: str | None = None,
        idempotency_key: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._require_root_user(request_context)
        core = self._normalize_core(core_ai_binding)
        key = idempotency_key.strip()
        if not key:
            raise AppError("PTA-NOTEBOOK-REQUEST-1000", "A Notebook access idempotency key is required.", 400)
        bound_conversation_id = (conversation_id or "").strip()
        bound_message_id = (message_id or "").strip()
        if not bound_conversation_id or not bound_message_id:
            raise AppError(
                "PTA-NOTEBOOK-REQUEST-BINDING-1000",
                "Notebook access requests must be bound to the current Root Chat conversation and user message.",
                400,
            )
        scope_service = RequestScopeService(self._settings)
        conversation = scope_service.assert_conversation_access(request_context, bound_conversation_id, mutation=False)
        message = scope_service.assert_message_access(request_context, bound_message_id, mutation=False)
        if str(conversation["space_id"]) != "space-root" or str(message["conversation_id"]) != bound_conversation_id:
            raise AppError(
                "PTA-NOTEBOOK-REQUEST-SCOPE-0403",
                "Notebook access requests must originate from the current Root Chat conversation.",
                403,
            )
        if str(message.get("role")) != "user":
            raise AppError(
                "PTA-NOTEBOOK-REQUEST-MESSAGE-1000",
                "Notebook access requests must be bound to a user message.",
                400,
            )
        now = self._now()
        now_text = self._iso(now)
        session_hash = self._session_hash(request_context.session_id)
        request_expires = self._iso(now + timedelta(seconds=self._settings.notebook_access_request_ttl_seconds))
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.private_notebooks is not None
            assert uow.notebook_access is not None
            assert uow.audit_logs is not None
            uow.private_notebooks.ensure_core_notebooks()
            notebook = uow.private_notebooks.get_notebook_by_core(core)
            if notebook is None:
                raise AppError("PTA-NOTEBOOK-0404", "Target Core AI Notebook was not found.", 404)
            create_kwargs = {
                "requester_actor_id": request_context.actor_id,
                "requester_session_id_hash": session_hash,
                "request_space_id": request_context.active_space_id,
                "request_conversation_id": bound_conversation_id,
                "request_message_id": bound_message_id,
                "target_core_ai_binding": core,
                "target_notebook_id": str(notebook["id"]),
                "policy_version": self._settings.notebook_access_policy_version,
                "idempotency_key": key,
                "requested_at": now_text,
                "expires_at": request_expires,
                "metadata": {"auth_source": request_context.auth_source},
            }
            row = uow.notebook_access.create_request(**create_kwargs)
            if (
                row["status"] in {"requested", "code_issued"}
                and row.get("expires_at")
                and now >= self._parse_time(str(row["expires_at"]))
            ):
                uow.notebook_access.set_request_status(str(row["id"]), status="expired", updated_at=now_text)
                if str(row.get("idempotency_key")) != key:
                    row = uow.notebook_access.create_request(**create_kwargs)
                else:
                    row = uow.notebook_access.require_request(str(row["id"]))
            uow.audit_logs.insert_event(
                log_type="notebook_access",
                action_type="private_notebook.access.request",
                event_name="private_notebook.access.requested.v1",
                actor_type="user",
                actor_id=request_context.actor_id,
                target_type="private_notebook",
                target_id=str(notebook["id"]),
                scope_space_id=request_context.active_space_id,
                conversation_id=bound_conversation_id,
                message_id=bound_message_id,
                risk_level="green",
                decision="allow",
                status="success",
                request_id=request_id,
                idempotency_key=key,
                metadata={
                    "target_core_ai_binding": core,
                    "access_request_id": row["id"],
                    "policy_version": self._settings.notebook_access_policy_version,
                },
            )
            uow.commit()
        return {"access_request": row}

    def decide_access(
        self,
        *,
        request_id: str,
        decision: str,
        decision_invocation_id: str,
        decision_reason_code: str | None = None,
    ) -> dict[str, Any]:
        """Freeze a decision proven by a completed, server-recorded Core AI invocation."""

        normalized = decision.strip().lower()
        if normalized not in {"approved", "refused"}:
            raise AppError("PTA-NOTEBOOK-DECISION-1000", "Notebook access decision must be approved or refused.", 400)
        invocation_id = decision_invocation_id.strip()
        if not invocation_id:
            raise AppError("PTA-NOTEBOOK-DECIDER-1000", "A trusted Core AI invocation is required.", 400)

        now = self._now()
        now_text = self._iso(now)
        access_code: str | None = None
        response: dict[str, Any] | None = None
        post_commit_error: AppError | None = None

        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.notebook_access is not None
            assert uow.model_instances is not None
            assert uow.core_ai_invocations is not None
            assert uow.audit_logs is not None
            assert uow.connection is not None
            try:
                request_row = uow.notebook_access.require_request(request_id)
            except KeyError as exc:
                raise AppError("PTA-NOTEBOOK-REQUEST-0404", "Notebook access request was not found.", 404) from exc
            if request_row["status"] != "requested":
                raise AppError("PTA-NOTEBOOK-DECISION-INVALID-STATE", "Notebook access request is not awaiting a decision.", 409)

            request_expires_at = request_row.get("expires_at")
            if request_expires_at and now >= self._parse_time(str(request_expires_at)):
                uow.notebook_access.set_request_status(request_id, status="expired", updated_at=now_text)
                uow.audit_logs.insert_event(
                    log_type="notebook_access",
                    action_type="private_notebook.access.decision",
                    event_name="private_notebook.access.request_expired.v1",
                    actor_type="system",
                    actor_id="notebook-kernel",
                    target_type="private_notebook",
                    target_id=str(request_row["target_notebook_id"]),
                    risk_level="green",
                    decision="deny",
                    status="failure",
                    error_code="PTA-NOTEBOOK-REQUEST-EXPIRED",
                    metadata={"access_request_id": request_id, "policy_version": request_row["policy_version"]},
                )
                uow.commit()
                post_commit_error = AppError("PTA-NOTEBOOK-REQUEST-EXPIRED", "Notebook access request has expired.", 410)
            else:
                try:
                    invocation = uow.core_ai_invocations.require(invocation_id)
                except KeyError as exc:
                    raise AppError("PTA-NOTEBOOK-DECIDER-0404", "Decision invocation was not found.", 404) from exc
                if invocation.get("status") != "completed" or not invocation.get("assistant_message_id"):
                    raise AppError(
                        "PTA-NOTEBOOK-DECIDER-INVALID-STATE",
                        "Notebook access decisions require a completed Core AI invocation.",
                        409,
                    )
                model = uow.model_instances.get(str(invocation["model_instance_id"]))
                if model is None:
                    raise AppError("PTA-NOTEBOOK-DECIDER-0404", "Decision model instance was not found.", 404)
                expected_core = str(request_row["target_core_ai_binding"])
                if (
                    invocation.get("system_identity_type") != "core_ai"
                    or invocation.get("core_ai_type") != expected_core
                    or invocation.get("core_ai_binding") != expected_core
                    or model.get("system_identity_type") != "core_ai"
                    or model.get("core_ai_binding") != expected_core
                ):
                    raise AppError("PTA-NOTEBOOK-DECIDER-0403", "Only the corresponding Core AI can decide this Notebook request.", 403)
                request_conversation_id = request_row.get("request_conversation_id")
                if request_conversation_id and str(invocation.get("conversation_id")) != str(request_conversation_id):
                    raise AppError(
                        "PTA-NOTEBOOK-DECIDER-SCOPE-0403",
                        "Decision invocation belongs to a different conversation.",
                        403,
                    )
                message_row = uow.connection.execute(
                    "SELECT active_version_id FROM messages WHERE id = ?",
                    (str(invocation["assistant_message_id"]),),
                ).fetchone()
                if message_row is None or not message_row["active_version_id"]:
                    raise AppError(
                        "PTA-NOTEBOOK-DECIDER-INVALID-STATE",
                        "Decision invocation has no frozen assistant message version.",
                        409,
                    )
                decision_message_version_id = str(message_row["active_version_id"])
                model_instance_id = str(model["id"])

                if normalized == "refused":
                    updated = uow.notebook_access.update_request_decision(
                        request_id,
                        status="refused",
                        model_instance_id=model_instance_id,
                        invocation_id=invocation_id,
                        message_version_id=decision_message_version_id,
                        reason_code=decision_reason_code,
                        decided_at=now_text,
                    )
                else:
                    access_code = self._code_generator()
                    if not isinstance(access_code, str) or len(access_code) != 4 or not access_code.isdigit():
                        raise AppError("PTA-NOTEBOOK-CODE-5000", "Notebook access code generator returned an invalid value.", 500)
                    salt = secrets.token_hex(16)
                    code_hash = self._code_hash(
                        code=access_code,
                        salt=salt,
                        request_id=str(request_row["id"]),
                        session_hash=str(request_row["requester_session_id_hash"]),
                        core=expected_core,
                        notebook_id=str(request_row["target_notebook_id"]),
                    )
                    expires_at = self._iso(now + timedelta(seconds=self._settings.notebook_access_code_ttl_seconds))
                    uow.notebook_access.create_grant(
                        request_id=request_id,
                        target_notebook_id=str(request_row["target_notebook_id"]),
                        target_core_ai_binding=expected_core,
                        requester_session_id_hash=str(request_row["requester_session_id_hash"]),
                        code_hash=code_hash,
                        code_salt=salt,
                        hash_algorithm="hmac-sha256",
                        secret_version=self._settings.notebook_access_secret_version,
                        policy_version=self._settings.notebook_access_policy_version,
                        expires_at=expires_at,
                        max_attempts=self._settings.notebook_access_max_attempts,
                        created_at=now_text,
                        metadata={"single_use": True},
                    )
                    updated = uow.notebook_access.update_request_decision(
                        request_id,
                        status="code_issued",
                        model_instance_id=model_instance_id,
                        invocation_id=invocation_id,
                        message_version_id=decision_message_version_id,
                        reason_code=decision_reason_code,
                        decided_at=now_text,
                    )
                uow.audit_logs.insert_event(
                    log_type="notebook_access",
                    action_type="private_notebook.access.decision",
                    event_name="private_notebook.access.decided.v1",
                    actor_type="core_ai",
                    actor_id=model_instance_id,
                    target_type="private_notebook",
                    target_id=str(request_row["target_notebook_id"]),
                    conversation_id=str(invocation["conversation_id"]),
                    message_id=str(invocation["assistant_message_id"]),
                    risk_level="green",
                    decision="allow" if normalized == "approved" else "deny",
                    status="success",
                    metadata={
                        "access_request_id": request_id,
                        "target_core_ai_binding": expected_core,
                        "decision": normalized,
                        "code_issued": normalized == "approved",
                        "decision_invocation_id": invocation_id,
                        "decision_message_version_id": decision_message_version_id,
                        "policy_version": self._settings.notebook_access_policy_version,
                    },
                )
                uow.commit()
                response = {"access_request": updated}
                if access_code is not None:
                    response["access_code"] = access_code

        if post_commit_error is not None:
            raise post_commit_error
        assert response is not None
        return response

    def verify_code(
        self,
        *,
        request_context: RequestContext,
        request_id: str,
        code: str,
        http_request_id: str | None = None,
    ) -> dict[str, Any]:
        self._require_root_user(request_context)
        now = self._now()
        now_text = self._iso(now)
        session_hash = self._session_hash(request_context.session_id)
        post_commit_error: AppError | None = None
        response: dict[str, Any] | None = None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.notebook_access is not None
            assert uow.audit_logs is not None
            try:
                request_row = uow.notebook_access.require_request(request_id)
                grant = uow.notebook_access.require_grant_by_request(request_id)
            except KeyError as exc:
                raise AppError("PTA-NOTEBOOK-CODE-0404", "Notebook access grant was not found.", 404) from exc
            if not hmac.compare_digest(str(request_row["requester_session_id_hash"]), session_hash):
                raise AppError("PTA-NOTEBOOK-CODE-SCOPE-0403", "Notebook access code belongs to another local session.", 403)
            status = str(grant["status"])
            if status == "locked":
                raise AppError("PTA-NOTEBOOK-CODE-LOCKED", "Notebook access code is locked.", 423)
            if status == "consumed":
                raise AppError("PTA-NOTEBOOK-CODE-CONSUMED", "Notebook access code has already been used.", 409)
            if status in {"expired", "revoked"} or request_row["status"] in {"refused", "cancelled", "expired", "locked"}:
                raise AppError("PTA-NOTEBOOK-CODE-INVALID-STATE", "Notebook access code is not active.", 409)
            if now >= self._parse_time(str(grant["expires_at"])):
                uow.notebook_access.mark_grant_status(str(grant["id"]), status="expired", updated_at=now_text)
                uow.notebook_access.set_request_status(request_id, status="expired", updated_at=now_text)
                uow.commit()
                post_commit_error = AppError("PTA-NOTEBOOK-CODE-EXPIRED", "Notebook access code has expired.", 410)
            else:
                supplied = code if isinstance(code, str) else ""
                expected = self._code_hash(
                    code=supplied,
                    salt=str(grant["code_salt"]),
                    request_id=request_id,
                    session_hash=session_hash,
                    core=str(grant["target_core_ai_binding"]),
                    notebook_id=str(grant["target_notebook_id"]),
                )
                if not (len(supplied) == 4 and supplied.isdigit() and hmac.compare_digest(expected, str(grant["code_hash"]))):
                    updated_grant = uow.notebook_access.record_failed_attempt(str(grant["id"]), updated_at=now_text)
                    if updated_grant["status"] == "locked":
                        uow.notebook_access.set_request_status(request_id, status="locked", updated_at=now_text)
                        error = AppError("PTA-NOTEBOOK-CODE-LOCKED", "Notebook access code is locked after too many failures.", 423)
                    else:
                        error = AppError("PTA-NOTEBOOK-CODE-INVALID", "Notebook access code is invalid.", 403)
                    uow.audit_logs.insert_event(
                        log_type="notebook_access",
                        action_type="private_notebook.access.verify",
                        event_name="private_notebook.access.verify_failed.v1",
                        actor_type="user",
                        actor_id=request_context.actor_id,
                        target_type="private_notebook",
                        target_id=str(grant["target_notebook_id"]),
                        scope_space_id=request_context.active_space_id,
                        risk_level="green",
                        decision="deny",
                        status="failure",
                        error_code=error.code,
                        request_id=http_request_id,
                        metadata={
                            "access_request_id": request_id,
                            "failed_attempts": updated_grant["failed_attempts"],
                            "max_attempts": updated_grant["max_attempts"],
                        },
                    )
                    uow.commit()
                    post_commit_error = error
                else:
                    token = secrets.token_urlsafe(32)
                    token_hash = self._token_hash(token)
                    session_expires = self._iso(now + timedelta(seconds=self._settings.notebook_read_session_ttl_seconds))
                    uow.notebook_access.mark_grant_status(str(grant["id"]), status="consumed", updated_at=now_text)
                    updated_request = uow.notebook_access.set_request_status(request_id, status="verified", updated_at=now_text)
                    read_session = uow.notebook_access.create_read_session(
                        grant_id=str(grant["id"]),
                        request_id=request_id,
                        token_hash=token_hash,
                        requester_session_id_hash=session_hash,
                        target_notebook_id=str(grant["target_notebook_id"]),
                        target_core_ai_binding=str(grant["target_core_ai_binding"]),
                        expires_at=session_expires,
                        policy_version=str(grant["policy_version"]),
                        created_at=now_text,
                        metadata={"read_only": True},
                    )
                    uow.audit_logs.insert_event(
                        log_type="notebook_access",
                        action_type="private_notebook.access.verify",
                        event_name="private_notebook.access.verified.v1",
                        actor_type="user",
                        actor_id=request_context.actor_id,
                        target_type="private_notebook",
                        target_id=str(grant["target_notebook_id"]),
                        scope_space_id=request_context.active_space_id,
                        risk_level="green",
                        decision="allow",
                        status="success",
                        request_id=http_request_id,
                        metadata={
                            "access_request_id": request_id,
                            "read_session_id": read_session["id"],
                            "target_core_ai_binding": grant["target_core_ai_binding"],
                            "policy_version": grant["policy_version"],
                        },
                    )
                    uow.commit()
                    response = {
                        "access_request": updated_request,
                        "read_token": token,
                        "read_session": self._public_read_session(read_session),
                    }
        if post_commit_error is not None:
            raise post_commit_error
        assert response is not None
        return response

    def read_view(
        self,
        *,
        request_context: RequestContext,
        core_ai_binding: str,
        read_token: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        self._require_root_user(request_context)
        core = self._normalize_core(core_ai_binding)
        now = self._now()
        now_text = self._iso(now)
        session_hash = self._session_hash(request_context.session_id)
        token_hash = self._token_hash(read_token)
        post_commit_error: AppError | None = None
        result: dict[str, Any] | None = None
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.notebook_access is not None
            assert uow.private_notebooks is not None
            assert uow.audit_logs is not None
            try:
                read_session = uow.notebook_access.require_read_session_by_hash(token_hash)
            except KeyError as exc:
                raise AppError("PTA-NOTEBOOK-READ-0403", "Notebook read session is invalid.", 403) from exc
            if read_session["status"] != "active":
                raise AppError("PTA-NOTEBOOK-READ-0403", "Notebook read session is not active.", 403)
            if now >= self._parse_time(str(read_session["expires_at"])):
                uow.notebook_access.set_read_session_status(str(read_session["id"]), status="expired", updated_at=now_text)
                uow.commit()
                post_commit_error = AppError("PTA-NOTEBOOK-READ-EXPIRED", "Notebook read session has expired.", 410)
            elif not hmac.compare_digest(str(read_session["requester_session_id_hash"]), session_hash):
                raise AppError("PTA-NOTEBOOK-READ-SCOPE-0403", "Notebook read session belongs to another local session.", 403)
            elif read_session["target_core_ai_binding"] != core:
                raise AppError("PTA-NOTEBOOK-READ-SCOPE-0403", "Notebook read session does not match the requested Core AI.", 403)
            else:
                notebook = uow.private_notebooks.require_notebook(str(read_session["target_notebook_id"]))
                pages = uow.private_notebooks.list_pages(str(notebook["id"]))
                safe_pages: list[dict[str, Any]] = []
                block_count = 0
                for page in pages:
                    blocks = uow.private_notebooks.list_blocks(str(page["id"]))
                    block_count += len(blocks)
                    safe_page = self._public_page(page)
                    safe_page["blocks"] = [self._public_block(block) for block in blocks]
                    safe_pages.append(safe_page)
                uow.notebook_access.touch_read_session(str(read_session["id"]), used_at=now_text)
                uow.audit_logs.insert_event(
                    log_type="notebook_access",
                    action_type="private_notebook.read_view",
                    event_name="private_notebook.read_view.opened.v1",
                    actor_type="user",
                    actor_id=request_context.actor_id,
                    target_type="private_notebook",
                    target_id=str(notebook["id"]),
                    scope_space_id=request_context.active_space_id,
                    risk_level="green",
                    decision="allow",
                    status="success",
                    request_id=request_id,
                    metadata={
                        "read_session_id": read_session["id"],
                        "target_core_ai_binding": core,
                        "page_count": len(safe_pages),
                        "block_count": block_count,
                        "policy_version": read_session["policy_version"],
                    },
                )
                uow.commit()
                result = {
                    "private_notebook": {
                        "id": notebook["id"],
                        "core_ai_type": notebook["core_ai_type"],
                        "title": notebook["title"],
                        "icon": notebook["icon"],
                    },
                    "pages": safe_pages,
                    "read_session": self._public_read_session(read_session),
                }
        if post_commit_error is not None:
            raise post_commit_error
        assert result is not None
        return result

    def revoke_read_session(self, *, request_context: RequestContext, read_token: str) -> dict[str, Any]:
        self._require_root_user(request_context)
        now_text = self._iso(self._now())
        token_hash = self._token_hash(read_token)
        session_hash = self._session_hash(request_context.session_id)
        with SQLiteUnitOfWork(self._settings.database_path) as uow:
            assert uow.notebook_access is not None
            try:
                read_session = uow.notebook_access.require_read_session_by_hash(token_hash)
            except KeyError as exc:
                raise AppError("PTA-NOTEBOOK-READ-0403", "Notebook read session is invalid.", 403) from exc
            if not hmac.compare_digest(str(read_session["requester_session_id_hash"]), session_hash):
                raise AppError("PTA-NOTEBOOK-READ-SCOPE-0403", "Notebook read session belongs to another local session.", 403)
            uow.notebook_access.set_read_session_status(str(read_session["id"]), status="revoked", updated_at=now_text)
            uow.commit()
        return {"status": "revoked"}

    def debug_safe_state(self) -> str:
        return json.dumps(
            {
                "policy_version": self._settings.notebook_access_policy_version,
                "secret_version": self._settings.notebook_access_secret_version,
                "request_ttl_seconds": self._settings.notebook_access_request_ttl_seconds,
                "code_ttl_seconds": self._settings.notebook_access_code_ttl_seconds,
                "max_attempts": self._settings.notebook_access_max_attempts,
                "read_session_ttl_seconds": self._settings.notebook_read_session_ttl_seconds,
            },
            sort_keys=True,
        )

    def _require_root_user(self, context: RequestContext) -> None:
        if context.actor_type != "user":
            raise AppError("PTA-NOTEBOOK-USER-0403", "A trusted local user session is required.", 403)
        if not context.is_root_scope:
            raise AppError("PTA-NOTEBOOK-SCOPE-0403", "Notebook access requests require Root Chat scope.", 403)

    def _normalize_core(self, value: str) -> str:
        core = value.strip().lower()
        if core not in CORE_AI_BINDINGS:
            raise AppError("PTA-NOTEBOOK-CORE-1000", "Unknown Core AI binding.", 400)
        return core

    def _generate_code(self) -> str:
        return f"{secrets.randbelow(10_000):04d}"

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @staticmethod
    def _iso(value: datetime) -> str:
        return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")

    @staticmethod
    def _parse_time(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)

    def _session_hash(self, session_id: str) -> str:
        return hmac.new(self._secret, f"session:{session_id}".encode("utf-8"), hashlib.sha256).hexdigest()

    def _code_hash(self, *, code: str, salt: str, request_id: str, session_hash: str, core: str, notebook_id: str) -> str:
        material = "|".join(
            (
                "notebook-code",
                self._settings.notebook_access_secret_version,
                salt,
                request_id,
                session_hash,
                core,
                notebook_id,
                code,
            )
        )
        return hmac.new(self._secret, material.encode("utf-8"), hashlib.sha256).hexdigest()

    def _token_hash(self, token: str) -> str:
        return hmac.new(self._secret, f"notebook-read-token:{token}".encode("utf-8"), hashlib.sha256).hexdigest()

    @staticmethod
    def _public_page(page: dict[str, Any]) -> dict[str, Any]:
        keys = ("id", "page_type", "title", "summary", "importance", "icon", "cover", "sort_order", "is_collapsed", "status")
        return {key: page.get(key) for key in keys}

    @staticmethod
    def _public_block(block: dict[str, Any]) -> dict[str, Any]:
        keys = ("id", "page_id", "block_type", "content", "summary", "importance", "sort_order", "is_collapsed", "status")
        return {key: block.get(key) for key in keys}

    @staticmethod
    def _public_read_session(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "target_core_ai_binding": row["target_core_ai_binding"],
            "expires_at": row["expires_at"],
            "status": row["status"],
            "policy_version": row["policy_version"],
        }

    @staticmethod
    def _resolve_secret(settings: Settings) -> bytes:
        configured = settings.notebook_access_secret or settings.local_session_secret
        if configured:
            return hashlib.sha256(configured.encode("utf-8")).digest()
        path = Path(settings.data_dir) / ".notebook_access_secret"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raw = path.read_bytes()
            if len(raw) >= 32:
                return raw[:32]
        raw = secrets.token_bytes(32)
        temp = path.with_suffix(".tmp")
        temp.write_bytes(raw)
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        temp.replace(path)
        return raw
