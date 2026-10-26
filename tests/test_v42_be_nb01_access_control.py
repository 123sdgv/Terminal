from __future__ import annotations

import hashlib
import importlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.db.uow import SQLiteUnitOfWork
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.private_notebook_service import PrivateNotebookService


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "app_env": "test",
        "data_dir": tmp_path,
        "debug": False,
        "local_session_secret": "test-local-session-secret-that-is-long-enough",
    }
    values.update(overrides)
    return Settings(**values)


def upgrade(tmp_path: Path, **overrides: Any) -> Settings:
    settings = make_settings(tmp_path, **overrides)
    DatabaseService(settings).upgrade()
    return settings


def root_context(*, session_id: str = "session-a") -> RequestContext:
    now = int(datetime.now(UTC).timestamp())
    return RequestContext(
        actor_type="user",
        actor_id="local-user",
        session_id=session_id,
        scope_type="root_chat",
        active_space_id="space-root",
        owning_room_id=None,
        can_manage_root=True,
        auth_source="test",
        issued_at=now,
        expires_at=now + 3600,
    )


def create_model(settings: Settings, *, identity: str, core: str | None, suffix: str) -> dict[str, Any]:
    runtime_role = "main_chat" if identity == "core_ai" else "search_compressor" if identity == "compression_worker" else "creative_assistant"
    return ModelInstanceService(settings).create_model_instance(
        provider_name="openrouter",
        api_base_url="https://openrouter.example/v1",
        api_key_ref="secret-ref",
        upstream_model_id=f"model-{suffix}",
        user_display_name=f"model {suffix}",
        system_identity_type=identity,
        core_ai_binding=core,
        runtime_role=runtime_role,
        owner_scope_type="global" if identity == "core_ai" else "tool_scoped",
        is_default_for_binding=identity == "core_ai",
    )


def notebook_for(settings: Settings, core: str) -> dict[str, Any]:
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.private_notebooks is not None
        uow.private_notebooks.ensure_core_notebooks()
        notebook = next(item for item in uow.private_notebooks.list_notebooks() if item["core_ai_type"] == core)
        uow.commit()
    return notebook


def page_for(settings: Settings, notebook_id: str) -> dict[str, Any]:
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.private_notebooks is not None
        page = uow.private_notebooks.list_pages(notebook_id)[0]
        uow.commit()
    return page


def create_request_anchor(settings: Settings, *, title: str) -> tuple[dict[str, Any], dict[str, Any]]:
    service = ConversationService(settings)
    conversation = service.create_conversation(space_id="space-root", title=title)
    message = service.add_message(
        conversation_id=str(conversation["id"]),
        role="user",
        content="Please ask the corresponding Core AI for Notebook access.",
        author_type="user",
    )["message"]
    return conversation, message


def access_service(settings: Settings, **kwargs: Any) -> Any:
    try:
        module = importlib.import_module("private_ai_terminal.services.notebook_access_service")
    except ModuleNotFoundError:
        pytest.fail("NotebookAccessService is not implemented yet.")
    cls = getattr(module, "NotebookAccessService", None)
    if cls is None:
        pytest.fail("NotebookAccessService is not implemented yet.")
    return cls(settings, **kwargs)


def all_db_text(settings: Settings, table: str) -> str:
    connection = connect_sqlite(settings.database_path)
    try:
        rows = connection.execute(f"SELECT * FROM {table}").fetchall()
        return json.dumps([dict(row) for row in rows], ensure_ascii=False, sort_keys=True)
    finally:
        close_quietly(connection)


