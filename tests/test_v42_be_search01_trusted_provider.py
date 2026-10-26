from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.db.connection import close_quietly, connect_sqlite
from private_ai_terminal.db.migration_runner import MigrationRunner
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.domain.request_context import RequestContext
from private_ai_terminal.providers.contracts import ProviderError
from private_ai_terminal.search.contracts import SearchProviderRequest, SearchProviderResponse
from private_ai_terminal.search.registry import SearchProviderRegistry
from private_ai_terminal.services.api_key_service import ApiKeyService
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService
from private_ai_terminal.services.search_service import SearchService

LATEST = "20260801_0039_v42_worldbook_contracts"
SKILL01 = "20260801_0038_v42_skill_contracts"
MEDIA01 = "20260731_0037_v42_trusted_media_provider"
MCP01 = "20260731_0036_v42_trusted_mcp_runner"
SEARCH01 = "20260731_0035_v42_trusted_search_provider"
EXEC01 = "20260731_0034_v42_cli_runtime_readiness"


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings(app_env="test", data_dir=tmp_path / "data", cli_runtime_kind="fake")
    DatabaseService(settings).upgrade()
    return settings


def create_core(settings: Settings, *, upstream: str = "search01-core") -> dict[str, Any]:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id=upstream,
        user_display_name="SEARCH01 Core",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )


def request_context() -> RequestContext:
    return RequestContext(
        actor_type="user",
        actor_id="test-local-user",
        session_id="search01-test-session",
        scope_type="root_chat",
        active_space_id="space-root",
        owning_room_id=None,
        can_manage_root=True,
        auth_source="test_fixture",
        issued_at=0,
        expires_at=2_147_483_647,
    )


def apply_pending(client: TestClient, response, *, result_key: str) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    confirmed = client.post(f"/api/pending-changes/{pending_id}/confirm", json={})
    assert confirmed.status_code == 200, confirmed.text
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"][result_key]


def mount_and_select(client: TestClient, *, turn_id: str) -> None:
    proposal = client.post(
        "/api/capabilities/spaces/space-root/bindings",
        headers={"X-Idempotency-Key": f"search01:web-search:{turn_id}"},
        json={"capability_key": "web_search", "binding_policy": {"source": "search01-test"}},
    )
    apply_pending(client, proposal, result_key="binding")
    selected = client.put(
        f"/api/capabilities/turns/{turn_id}/selection",
        json={"space_id": "space-root", "capability_keys": ["web_search"]},
    )
    assert selected.status_code == 200, selected.text


class FakeSearchProvider:
    provider_name = "fake_search"

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def search(self, request: SearchProviderRequest, *, api_key: str) -> SearchProviderResponse:
        self.calls.append({"request": request, "api_key": api_key})
        return SearchProviderResponse(
            provider_name=self.provider_name,
            results=(
                {
                    "title": "Trusted result",
                    "url": "https://example.com/trusted",
                    "source_name": "example.com",
                    "snippet": "Server-owned trusted Search Provider evidence.",
                    "published_at": "2026-07-31",
                    "credibility_label": "provider_unverified",
                    "metadata": {"provider_result_type": "search_result"},
                },
            ),
            request_metadata={"result_limit": request.result_limit, "raw_secret_stored": False},
            response_metadata={"http_status": 200, "raw_response_stored": False},
        )


class FailingSearchProvider:
    provider_name = "failing_search"

    def search(self, request: SearchProviderRequest, *, api_key: str) -> SearchProviderResponse:
        raise ProviderError(
            "PTA-SEARCH-PROVIDER-TEST",
            "Search Provider test failure.",
            retryable=True,
            status_code=502,
        )


def build_context(
    settings: Settings,
    *,
    conversation_id: str,
    model_id: str,
    turn_id: str,
    run_ids: list[str] | None,
) -> Any:
    return ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id=f"search01-build:{turn_id}:{','.join(run_ids or [])}",
            conversation_id=conversation_id,
            branch_id=None,
            model_instance_id=model_id,
            space_id="space-root",
            turn_id=turn_id,
            requested_sources=("system_identity", "messages", "web_search"),
            required_sources=("system_identity", "messages"),
            metadata={"search_run_ids": run_ids} if run_ids is not None else {},
        )
    )


