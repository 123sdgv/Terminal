from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from private_ai_terminal.api.app import create_app
from private_ai_terminal.api.config import Settings
from private_ai_terminal.context_builder.contracts import ContextBuildRequest
from private_ai_terminal.context_builder.service import ContextBuilderService
from private_ai_terminal.domain.errors import AppError
from private_ai_terminal.services.conversation_service import ConversationService
from private_ai_terminal.services.database_service import DatabaseService
from private_ai_terminal.services.model_instance_service import ModelInstanceService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(app_env="test", data_dir=tmp_path, debug=False)


def upgrade(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    DatabaseService(settings).upgrade()
    return settings


def confirm_and_apply(client: TestClient, response) -> dict:
    assert response.status_code == 200, response.text
    pending_id = response.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]


def create_core(settings: Settings) -> dict:
    return ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="gpt-search-test",
        user_display_name="GPT Search Test",
        system_identity_type="core_ai",
        core_ai_binding="gpt",
        runtime_role="main_chat",
        owner_scope_type="global",
        is_default_for_binding=True,
    )



def create_project_via_permission(client: TestClient, payload: dict, key: str) -> dict:
    proposed = client.post("/api/projects", json=payload, headers={"X-Idempotency-Key": key})
    assert proposed.status_code == 200, proposed.text
    pending_id = proposed.json()["pending_change"]["id"]
    assert client.post(f"/api/pending-changes/{pending_id}/confirm", json={}).status_code == 200
    applied = client.post(f"/api/pending-changes/{pending_id}/apply", json={})
    assert applied.status_code == 200, applied.text
    return applied.json()["pending_change"]["apply_result"]["project"]

def test_m27_search_config_run_confirm_canvas_and_evidence_pack(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))
    project = create_project_via_permission(client, {"name": "Search Project", "tool_settings": {"search": True}}, "m27-project-v1")

    config_response = client.post(
        "/api/search-configs",
        json={
            "project_id": project["id"],
            "name": "Manual Tavily Placeholder",
            "provider_name": "manual",
            "api_base_url": "https://search.example.invalid",
            "api_key_ref": None,
            "auto_allow_in_project": False,
        },
        headers={"X-Idempotency-Key": "m27-search-config-v1"},
    )
    assert client.get("/api/search-configs", params={"project_id": project["id"]}).json()["search_tool_configs"] == []
    config = confirm_and_apply(client, config_response)["search_tool_config"]
    assert config["metadata"]["secret_values_stored"] is False

    created = client.post(
        "/api/search-runs",
        json={
            "project_id": project["id"],
            "provider_config_id": config["id"],
            "query_text": "v3.12 search evidence pack",
            "raw_results": [
                {
                    "title": "Evidence Pack Design",
                    "url": "https://example.com/evidence",
                    "source_name": "example.com",
                    "snippet": "Evidence packs preserve sources, conflicts, and missing information for the main model.",
                    "credibility_label": "manual-test",
                }
            ],
            "missing_info": ["Live web provider execution is outside the M27 minimal test path."],
        },
    )
    assert created.status_code == 200
    run = created.json()["search_run"]
    evidence = created.json()["search_evidence_items"]
    assert run["status"] == "pending_confirmation"
    assert run["requires_confirmation"] is True
    assert run["confirmed_by_user"] is False
    assert run["source_count"] == 1
    assert evidence[0]["title"] == "Evidence Pack Design"
    assert "Evidence packs preserve sources" in created.json()["evidence_pack"]["compressed_context_for_main_model"]

    confirmed = client.post(f"/api/search-runs/{run['id']}/confirm")
    assert confirmed.status_code == 200
    confirmed_run = confirmed.json()["search_run"]
    assert confirmed_run["status"] == "succeeded"
    assert confirmed_run["confirmed_by_user"] is True

    canvas = client.get("/api/canvas", params={"owner_type": "project", "owner_id": project["id"]}).json()
    assert canvas["canvas_state"]["active_tab_key"].startswith("search-")
    assert any(tab["tab_kind"] == "search_report" for tab in canvas["canvas_tabs"])