def create_completed_decision_invocation(
    settings: Settings,
    *,
    identity: str,
    model_core: str | None,
    claimed_core: str,
    suffix: str,
    conversation_id: str,
) -> dict[str, Any]:
    model = create_model(settings, identity=identity, core=model_core, suffix=suffix)
    conversation_service = ConversationService(settings)
    conversation = conversation_service.get_conversation_view(conversation_id)["conversation"]
    user = conversation_service.add_message(
        conversation_id=conversation_id,
        role="user",
        content="May I read your private Notebook?",
        author_type="user",
    )["message"]
    assistant = conversation_service.add_message(
        conversation_id=conversation_id,
        branch_id=str(conversation["active_branch_id"]),
        parent_message_id=str(user["id"]),
        role="assistant",
        content="Notebook access decision recorded.",
        author_type="core_ai" if identity == "core_ai" else identity,
        author_model_instance_id=str(model["id"]),
    )["message"]
    with SQLiteUnitOfWork(settings.database_path) as uow:
        assert uow.core_ai_invocations is not None
        invocation = uow.core_ai_invocations.create(
            request_id=f"decision-{suffix}",
            conversation_id=conversation_id,
            branch_id=str(conversation["active_branch_id"]),
            user_message_id=str(user["id"]),
            core_ai_type=claimed_core,
            model_instance_id=str(model["id"]),
            upstream_model_id=str(model["upstream_model_id"]),
            user_display_name=str(model["user_display_name"]),
            system_identity_type=identity,
            core_ai_binding=claimed_core,
            runtime_role=str(model["runtime_role"]),
            metadata={"operation": "notebook_access_decision"},
        )
        invocation = uow.core_ai_invocations.update_status(
            str(invocation["id"]),
            status="completed",
            assistant_message_id=str(assistant["id"]),
            metadata={"operation": "notebook_access_decision"},
        )
        uow.commit()
    return {"model": model, "invocation": invocation, "assistant": assistant}


def issue_approved_code(settings: Settings, *, session_id: str = "session-a", code: str = "0042") -> tuple[Any, RequestContext, dict[str, Any], str]:
    service = access_service(settings, code_generator=lambda: code)
    context = root_context(session_id=session_id)
    conversation, request_message = create_request_anchor(settings, title="Notebook access")
    request_row = service.request_access(
        request_context=context,
        core_ai_binding="gpt",
        conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]),
        idempotency_key=f"request-{session_id}",
    )["access_request"]
    proof = create_completed_decision_invocation(
        settings,
        identity="core_ai",
        model_core="gpt",
        claimed_core="gpt",
        suffix=f"gpt-{session_id}",
        conversation_id=str(conversation["id"]),
    )
    decision = service.decide_access(
        request_id=str(request_row["id"]),
        decision="approved",
        decision_invocation_id=str(proof["invocation"]["id"]),
    )
    return service, context, request_row, str(decision["access_code"])