def test_search01_migration_is_latest_reversible_and_marks_registry_available(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    assert DatabaseService(settings).status()["current_version"] == LATEST
    connection = connect_sqlite(settings.database_path)
    try:
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(search_runs)").fetchall()}
        indexes = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        registry = connection.execute(
            "SELECT lifecycle_state, metadata_json FROM capability_registry WHERE capability_key = 'web_search'"
        ).fetchone()
    finally:
        close_quietly(connection)
    assert {
        "execution_mode",
        "provider_name",
        "capability_invocation_id",
        "capability_context_result_id",
        "provider_request_hash",
        "provider_response_hash",
        "provider_started_at",
        "provider_finished_at",
    } <= columns
    assert "search_runs_capability_invocation_uidx" in indexes
    assert "search_runs_capability_result_uidx" in indexes
    assert registry["lifecycle_state"] == "available"
    metadata = json.loads(registry["metadata_json"])
    assert metadata["trusted_provider_names"] == ["brave_web"]
    assert metadata["client_raw_results_trusted"] == 0

    runner = MigrationRunner(settings.database_path)
    assert runner.downgrade_latest_for_restore_drill() == LATEST
    assert runner.status()["current_version"] == SKILL01
    assert runner.downgrade_latest_for_restore_drill() == SKILL01
    assert runner.status()["current_version"] == MEDIA01
    assert runner.downgrade_latest_for_restore_drill() == MEDIA01
    assert runner.status()["current_version"] == MCP01
    assert runner.upgrade() == [MEDIA01, SKILL01, LATEST]


def test_trusted_provider_freezes_result_requires_user_grant_and_explicit_selection(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="trusted search")
    ConversationService(settings).add_message(
        conversation_id=str(conversation["id"]), role="user", content="Use only explicitly granted trusted search evidence."
    )
    turn_id = "search01-turn"
    mount_and_select(client, turn_id=turn_id)
    key = ApiKeyService(settings).create_api_key_ref(
        provider_name="fake_search",
        key_alias="search01-test-key",
        secret_value="search01-super-secret",
    )
    fake = FakeSearchProvider()
    service = SearchService(settings, provider_registry=SearchProviderRegistry({"fake_search": fake}))
    config = service.create_config(
        project_id=None,
        name="Fake trusted provider",
        provider_name="fake_search",
        api_key_ref=str(key["id"]),
        default_result_limit=3,
    )["search_tool_config"]
    executed = service.execute_trusted_run(
        space_id="space-root",
        turn_id=turn_id,
        model_instance_id=str(model["id"]),
        project_id=None,
        conversation_id=str(conversation["id"]),
        provider_config_id=str(config["id"]),
        query_text="trusted adapter evidence",
        result_limit=1,
        country="US",
        search_lang="en",
        ui_lang="en-US",
        freshness="pw",
        safesearch="strict",
        extra_snippets=True,
        request_context=request_context(),
        request_id="search01-execute",
    )
    run = executed["search_run"]
    invocation = executed["capability_invocation"]
    frozen = executed["capability_context_result"]
    assert executed["receipt_mode"] == "unified"
    assert run["execution_mode"] == "trusted_provider"
    assert run["provider_name"] == "fake_search"
    assert run["status"] == "pending_confirmation"
    assert len(run["provider_request_hash"]) == 64
    assert len(run["provider_response_hash"]) == 64
    assert run["capability_invocation_id"] == invocation["id"]
    assert run["capability_context_result_id"] == frozen["id"]
    assert invocation["status"] == "succeeded"
    assert frozen["context_status"] == "available"
    assert frozen["capability_key"] == "web_search"
    assert frozen["metadata"]["runtime_result_auto_granted"] is False
    assert fake.calls[0]["api_key"] == "search01-super-secret"
    assert "search01-super-secret" not in settings.database_path.read_bytes().decode("utf-8", errors="ignore")

    before = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        run_ids=[str(run["id"])],
    )
    assert not any(item["source_type"] == "web_search" for item in before.items_included)
    no_selection = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        run_ids=None,
    )
    assert not any(item["source_type"] == "web_search" for item in no_selection.items_included)

    confirmed = service.confirm_run(run_id=str(run["id"]), request_context=request_context(), request_id="confirm")
    assert confirmed["search_run"]["status"] == "succeeded"
    assert confirmed["capability_context_result"]["context_status"] == "granted"

    included = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id=turn_id,
        run_ids=[str(run["id"])],
    )
    search_items = [item for item in included.items_included if item["source_type"] == "web_search"]
    assert len(search_items) == 1
    assert "Server-owned trusted Search Provider evidence" in search_items[0]["content_snapshot"]
    assert search_items[0]["metadata"]["execution_mode"] == "trusted_provider"
    assert search_items[0]["metadata"]["context_hash"] == frozen["context_hash"]
    assert search_items[0]["metadata"]["explicit_result_selection"] is True

    wrong_turn = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(model["id"]),
        turn_id="search01-other-turn",
        run_ids=[str(run["id"])],
    )
    assert not any(item["source_type"] == "web_search" for item in wrong_turn.items_included)

    other_model = create_core(settings, upstream="search01-other-core")
    wrong_model = build_context(
        settings,
        conversation_id=str(conversation["id"]),
        model_id=str(other_model["id"]),
        turn_id=turn_id,
        run_ids=[str(run["id"])],
    )
    assert not any(item["source_type"] == "web_search" for item in wrong_model.items_included)