def test_m27_context_builder_records_confirmed_search_evidence_only(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    model = create_core(settings)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="search context")
    ConversationService(settings).add_message(conversation_id=conversation["id"], role="user", content="读取搜索证据。")
    client = TestClient(create_app(settings))
    created = client.post(
        "/api/search-runs",
        json={
            "conversation_id": conversation["id"],
            "query_text": "context search evidence",
            "raw_results": [
                {
                    "title": "Context Evidence",
                    "url": "https://example.com/context",
                    "snippet": "Confirmed search evidence can enter Context Builder as web_search.",
                }
            ],
        },
    ).json()["search_run"]

    result_before = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m27-context-before",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "web_search"),
            required_sources=("system_identity", "messages"),
            metadata={"search_run_ids": [created["id"]]},
        )
    )
    assert result_before.context_badge_summary["web_search_count"] == 0

    client.post(f"/api/search-runs/{created['id']}/confirm")
    result = ContextBuilderService(settings).build(
        ContextBuildRequest(
            request_id="m27-context-after",
            conversation_id=conversation["id"],
            branch_id=None,
            model_instance_id=str(model["id"]),
            requested_sources=("system_identity", "messages", "web_search"),
            required_sources=("system_identity", "messages"),
            metadata={"search_run_ids": [created["id"]]},
        )
    )
    included_text = "\n".join(item["content_snapshot"] for item in result.items_included)
    assert "Confirmed search evidence pack for query: context search evidence" in included_text
    assert "Confirmed search evidence can enter Context Builder" in included_text
    assert result.context_badge_summary["web_search_count"] == 1
    assert result.context_badge_summary["web_search_used"] is True

    record = client.get(f"/api/context-build-records/{result.record_id}").json()["context_build_record"]
    search_items = [item for item in record["items"] if item["source_type"] == "web_search"]
    assert search_items[0]["metadata"]["confirmed_by_user"] is True
    assert search_items[0]["metadata"]["final_answer_generated_by_search_layer"] is False


def test_m27_external_model_needs_explicit_search_tool_grant(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    conversation = ConversationService(settings).create_conversation(space_id="space-app-room-area", title="search external")
    model = ModelInstanceService(settings).create_model_instance(
        provider_name="fake",
        api_base_url="http://fake.local",
        upstream_model_id="tool-search-model",
        user_display_name="Tool Search Model",
        system_identity_type="tool_model",
        core_ai_binding=None,
        runtime_role="tool_helper",
        owner_scope_type="app_room_scoped",
        owner_space_id="space-app-room-area",
        allowed_tools=[],
    )
    with pytest.raises(AppError) as exc_info:
        ContextBuilderService(settings).build(
            ContextBuildRequest(
                request_id="m27-denied",
                conversation_id=conversation["id"],
                branch_id=None,
                model_instance_id=str(model["id"]),
                requested_sources=("system_identity", "messages", "web_search"),
                required_sources=("system_identity", "messages"),
            )
        )
    assert exc_info.value.code == "PTA-CONTEXT-0403"


def test_m27_shell_and_health_expose_search_status(tmp_path: Path) -> None:
    settings = upgrade(tmp_path)
    client = TestClient(create_app(settings))

    shell = client.get("/api/shell/bootstrap").json()
    assert shell["shell"]["v312_search_evidence"] == "implemented_in_m27"
    assert shell["permission_status_summary"]["search_requires_confirmation"] is True
    assert shell["permission_status_summary"]["search_evidence_final_answer"] is False
    assert shell["business_features"]["v312_search_context_source"] == "implemented_in_search01_explicit_run_and_unified_receipt_grant"
    assert shell["business_features"]["v312_search_provider"] == "brave_web_server_owned_fixed_endpoint"
    assert shell["permission_status_summary"]["search_client_raw_results_trusted"] is False

    health = client.get("/health").json()
    assert health["business_features"]["v312_search"] == "implemented_in_search01_trusted_provider_plus_legacy_evidence_pack"
    assert health["business_features"]["v312_search_provider"] == "brave_web_server_owned_fixed_endpoint"
    assert health["business_features"]["v312_search_final_answer"] == "blocked_in_search_layer"


def test_m27_static_shell_contains_search_panel_markers() -> None:
    root = Path(__file__).resolve().parents[1]
    html = (root / "src/private_ai_terminal/web/static/index.html").read_text(encoding="utf-8")
    js = (root / "src/private_ai_terminal/web/static/app.js").read_text(encoding="utf-8")

    for marker in ["search-config-count", "search-run-count", "search-evidence-count", "search-run-list"]:
        assert marker in html
    assert "renderSearchPanel" in js
    assert "/api/search-workspace/overview" in (root / "src/private_ai_terminal/api/search_workspace.py").read_text(encoding="utf-8")