def test_user_without_grant_cannot_read_notebook_at_service_or_http_layer(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    notebook = notebook_for(settings, "gpt")
    service = PrivateNotebookService(settings)
    with pytest.raises(AppError) as list_error:
        service.list_notebooks(actor_type="user")
    assert list_error.value.status_code == 403
    with pytest.raises(AppError) as read_error:
        service.get_notebook(notebook_id=str(notebook["id"]), actor_type="user")
    assert read_error.value.status_code == 403


def test_migration_0028_creates_access_request_grant_and_read_session_tables(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    connection = connect_sqlite(settings.database_path)
    try:
        tables = {str(row["name"]) for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        current = connection.execute("SELECT version FROM schema_migrations ORDER BY rowid DESC LIMIT 1").fetchone()[0]
    finally:
        close_quietly(connection)
    assert current == "20260801_0039_v42_worldbook_contracts"
    assert {"notebook_access_requests", "notebook_access_grants", "notebook_read_sessions"}.issubset(tables)


def test_access_request_binds_trusted_user_session_core_conversation_and_message(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    context = root_context(session_id="trusted-session")
    conversation, request_message = create_request_anchor(settings, title="binding")
    result = access_service(settings).request_access(
        request_context=context,
        core_ai_binding="gpt",
        conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]),
        idempotency_key="request-a",
    )["access_request"]
    assert result["status"] == "requested"
    assert result["target_core_ai_binding"] == "gpt"
    assert result["request_conversation_id"] == conversation["id"]
    assert result["request_message_id"] == request_message["id"]
    assert result["requester_session_id_hash"] != context.session_id


def test_access_request_idempotency_does_not_create_duplicates(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = access_service(settings)
    context = root_context()
    conversation, request_message = create_request_anchor(settings, title="idempotency")
    kwargs = {
        "request_context": context,
        "core_ai_binding": "gpt",
        "conversation_id": str(conversation["id"]),
        "message_id": str(request_message["id"]),
        "idempotency_key": "same-key",
    }
    first = service.request_access(**kwargs)["access_request"]
    second = service.request_access(**kwargs)["access_request"]
    assert first["id"] == second["id"]
    connection = connect_sqlite(settings.database_path)
    try:
        count = connection.execute("SELECT COUNT(*) FROM notebook_access_requests").fetchone()[0]
    finally:
        close_quietly(connection)
    assert count == 1


def test_wrong_core_ai_cannot_decide_or_issue_notebook_access_code(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = access_service(settings, code_generator=lambda: "1234")
    conversation, request_message = create_request_anchor(settings, title="wrong core")
    request_row = service.request_access(
        request_context=root_context(), core_ai_binding="gpt", conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]), idempotency_key="wrong-core"
    )["access_request"]
    proof = create_completed_decision_invocation(
        settings, identity="core_ai", model_core="claude", claimed_core="claude", suffix="claude-wrong", conversation_id=str(conversation["id"])
    )
    with pytest.raises(AppError) as error:
        service.decide_access(request_id=str(request_row["id"]), decision="approved", decision_invocation_id=str(proof["invocation"]["id"]))
    assert error.value.status_code == 403
    assert "1234" not in all_db_text(settings, "notebook_access_grants")


def test_external_and_compression_models_cannot_decide_verify_or_read(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = access_service(settings, code_generator=lambda: "1234")
    conversation, request_message = create_request_anchor(settings, title="non-core")
    request_row = service.request_access(
        request_context=root_context(), core_ai_binding="gpt", conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]), idempotency_key="non-core"
    )["access_request"]
    for identity in ("room_external_model", "compression_worker"):
        proof = create_completed_decision_invocation(
            settings,
            identity=identity,
            model_core=None,
            claimed_core="gpt",
            suffix=identity,
            conversation_id=str(conversation["id"]),
        )
        with pytest.raises(AppError) as error:
            service.decide_access(
                request_id=str(request_row["id"]), decision="approved", decision_invocation_id=str(proof["invocation"]["id"])
            )
        assert error.value.status_code == 403


def test_refusal_never_creates_code_or_read_session(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = access_service(settings, code_generator=lambda: "1234")
    conversation, request_message = create_request_anchor(settings, title="refusal")
    request_row = service.request_access(
        request_context=root_context(), core_ai_binding="gpt", conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]), idempotency_key="refuse"
    )["access_request"]
    proof = create_completed_decision_invocation(
        settings, identity="core_ai", model_core="gpt", claimed_core="gpt", suffix="gpt-refuse", conversation_id=str(conversation["id"])
    )
    result = service.decide_access(
        request_id=str(request_row["id"]), decision="refused", decision_invocation_id=str(proof["invocation"]["id"])
    )
    assert result["access_request"]["status"] == "refused"
    assert "access_code" not in result
    connection = connect_sqlite(settings.database_path)
    try:
        assert connection.execute("SELECT COUNT(*) FROM notebook_access_grants").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM notebook_read_sessions").fetchone()[0] == 0
    finally:
        close_quietly(connection)


def test_access_code_is_four_digits_and_plaintext_never_reaches_database_or_logs(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service, _, _, code = issue_approved_code(settings, code="0042")
    assert re.fullmatch(r"\d{4}", code)
    database_text = all_db_text(settings, "notebook_access_grants") + all_db_text(settings, "logs") + all_db_text(settings, "pending_changes")
    # Match the four-digit code as a standalone plaintext token. A raw substring
    # check is flaky because timestamps and hashes may coincidentally contain the
    # same four digits without storing the access code.
    plaintext_code = re.compile(rf"(?<![0-9A-Za-z]){re.escape(code)}(?![0-9A-Za-z])")
    assert plaintext_code.search(database_text) is None
    assert "0042" not in service.debug_safe_state()


def test_code_hash_uses_secret_salt_and_versioned_policy_not_plain_sha256(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    _, _, _, code = issue_approved_code(settings, code="1234")
    connection = connect_sqlite(settings.database_path)
    try:
        grant = dict(connection.execute("SELECT * FROM notebook_access_grants").fetchone())
    finally:
        close_quietly(connection)
    assert grant["code_hash"] != hashlib.sha256(code.encode()).hexdigest()
    assert grant["code_salt"]
    assert grant["hash_algorithm"] == "hmac-sha256"
    assert grant["secret_version"]
    assert grant["policy_version"]


def test_expired_code_is_rejected(tmp_path: Path) -> None:
    current = datetime(2026, 7, 30, 12, 0, tzinfo=UTC)
    settings = upgrade(tmp_path, notebook_access_code_ttl_seconds=60)
    service = access_service(settings, code_generator=lambda: "1234", clock=lambda: current)
    context = root_context()
    conversation, request_message = create_request_anchor(settings, title="expiry")
    request_row = service.request_access(
        request_context=context, core_ai_binding="gpt", conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]), idempotency_key="expiry"
    )["access_request"]
    proof = create_completed_decision_invocation(
        settings, identity="core_ai", model_core="gpt", claimed_core="gpt", suffix="gpt-expiry", conversation_id=str(conversation["id"])
    )
    service.decide_access(
        request_id=str(request_row["id"]), decision="approved", decision_invocation_id=str(proof["invocation"]["id"])
    )
    service.set_clock_for_test(lambda: current + timedelta(seconds=61))
    with pytest.raises(AppError) as error:
        service.verify_code(request_context=context, request_id=request_row["id"], code="1234")
    assert error.value.code == "PTA-NOTEBOOK-CODE-EXPIRED"