def test_legacy_client_ingestion_remains_usable_but_is_never_provider_trusted(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="legacy search")
    response = client.post(
        "/api/search-runs",
        json={
            "conversation_id": conversation["id"],
            "query_text": "client submitted evidence",
            "raw_results": [{"title": "Client text", "url": "https://example.invalid", "snippet": "not trusted"}],
        },
    )
    assert response.status_code == 200, response.text
    run = response.json()["search_run"]
    assert run["execution_mode"] == "legacy_untrusted"
    assert run["provider_name"] == "manual"
    assert run["capability_invocation_id"] is None
    assert run["capability_context_result_id"] is None
    assert run["metadata"]["client_raw_results_trusted"] is False


def test_manual_config_cannot_execute_through_trusted_provider_boundary(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="manual blocked")
    config = SearchService(settings).create_config(
        project_id=None,
        name="Manual ingestion only",
        provider_name="manual",
    )["search_tool_config"]
    with pytest.raises(AppError) as exc_info:
        SearchService(settings).execute_trusted_run(
            space_id="space-root",
            turn_id="manual-turn",
            model_instance_id=str(model["id"]),
            project_id=None,
            conversation_id=str(conversation["id"]),
            provider_config_id=str(config["id"]),
            query_text="must not run",
            result_limit=5,
            country=None,
            search_lang=None,
            ui_lang=None,
            freshness=None,
            safesearch="moderate",
            extra_snippets=False,
            request_context=request_context(),
        )
    assert exc_info.value.code == "PTA-SEARCH01-PROVIDER-0409"


def test_provider_failure_closes_invocation_without_freezing_result(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    client = TestClient(create_app(settings))
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-root", title="failed search")
    turn_id = "failed-search-turn"
    mount_and_select(client, turn_id=turn_id)
    key = ApiKeyService(settings).create_api_key_ref(
        provider_name="failing_search", key_alias="failure-key", secret_value="failure-secret"
    )
    service = SearchService(
        settings, provider_registry=SearchProviderRegistry({"failing_search": FailingSearchProvider()})
    )
    config = service.create_config(
        project_id=None,
        name="Failing provider",
        provider_name="failing_search",
        api_key_ref=str(key["id"]),
    )["search_tool_config"]
    with pytest.raises(AppError) as exc_info:
        service.execute_trusted_run(
            space_id="space-root",
            turn_id=turn_id,
            model_instance_id=str(model["id"]),
            project_id=None,
            conversation_id=str(conversation["id"]),
            provider_config_id=str(config["id"]),
            query_text="provider fails",
            result_limit=5,
            country=None,
            search_lang=None,
            ui_lang=None,
            freshness=None,
            safesearch="moderate",
            extra_snippets=False,
            request_context=request_context(),
        )
    assert exc_info.value.code == "PTA-SEARCH-PROVIDER-TEST"
    connection = connect_sqlite(settings.database_path)
    try:
        invocation = connection.execute(
            "SELECT i.status, i.error_code, i.error_message FROM capability_invocations i JOIN capability_registry c ON c.id = i.capability_id WHERE c.capability_key = 'web_search'"
        ).fetchone()
        result_count = connection.execute("SELECT COUNT(*) AS c FROM capability_context_results").fetchone()["c"]
        run_count = connection.execute("SELECT COUNT(*) AS c FROM search_runs").fetchone()["c"]
    finally:
        close_quietly(connection)
    assert invocation["status"] == "failed"
    assert invocation["error_code"] == "PTA-SEARCH-PROVIDER-TEST"
    assert "failure-secret" not in str(invocation["error_message"])
    assert result_count == 0
    assert run_count == 0


def test_search_overview_exposes_honest_trusted_provider_boundaries(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    overview = SearchService(settings).overview()
    boundaries = overview["m27_boundaries"]
    assert boundaries["trusted_provider_adapter"] == "search01_server_owned"
    assert "brave_web" in boundaries["trusted_provider_names"]
    assert boundaries["client_raw_results_trusted"] is False
    assert boundaries["trusted_result_auto_granted"] is False
    assert boundaries["trusted_context_requires_same_space_turn_model"] is True