def test_failed_attempts_lock_grant_atomically(tmp_path: Path) -> None:
    settings = upgrade(tmp_path, notebook_access_max_attempts=3)
    service, context, request_row, _ = issue_approved_code(settings, code="1234")
    for _ in range(3):
        with pytest.raises(AppError):
            service.verify_code(request_context=context, request_id=request_row["id"], code="9999")
    with pytest.raises(AppError) as locked:
        service.verify_code(request_context=context, request_id=request_row["id"], code="1234")
    assert locked.value.code == "PTA-NOTEBOOK-CODE-LOCKED"


def test_single_use_code_cannot_be_replayed(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service, context, request_row, code = issue_approved_code(settings, code="1234")
    first = service.verify_code(request_context=context, request_id=request_row["id"], code=code)
    assert first["read_token"]
    with pytest.raises(AppError) as replay:
        service.verify_code(request_context=context, request_id=request_row["id"], code=code)
    assert replay.value.code in {"PTA-NOTEBOOK-CODE-CONSUMED", "PTA-NOTEBOOK-CODE-INVALID-STATE"}


def test_code_is_bound_to_requester_session_request_core_and_notebook(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service, _, request_row, code = issue_approved_code(settings, session_id="session-a", code="1234")
    with pytest.raises(AppError) as wrong_session:
        service.verify_code(request_context=root_context(session_id="session-b"), request_id=request_row["id"], code=code)
    assert wrong_session.value.status_code == 403


def test_read_token_is_hashed_scoped_expiring_and_revocable(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service, context, request_row, code = issue_approved_code(settings, code="1234")
    verified = service.verify_code(request_context=context, request_id=request_row["id"], code=code)
    token = str(verified["read_token"])
    assert token
    database_text = all_db_text(settings, "notebook_read_sessions")
    assert token not in database_text
    assert service.read_view(request_context=context, core_ai_binding="gpt", read_token=token)["private_notebook"]["core_ai_type"] == "gpt"
    service.revoke_read_session(request_context=context, read_token=token)
    with pytest.raises(AppError):
        service.read_view(request_context=context, core_ai_binding="gpt", read_token=token)


def test_verified_read_view_cannot_list_or_open_other_notebooks(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service, context, request_row, code = issue_approved_code(settings, code="1234")
    token = service.verify_code(request_context=context, request_id=request_row["id"], code=code)["read_token"]
    with pytest.raises(AppError) as wrong_core:
        service.read_view(request_context=context, core_ai_binding="claude", read_token=token)
    assert wrong_core.value.status_code == 403


def test_notebook_page_and_block_bodies_never_reach_ordinary_logs(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PrivateNotebookService(settings)
    gpt = create_model(settings, identity="core_ai", core="gpt", suffix="gpt-log")
    notebook = notebook_for(settings, "gpt")
    page_sentinel = "NB_PAGE_BODY_SENTINEL_9831"
    block_sentinel = "NB_BLOCK_BODY_SENTINEL_2746"
    page = service.create_page(
        notebook_id=str(notebook["id"]),
        title="safe title",
        summary=page_sentinel,
        actor_type="core_ai",
        model_instance_id=gpt["id"],
    )["page"]
    service.create_block(
        page_id=str(page["id"]),
        content=block_sentinel,
        summary=block_sentinel,
        actor_type="core_ai",
        model_instance_id=gpt["id"],
    )
    logs_text = all_db_text(settings, "logs")
    assert page_sentinel not in logs_text
    assert block_sentinel not in logs_text


def test_notebook_promotion_pending_never_contains_source_body_and_user_cannot_propose(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PrivateNotebookService(settings)
    gpt = create_model(settings, identity="core_ai", core="gpt", suffix="gpt-promo")
    notebook = notebook_for(settings, "gpt")
    source_page = "NB_SOURCE_PAGE_SENTINEL_4411"
    source_block = "NB_SOURCE_BLOCK_SENTINEL_5522"
    page = service.create_page(
        notebook_id=str(notebook["id"]),
        title="source",
        summary=source_page,
        actor_type="core_ai",
        model_instance_id=gpt["id"],
    )["page"]
    service.create_block(
        page_id=str(page["id"]),
        content=source_block,
        summary=source_block,
        actor_type="core_ai",
        model_instance_id=gpt["id"],
    )
    with pytest.raises(AppError):
        service.propose_promote_to_public_core(page_id=str(page["id"]), actor_type="user", title="candidate", content="new public candidate")
    service.propose_promote_to_public_core(
        page_id=str(page["id"]),
        actor_type="core_ai",
        model_instance_id=gpt["id"],
        title="candidate",
        summary="candidate summary",
        content="new public candidate",
    )
    pending_text = all_db_text(settings, "pending_changes")
    assert source_page not in pending_text
    assert source_block not in pending_text
    assert "new public candidate" in pending_text


def test_core_ai_notebook_autonomy_does_not_create_generic_pending_change(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = PrivateNotebookService(settings)
    gpt = create_model(settings, identity="core_ai", core="gpt", suffix="gpt-auto")
    notebook = notebook_for(settings, "gpt")
    page = service.create_page(
        notebook_id=str(notebook["id"]),
        title="autonomous important page",
        importance="important",
        actor_type="core_ai",
        model_instance_id=gpt["id"],
    )["page"]
    result = service.delete_page_autonomously(
        page_id=str(page["id"]),
        model_instance_id=gpt["id"],
        reason="core AI cleanup",
    )
    assert result["page"]["status"] == "archived"
    connection = connect_sqlite(settings.database_path)
    try:
        count = connection.execute("SELECT COUNT(*) FROM pending_changes").fetchone()[0]
    finally:
        close_quietly(connection)
    assert count == 0



def test_concurrent_access_requests_for_same_session_and_core_return_one_active_request(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    context = root_context(session_id="request-race")
    service = access_service(settings)
    conversation, request_message = create_request_anchor(settings, title="request race")

    def create(key: str) -> str:
        return str(
            service.request_access(
                request_context=context,
                core_ai_binding="gpt",
                conversation_id=str(conversation["id"]),
                message_id=str(request_message["id"]),
                idempotency_key=key,
            )["access_request"]["id"]
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(create, ("race-a", "race-b")))
    assert len(set(ids)) == 1
    connection = connect_sqlite(settings.database_path)
    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM notebook_access_requests WHERE status IN ('requested', 'code_issued')"
        ).fetchone()[0]
    finally:
        close_quietly(connection)
    assert count == 1


def test_decision_requires_completed_server_invocation_in_same_conversation(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    service = access_service(settings, code_generator=lambda: "1234")
    first, request_message = create_request_anchor(settings, title="request conversation")
    second, _ = create_request_anchor(settings, title="wrong conversation")
    request_row = service.request_access(
        request_context=root_context(),
        core_ai_binding="gpt",
        conversation_id=str(first["id"]),
        message_id=str(request_message["id"]),
        idempotency_key="conversation-bound",
    )["access_request"]
    proof = create_completed_decision_invocation(
        settings,
        identity="core_ai",
        model_core="gpt",
        claimed_core="gpt",
        suffix="gpt-other-conversation",
        conversation_id=str(second["id"]),
    )
    with pytest.raises(AppError) as error:
        service.decide_access(
            request_id=str(request_row["id"]),
            decision="approved",
            decision_invocation_id=str(proof["invocation"]["id"]),
        )
    assert error.value.code == "PTA-NOTEBOOK-DECIDER-SCOPE-0403"


def test_expired_request_cannot_be_approved_and_is_frozen_expired(tmp_path: Path) -> None:
    current = datetime(2026, 7, 30, 12, 0, tzinfo=UTC)
    settings = upgrade(tmp_path)
    service = access_service(settings, code_generator=lambda: "1234", clock=lambda: current)
    conversation, request_message = create_request_anchor(settings, title="expired request")
    request_row = service.request_access(
        request_context=root_context(),
        core_ai_binding="gpt",
        conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]),
        idempotency_key="request-expired",
    )["access_request"]
    proof = create_completed_decision_invocation(
        settings,
        identity="core_ai",
        model_core="gpt",
        claimed_core="gpt",
        suffix="gpt-expired-request",
        conversation_id=str(conversation["id"]),
    )
    service.set_clock_for_test(lambda: current + timedelta(hours=1, microseconds=1))
    with pytest.raises(AppError) as error:
        service.decide_access(
            request_id=str(request_row["id"]),
            decision="approved",
            decision_invocation_id=str(proof["invocation"]["id"]),
        )
    assert error.value.code == "PTA-NOTEBOOK-REQUEST-EXPIRED"
    connection = connect_sqlite(settings.database_path)
    try:
        row = connection.execute("SELECT status FROM notebook_access_requests WHERE id = ?", (request_row["id"],)).fetchone()
        grant_count = connection.execute("SELECT COUNT(*) FROM notebook_access_grants").fetchone()[0]
    finally:
        close_quietly(connection)
    assert row["status"] == "expired"
    assert grant_count == 0


def test_concurrent_correct_code_submissions_create_exactly_one_read_session(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    _, context, request_row, code = issue_approved_code(settings, session_id="verify-race", code="1234")

    def verify() -> tuple[str, str]:
        service = access_service(settings)
        try:
            result = service.verify_code(request_context=context, request_id=str(request_row["id"]), code=code)
            return ("success", str(result["read_token"]))
        except AppError as exc:
            return ("error", exc.code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: verify(), range(2)))
    assert sum(1 for kind, _ in results if kind == "success") == 1
    assert sum(1 for kind, _ in results if kind == "error") == 1
    connection = connect_sqlite(settings.database_path)
    try:
        session_count = connection.execute("SELECT COUNT(*) FROM notebook_read_sessions").fetchone()[0]
        grant = connection.execute("SELECT status FROM notebook_access_grants").fetchone()
    finally:
        close_quietly(connection)
    assert session_count == 1
    assert grant["status"] == "consumed"


def test_read_session_expires_at_boundary_and_cannot_be_reused(tmp_path: Path) -> None:
    current = datetime(2026, 7, 30, 12, 0, tzinfo=UTC)
    settings = upgrade(tmp_path, notebook_read_session_ttl_seconds=60)
    service = access_service(settings, code_generator=lambda: "1234", clock=lambda: current)
    context = root_context(session_id="read-expiry")
    conversation, request_message = create_request_anchor(settings, title="read expiry")
    request_row = service.request_access(
        request_context=context,
        core_ai_binding="gpt",
        conversation_id=str(conversation["id"]),
        message_id=str(request_message["id"]),
        idempotency_key="read-expiry",
    )["access_request"]
    proof = create_completed_decision_invocation(
        settings,
        identity="core_ai",
        model_core="gpt",
        claimed_core="gpt",
        suffix="gpt-read-expiry",
        conversation_id=str(conversation["id"]),
    )
    code = service.decide_access(
        request_id=str(request_row["id"]),
        decision="approved",
        decision_invocation_id=str(proof["invocation"]["id"]),
    )["access_code"]
    token = service.verify_code(request_context=context, request_id=str(request_row["id"]), code=str(code))["read_token"]
    service.set_clock_for_test(lambda: current + timedelta(seconds=60))
    with pytest.raises(AppError) as error:
        service.read_view(request_context=context, core_ai_binding="gpt", read_token=str(token))
    assert error.value.code == "PTA-NOTEBOOK-READ-EXPIRED"


def test_migration_0027_to_0028_preserves_notebook_content_counts_hashes_and_integrity(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0039_v42_worldbook_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260801_0038_v42_skill_contracts"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0037_v42_trusted_media_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0036_v42_trusted_mcp_runner"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0035_v42_trusted_search_provider"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0034_v42_cli_runtime_readiness"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0033_v42_trusted_runtime_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0032_v42_capability_context_results"
    assert runner.downgrade_latest_for_restore_drill() == "20260731_0031_v42_memory_recall"
    assert runner.downgrade_latest_for_restore_drill() == "20260730_0030_v42_capability_registry"
    assert runner.downgrade_latest_for_restore_drill() == "20260730_0029_v42_permission_kernel"
    assert runner.downgrade_latest_for_restore_drill() == "20260730_0028_v42_notebook_access"
    connection = connect_sqlite(settings.database_path)
    try:
        page = connection.execute("SELECT id FROM private_notebook_pages ORDER BY id LIMIT 1").fetchone()
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE private_notebook_pages SET summary = ? WHERE id = ?",
            ("NB_MIGRATION_PAGE_SENTINEL_7201", page["id"]),
        )
        block = connection.execute(
            "SELECT id FROM private_notebook_blocks WHERE page_id = ? ORDER BY id LIMIT 1",
            (page["id"],),
        ).fetchone()
        if block is None:
            connection.execute(
                """
                INSERT INTO private_notebook_blocks(
                    id, page_id, block_type, content, summary, importance, sort_order,
                    is_collapsed, status, created_at, updated_at, metadata_json
                ) VALUES ('nb-migration-block', ?, 'text', ?, ?, 'normal', 0, 0, 'active', ?, ?, '{}')
                """,
                (page["id"], "NB_MIGRATION_BLOCK_SENTINEL_7202", "migration", datetime.now(UTC).isoformat(), datetime.now(UTC).isoformat()),
            )
        else:
            connection.execute(
                "UPDATE private_notebook_blocks SET content = ? WHERE id = ?",
                ("NB_MIGRATION_BLOCK_SENTINEL_7202", block["id"]),
            )
        connection.execute("COMMIT")
        before_rows = [dict(row) for row in connection.execute(
            "SELECT id, notebook_id, title, summary, status FROM private_notebook_pages ORDER BY id"
        )]
        before_blocks = [dict(row) for row in connection.execute(
            "SELECT id, page_id, block_type, content, summary, status FROM private_notebook_blocks ORDER BY id"
        )]
    finally:
        close_quietly(connection)
    before_hash = hashlib.sha256(json.dumps([before_rows, before_blocks], ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    assert runner.upgrade() == [
        "20260730_0028_v42_notebook_access",
        "20260730_0029_v42_permission_kernel",
        "20260730_0030_v42_capability_registry",
        "20260731_0031_v42_memory_recall",
        "20260731_0032_v42_capability_context_results",
        "20260731_0033_v42_trusted_runtime_results",
        "20260731_0034_v42_cli_runtime_readiness",
        "20260731_0035_v42_trusted_search_provider",
        "20260731_0036_v42_trusted_mcp_runner",
        "20260731_0037_v42_trusted_media_provider",
        "20260801_0038_v42_skill_contracts",
        "20260801_0039_v42_worldbook_contracts",
    ]
    connection = connect_sqlite(settings.database_path)
    try:
        after_rows = [dict(row) for row in connection.execute(
            "SELECT id, notebook_id, title, summary, status FROM private_notebook_pages ORDER BY id"
        )]
        after_blocks = [dict(row) for row in connection.execute(
            "SELECT id, page_id, block_type, content, summary, status FROM private_notebook_blocks ORDER BY id"
        )]
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        close_quietly(connection)
    after_hash = hashlib.sha256(json.dumps([after_rows, after_blocks], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    assert after_hash == before_hash
    assert integrity == "ok"

def test_new_public_api_contract_uses_trusted_session_and_excludes_actor_model_notebook_ids(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    client.get("/")
    schema = client.get("/openapi.json").json()
    request_schema = schema["components"]["schemas"]["NotebookAccessRequestPayload"]
    properties = set(request_schema.get("properties", {}))
    assert {"core_ai_binding", "idempotency_key"}.issubset(properties)
    assert not {"actor_type", "actor_id", "model_instance_id", "notebook_id"}.intersection(properties)
    paths = schema["paths"]
    assert "/api/notebook/request-access" in paths
    assert "/api/notebook/verify-code" in paths
    assert "/api/notebook/{core_ai_binding}/read-view" in paths


def test_old_private_notebook_routes_stay_403_while_new_flow_is_available(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    client.get("/")
    notebook = notebook_for(settings, "gpt")
    old = client.get(f"/api/private-notebooks/{notebook['id']}")
    assert old.status_code == 403
    conversation, request_message = create_request_anchor(settings, title="api request")
    new = client.post(
        "/api/notebook/request-access",
        json={
            "core_ai_binding": "gpt",
            "conversation_id": conversation["id"],
            "message_id": request_message["id"],
            "idempotency_key": "api-request",
        },
    )
    assert new.status_code == 200
    assert new.json()["access_request"]["status"] == "requested"
